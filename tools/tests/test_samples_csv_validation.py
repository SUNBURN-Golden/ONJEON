"""Untrusted sample hashes and source URLs must fail before archive/network I/O."""
import argparse
import copy
import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import source_archive as sa
import validation_check as vc
import verify_sources as vs


BAD_HASHES = ("", "a" * 63, "a" * 65, "g" * 64, "a" * 63 + "\n",
              "a" * 64 + "\n", "../" * 20 + "file", "/tmp/file", "ab/cd/../../file",
              "ab/cd/" + "../" * 18 + "evil", "/tmp/" + "a" * 59,
              "..\\" * 20 + "evil", "ａ" * 64, "٠" * 64,
              "ABCDEF0123456789" * 4, "a" * 63 + "B",
              None, 0, True, b"a" * 64, [], {})
HASH_ERROR = "sha256 must be 64 lowercase hex characters"
BAD_URLS = ("", "http://example.org/file", "file:///tmp/file", "ftp://example.org/file",
            "//example.org/file", "https:///file", "https://user:pass@example.org/file",
            "https://example.org:bad/file", "https://example.org:0/file",
            "https://example.org:65536/file", " https://example.org/file",
            "https://example.org/\nfile", "https://example.org\\evil/file", None)


class SampleMetadata(unittest.TestCase):
    def setUp(self):
        self.data = {"samples": [{"sample_id": "sample", "sha256": "a" * 64,
                                 "url": "https://example.org/file", "derived_manifest_sha256": "b" * 64}],
                     "gaps": {"G01"}, "families": {}, "screens": {}}

    def test_existing_samples_and_valid_hex_https_metadata_pass(self):
        self.assertEqual(vc.check(vc.load())[0], [])
        for digest in ("a" * 64, "0123456789abcdef" * 4, "0" * 64):
            for url in ("https://example.org/file?q=1", "HTTPS://EXAMPLE.org:443/file",
                        "https://example.org:8443/file", "https://[::1]/file"):
                with self.subTest(digest=digest, url=url):
                    self.data["samples"][0].update(sha256=digest, url=url)
                    self.assertEqual(vc.check(self.data)[0], [])
                    self.assertEqual(sa.object_key(digest), f"objects/sha256/{digest[:2]}/{digest[2:4]}/{digest}")

    def test_bad_hashes_are_metadata_errors_independent_of_encoded_documents(self):
        for value in BAD_HASHES:
            with self.subTest(value=value):
                data = copy.deepcopy(self.data)
                data["samples"][0]["sha256"] = value
                self.assertTrue(any(f"samples.csv: sample {HASH_ERROR}" in e
                                    for e in vc.check(data)[0]))

    def test_each_row_is_checked_even_when_encoded_hashes_match(self):
        for row_index in range(len(vc.load()["samples"])):
            with self.subTest(row_index=row_index):
                data = vc.load()
                row = data["samples"][row_index]
                # Exactly 64 characters, but unsafe as either an object key or a filename.
                row["sha256"] = "ab/cd/" + "../" * 18 + "evil"
                self.assertEqual(len(row["sha256"]), 64)
                for family in data["families"].values():
                    for doc in family["documents"]:
                        if doc["sample_id"] == row["sample_id"]:
                            doc["sha256"] = row["sha256"]
                self.assertEqual(vc.check(data)[0], [
                    f"samples.csv: {row['sample_id']} {HASH_ERROR}"])

    def test_csv_cli_rejects_bad_or_missing_sha256_and_accepts_valid_hex(self):
        valid_digest = "0123456789abcdef" * 4
        for digest in (*[x for x in BAD_HASHES if isinstance(x, str)], None, valid_digest):
            with self.subTest(digest=digest), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                row = dict(self.data["samples"][0])
                if digest is None:
                    del row["sha256"]  # Missing CSV column, distinct from an empty cell.
                else:
                    row["sha256"] = digest
                with (root / "samples.csv").open("w", encoding="utf-8", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=list(row))
                    writer.writeheader()
                    writer.writerow(row)
                (root / "GAP_REPORT.md").write_text("| G01 | gap |\n", encoding="utf-8")
                output = io.StringIO()
                with mock.patch.object(vc, "VAL", root), \
                        mock.patch.object(sys, "argv", ["validation_check.py"]), \
                        redirect_stdout(output):
                    result = vc.main()
                if digest == valid_digest:
                    self.assertEqual(result, 0, output.getvalue())
                    self.assertIn("internal consistency ok", output.getvalue())
                else:
                    self.assertEqual(result, 1, output.getvalue())
                    self.assertIn(f"samples.csv: sample {HASH_ERROR}", output.getvalue())

    def test_object_key_rejects_bad_hashes_directly(self):
        for digest in BAD_HASHES:
            with self.subTest(digest=digest), self.assertRaisesRegex(
                    sa.UnsafeStoreKey, HASH_ERROR):
                sa.object_key(digest)

    def test_bad_urls_are_metadata_errors(self):
        for value in BAD_URLS:
            with self.subTest(value=value):
                data = copy.deepcopy(self.data)
                data["samples"][0]["url"] = value
                self.assertTrue(any("samples.csv: sample url must be an HTTPS URL" in e
                                    for e in vc.check(data)[0]))

    def test_invalid_hash_is_rejected_before_any_store_probe_or_read(self):
        raw = mock.Mock()
        args = argparse.Namespace(raw="file:///unused", endpoint_url=None)
        for digest in BAD_HASHES:
            with self.subTest(digest=digest), tempfile.TemporaryDirectory() as tmp:
                args.out = tmp
                row = {"sample_id": "sample", "sha256": digest, "cache_path": "document.pdf"}
                with mock.patch.object(sa, "store", return_value=raw), \
                        mock.patch.object(vs.tempfile, "tempdir", tmp), \
                        mock.patch.object(sa, "read_sample_csv", return_value=[row]), \
                        redirect_stderr(io.StringIO()):
                    self.assertEqual(sa.with_budget(None, None, lambda: sa.cmd_fetch(args)), 1)
                    self.assertEqual(sa.with_budget(None, None, lambda: sa.cmd_verify(args)), 1)
                    with self.assertRaises(sa.UnsafeStoreKey), vs.materialize(args, [row]):
                        self.fail("unsafe digest reached reproduction")
                raw.get.assert_not_called()
                raw.exists.assert_not_called()
                raw.list.assert_not_called()
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_csv_archive_commands_reject_invalid_hash_before_any_sample_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            samples = root / "samples.csv"
            common_args = ["--raw", (root / "store").as_uri()]
            for csv_text, error in (
                (f"sample_id,sha256,cache_path\nfirst,{'a' * 64},first.pdf\ninvalid,{'A' * 64},invalid.pdf\n",
                 f"samples.csv: 'invalid': {HASH_ERROR}"),
                ("sample_id,cache_path\ninvalid,invalid.pdf\n", "samples.csv: missing sha256 column"),
            ):
                samples.write_text(csv_text, encoding="utf-8")
                for command, options in (
                    ("archive-samples", ["--cache", str(root / "cache")]),
                    ("fetch", ["--out", str(root / "restored")]),
                    ("verify", ["--report", str(root / "report.json")]),
                ):
                    with self.subTest(command=command, csv_text=csv_text), \
                            mock.patch.object(sa, "SAMPLES", samples), mock.patch.object(sa, "store") as store, \
                            mock.patch.object(sa, "confined_path") as confined, \
                            mock.patch.object(sys, "argv", ["source_archive.py", command, *common_args, *options]), \
                            redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(sa.main(), 1)
                        self.assertIn(error, err.getvalue())
                        store.assert_not_called()
                        confined.assert_not_called()
                self.assertEqual(list(root.iterdir()), [samples])

    def test_csv_commands_reject_missing_sha256_header_without_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            samples = root / "samples.csv"
            raw = ["--raw", (root / "raw").as_uri()]
            derived = ["--derived", (root / "derived").as_uri()]
            cache = ["--cache", str(root / "cache")]
            report = ["--report", str(root / "report.json")]
            for csv_text in ("sample_id,cache_path\n", ""):
                samples.write_text(csv_text, encoding="utf-8")
                for main, command, options in (
                    (sa.main, "archive-samples", raw + derived + cache),
                    (sa.main, "fetch", raw + ["--out", str(root / "restored")]),
                    (sa.main, "verify", raw + report),
                    (vs.main, "reproduce", raw + derived + report),
                    (vs.main, "reproduce", cache + report),
                ):
                    with self.subTest(command=command, options=options, csv_text=csv_text), \
                            mock.patch.object(sa, "SAMPLES", samples), mock.patch.object(vs, "VAL", root), \
                            mock.patch.object(sa, "store") as store, \
                            mock.patch.object(vs.tempfile, "TemporaryDirectory") as work, \
                            mock.patch.object(vs.shutil, "which", return_value="/test/pdftotext"), \
                            mock.patch.dict(sys.modules, {"pdfplumber": mock.Mock()}), \
                            mock.patch.object(sys, "argv", ["cli", command, *options]), \
                            redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(main(), 1)
                        self.assertIn("samples.csv: missing sha256 column", err.getvalue())
                        self.assertEqual(out.getvalue(), "")
                        store.assert_not_called()
                        work.assert_not_called()
                        self.assertEqual(list(root.iterdir()), [samples])

    def test_materialize_rejects_invalid_hash_before_opening_archive_or_cache(self):
        valid = {"sample_id": "first", "sha256": "a" * 64, "cache_path": "first.pdf"}
        for invalid_fields in ({"sha256": "A" * 64}, {"sha256": "a" * 64 + "\n"}, {}):
            invalid = {"sample_id": "invalid", "cache_path": "invalid.pdf", **invalid_fields}
            for raw in ("file:///unused", None):
                args = argparse.Namespace(raw=raw, cache="unused", endpoint_url=None)
                with self.subTest(raw=raw, invalid_fields=invalid_fields), \
                        mock.patch.object(sa, "store") as store, \
                        mock.patch.object(sa, "confined_path") as confined, \
                        mock.patch.object(vs.tempfile, "TemporaryDirectory") as work, \
                        self.assertRaisesRegex(sa.UnsafeStoreKey, f"samples.csv: 'invalid': {HASH_ERROR}"), \
                        vs.materialize(args, iter([valid, invalid])):
                    self.fail("invalid digest reached reproduction")
                store.assert_not_called()
                confined.assert_not_called()
                work.assert_not_called()


if __name__ == "__main__":
    unittest.main()
