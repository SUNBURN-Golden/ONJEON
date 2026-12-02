"""Archive command contracts using temporary samples and real LocalStore I/O."""
import argparse
import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import source_archive as sa


class ArchiveCommands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw = sa.LocalStore(self.root / "raw")
        self.derived = sa.LocalStore(self.root / "derived")
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.body = b"<html>public filing</html>"
        self.row = dict(sample_id="sample", cache_path="nested/page.html", format="html",
                        sha256=sa.sha256_bytes(self.body), url="https://example.invalid/disclosure",
                        retrieved_at="2026-10-22T01:02:03Z", doc_role="terms")
        self.samples = self.root / "samples.csv"
        patcher = mock.patch.object(sa, "SAMPLES", self.samples)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.args = argparse.Namespace(raw=self.raw.root.as_uri(), derived=None, derived_src=None,
                                       cache=str(self.cache), endpoint_url=None,
                                       out=str(self.root / "restored"))
        self.write_samples(self.row)

    def write_samples(self, *rows):
        with self.samples.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(self.row))
            writer.writeheader()
            writer.writerows(rows)

    def cache_original(self):
        p = self.cache / self.row["cache_path"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self.body)
        return p

    def archive(self):
        with redirect_stdout(io.StringIO()) as out:
            code = sa.cmd_archive_samples(self.args)
        return code, json.loads(out.getvalue())

    def test_archive_and_fetch_close_samples_on_success_and_header_error(self):
        self.cache_original()
        for valid in (True, False):
            if not valid:
                self.samples.write_text("sample_id,cache_path\nsample,nested/page.html\n", encoding="utf-8")
            for command in (sa.cmd_archive_samples, sa.cmd_fetch):
                with self.subTest(command=command.__name__, valid=valid), \
                        self.samples.open(encoding="utf-8", newline="") as sample_file, \
                        mock.patch.object(sa, "SAMPLES", spec=Path) as sample_path, \
                        redirect_stdout(io.StringIO()):
                    # Keep the file alive so garbage collection cannot close it for the command.
                    sample_path.open.return_value = sample_file
                    if valid:
                        self.assertEqual(command(self.args), 0)
                    else:
                        with self.assertRaisesRegex(sa.UnsafeStoreKey, "sha256"):
                            command(self.args)
                    self.assertTrue(sample_file.closed)

    def test_archive_records_bytes_provenance_and_idempotent_rerun(self):
        self.cache_original()
        code, result = self.archive()
        self.assertEqual(code, 0)
        self.assertEqual(result, [dict(sample_id="sample", sha256=self.row["sha256"],
                                       object="stored", observation="stored")])
        self.assertEqual(self.raw.get(sa.object_key(self.row["sha256"])), self.body)
        observation = json.loads(self.raw.get(self.raw.list("observations/")[0]))
        for field in ("sample_id", "url", "sha256", "doc_role", "format"):
            self.assertEqual(observation[field], self.row[field])
        self.assertEqual(observation["observed_at"], self.row["retrieved_at"])
        self.assertEqual(observation["bytes"], len(self.body))
        self.assertEqual(observation["content_type"], "text/html")
        before = sa.listing_of(self.raw)
        code, rerun = self.archive()
        self.assertEqual(code, 0)
        self.assertEqual((rerun[0]["object"], rerun[0]["observation"]),
                         ("already_present", "already_present"))
        self.assertEqual(sa.listing_of(self.raw), before)

    def test_cli_rejects_bad_cache_and_corrupt_store_through_archive_restore_lifecycle(self):
        def invoke(*command):
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(sys, "argv", ["source_archive.py", *command]), \
                    redirect_stdout(out), redirect_stderr(err):
                code = sa.main()
            return code, out.getvalue(), err.getvalue()

        archive = ("archive-samples", "--cache", self.args.cache, "--raw", self.args.raw)
        fetch = ("fetch", "--raw", self.args.raw, "--out", self.args.out)
        cache = self.cache_original()
        rejected = b"X" * len(self.body)
        cache.write_bytes(rejected)
        code, out, err = invoke(*archive)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)[0]["status"], "hash_differs_from_samples_csv")
        self.assertEqual(err, "")
        self.assertFalse(self.raw.root.exists())

        # Repair the cache and retry through the same CLI path, then prove a bad
        # rerun cannot add immutable objects or change the accepted provenance.
        cache.write_bytes(self.body)
        code, out, err = invoke(*archive)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)[0]["object"], "stored")
        key = sa.object_key(self.row["sha256"])
        self.assertEqual(self.raw.get(key), self.body)
        self.assertEqual(self.raw.list("objects/"), [key])
        observations = self.raw.list("observations/")
        self.assertEqual(len(observations), 1)
        self.assertEqual(json.loads(self.raw.get(observations[0]))["sha256"], self.row["sha256"])
        accepted = {k: self.raw.get(k) for k in self.raw.list("")}
        cache.write_bytes(rejected)
        self.assertEqual(invoke(*archive)[0], 1)
        self.assertEqual({k: self.raw.get(k) for k in self.raw.list("")}, accepted)

        code, out, err = invoke(*fetch)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("restored originals", out)
        dest = Path(self.args.out) / self.row["cache_path"]
        self.assertEqual(dest.read_bytes(), self.body)

        # Simulate external storage corruption, bypassing LocalStore's write-once
        # API. A previous successful archive/restore must not authorize these bytes.
        (self.raw.root / key).write_bytes(rejected)
        for existing in (True, False):
            with self.subTest(existing=existing):
                if not existing:
                    dest.unlink()
                code, out, err = invoke(*fetch)
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn("sample: hash_mismatch", err)
                self.assertIn(f"expected {self.row['sha256']}", err)
                self.assertIn(f"downloaded {sa.sha256_bytes(rejected)}", err)
                if existing:
                    self.assertEqual(dest.read_bytes(), self.body)
                else:
                    self.assertFalse(dest.exists())
        self.assertEqual(self.raw.get(observations[0]), accepted[observations[0]])

    def test_archive_preserves_derived_manifest_and_raw_link(self):
        self.cache_original()
        src = self.root / "extracted" / "nested"
        src.mkdir(parents=True)
        (src / "page.tables.txt").write_bytes(b"table cells")
        self.args.derived = self.derived.root.as_uri()
        self.args.derived_src = str(src.parent)
        code, result = self.archive()
        self.assertEqual(code, 0)
        record = result[0]["derived"]
        self.assertEqual(record["outputs"], 1)
        key = f"derived/{self.row['sha256']}/manifests/{record['manifest_sha256']}.json"
        manifest_bytes = self.derived.get(key)
        self.assertEqual(sa.sha256_bytes(manifest_bytes), record["manifest_sha256"])
        manifest = json.loads(manifest_bytes)
        self.assertEqual(manifest["raw_sha256"], self.row["sha256"])
        self.assertEqual(manifest["sample_id"], "sample")
        self.assertEqual(self.derived.get(manifest["outputs"][0]["key"]), b"table cells")
        before = sa.listing_of(self.derived)
        self.assertEqual(self.archive()[0], 0)
        self.assertEqual(sa.listing_of(self.derived), before)

    def test_derived_store_without_source_does_not_create_outputs(self):
        self.cache_original()
        self.args.derived = self.derived.root.as_uri()
        code, result = self.archive()
        self.assertEqual(code, 0)
        self.assertNotIn("derived", result[0])
        self.assertEqual(self.derived.list(""), [])

    def test_missing_cache_is_failure_without_storage_writes(self):
        code, result = self.archive()
        self.assertEqual((code, result), (1, [dict(sample_id="sample", status="missing_in_cache")]))
        self.assertEqual(self.raw.list(""), [])

    def test_hash_mismatch_writes_no_raw_observation_or_derived_objects(self):
        p = self.cache_original()
        p.write_bytes(b"changed original")
        src = self.root / "extracted" / "nested"
        src.mkdir(parents=True)
        (src / "page.tables.txt").write_bytes(b"table cells")
        self.args.derived = self.derived.root.as_uri()
        self.args.derived_src = str(src.parent)
        code, result = self.archive()
        digest = sa.sha256_bytes(b"changed original")
        self.assertEqual((code, result), (1, [dict(sample_id="sample",
                         status="hash_differs_from_samples_csv", sha256=digest)]))
        self.assertEqual(self.raw.list(""), [])
        self.assertEqual(self.derived.list(""), [])

    def test_hash_differs_from_samples_csv_when_cached_originals_are_swapped(self):
        other_body = b"<html>another filing</html>"
        other = dict(self.row, sample_id="other", cache_path="nested/other.html",
                     sha256=sa.sha256_bytes(other_body))
        self.write_samples(self.row, other)
        self.cache_original().write_bytes(other_body)
        (self.cache / other["cache_path"]).write_bytes(self.body)
        derived_src = self.root / "extracted"
        (derived_src / "nested").mkdir(parents=True)
        (derived_src / "nested/page.tables.txt").write_bytes(b"table cells")
        self.args.derived = self.derived.root.as_uri()
        self.args.derived_src = str(derived_src)

        code, result = self.archive()

        self.assertEqual(code, 1)
        self.assertEqual(result, [
            dict(sample_id="sample", status="hash_differs_from_samples_csv", sha256=other["sha256"]),
            dict(sample_id="other", status="hash_differs_from_samples_csv", sha256=self.row["sha256"]),
        ])
        self.assertFalse(self.raw.root.exists())
        self.assertFalse(self.derived.root.exists())

    def test_hash_mismatch_preserves_existing_archive_without_calling_put_raw(self):
        p = self.cache_original()
        self.assertEqual(self.archive()[0], 0)
        before = {key: self.raw.get(key) for key in self.raw.list("")}
        p.write_bytes(b"changed original")
        with mock.patch.object(sa, "put_raw", wraps=sa.put_raw) as put:
            self.assertEqual(self.archive()[0], 1)
        put.assert_not_called()
        self.assertEqual({key: self.raw.get(key) for key in self.raw.list("")}, before)

    def test_repaired_cache_archives_and_reruns_without_retaining_rejected_bytes(self):
        p = self.cache_original()
        rejected = b"unapproved cached original"
        p.write_bytes(rejected)
        src = self.root / "extracted" / "nested"
        src.mkdir(parents=True)
        (src / "page.tables.txt").write_bytes(b"table cells")
        self.args.derived = self.derived.root.as_uri()
        self.args.derived_src = str(src.parent)

        code, result = self.archive()
        self.assertEqual((code, result), (1, [dict(sample_id="sample",
                         status="hash_differs_from_samples_csv", sha256=sa.sha256_bytes(rejected))]))
        self.assertFalse(self.raw.root.exists())
        self.assertFalse(self.derived.root.exists())

        p.write_bytes(self.body)
        code, result = self.archive()
        self.assertEqual(code, 0)
        self.assertEqual((result[0]["object"], result[0]["observation"]), ("stored", "stored"))
        self.assertEqual(result[0]["derived"]["outputs"], 1)
        self.assertEqual(self.raw.list("objects/"), [sa.object_key(self.row["sha256"])])
        self.assertEqual(len(self.raw.list("observations/")), 1)
        before = [{key: st.get(key) for key in st.list("")} for st in (self.raw, self.derived)]

        # A later bad cache must preserve both stores byte for byte.
        p.write_bytes(rejected)
        self.assertEqual(self.archive()[0], 1)
        self.assertEqual([{key: st.get(key) for key in st.list("")}
                          for st in (self.raw, self.derived)], before)
        p.write_bytes(self.body)
        code, result = self.archive()
        self.assertEqual(code, 0)
        self.assertEqual((result[0]["object"], result[0]["observation"]),
                         ("already_present", "already_present"))
        self.assertEqual([{key: st.get(key) for key in st.list("")}
                          for st in (self.raw, self.derived)], before)
        self.assertFalse(self.raw.exists(sa.object_key(sa.sha256_bytes(rejected))))

    def test_archive_uses_verified_snapshot_when_cache_changes_before_put(self):
        original_content_type = sa.content_type_of
        changed = b"unapproved replacement after verification"
        for change in ("replace", "remove"):
            with self.subTest(change=change):
                p = self.cache_original()

                def change_cache(path, fmt):
                    # content_type_of runs between the hash check and put_raw.
                    if change == "replace":
                        p.write_bytes(changed)
                    else:
                        p.unlink()
                    return original_content_type(path, fmt)

                with mock.patch.object(sa, "content_type_of", side_effect=change_cache) as ctype:
                    code, result = self.archive()
                ctype.assert_called_once_with(p, self.row["format"])
                self.assertEqual(code, 0)
                self.assertEqual(result[0]["sha256"], self.row["sha256"])
                self.assertEqual(self.raw.get(sa.object_key(self.row["sha256"])), self.body)
                self.assertEqual(self.raw.list("objects/"), [sa.object_key(self.row["sha256"])])
                observation = json.loads(self.raw.get(self.raw.list("observations/")[0]))
                self.assertEqual(observation["sha256"], self.row["sha256"])
                self.assertEqual(observation["bytes"], len(self.body))
                self.assertFalse(self.raw.exists(sa.object_key(sa.sha256_bytes(changed))))

    def test_archive_conflicting_stored_object_aborts_without_observation(self):
        self.cache_original()
        key = sa.object_key(self.row["sha256"])
        self.raw.put_new(key, b"corrupted stored bytes", "text/html")
        with self.assertRaises(sa.Conflict):
            self.archive()
        self.assertEqual(self.raw.get(key), b"corrupted stored bytes")
        self.assertEqual(self.raw.list("observations/"), [])

    def test_archive_reports_bad_rows_and_continues_with_valid_rows(self):
        self.cache_original()
        self.write_samples(dict(self.row, sample_id="unsafe", cache_path="../outside"),
                           dict(self.row, sample_id="missing", cache_path="missing.pdf"),
                           dict(self.row, sample_id="mismatch", sha256="0" * 64), self.row)
        code, result = self.archive()
        self.assertEqual(code, 1)
        self.assertEqual([r.get("status", r.get("object")) for r in result],
                         ["unsafe_cache_path", "missing_in_cache", "hash_differs_from_samples_csv", "stored"])
        self.assertEqual(len(self.raw.list("observations/")), 1)
        self.assertEqual(self.raw.list("objects/"), [sa.object_key(self.row["sha256"])])

    def test_fetch_restores_multiple_nested_originals_by_hash(self):
        digest, _ = sa.put_raw(self.raw, self.body, "text/html")
        other, _ = sa.put_raw(self.raw, b"PDF bytes", "application/pdf")
        self.write_samples(self.row, dict(self.row, sample_id="pdf", sha256=other,
                                         cache_path="pdf/terms.pdf"))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sa.cmd_fetch(self.args), 0)
        out = Path(self.args.out)
        self.assertEqual((out / self.row["cache_path"]).read_bytes(), self.raw.get(sa.object_key(digest)))
        self.assertEqual((out / "pdf/terms.pdf").read_bytes(), b"PDF bytes")

    def test_fetch_missing_object_fails_without_writing_destination(self):
        with self.assertRaises(FileNotFoundError):
            sa.cmd_fetch(self.args)
        self.assertFalse((Path(self.args.out) / self.row["cache_path"]).exists())

    def test_fetch_hash_mismatch_fails_before_creating_or_overwriting_destination(self):
        self.raw.put_new(sa.object_key(self.row["sha256"]), b"corrupted stored bytes", "text/html")
        dest = Path(self.args.out) / self.row["cache_path"]
        for existing in (False, True):
            with self.subTest(existing=existing):
                if existing:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(self.body)
                out, err = io.StringIO(), io.StringIO()
                argv = ["source_archive.py", "fetch", "--raw", self.args.raw, "--out", self.args.out]
                with mock.patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(sa.main(), 1)
                self.assertIn("sample: hash_mismatch", err.getvalue())
                self.assertIn(self.row["sha256"], err.getvalue())
                self.assertIn(sa.sha256_bytes(b"corrupted stored bytes"), err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertEqual(out.getvalue(), "")
                if existing:
                    self.assertEqual(dest.read_bytes(), self.body)
                else:
                    self.assertFalse(Path(self.args.out).exists())

    def test_fetch_rejects_bytes_for_another_row_and_stops_before_later_rows(self):
        later_body = b"later document"
        later, _ = sa.put_raw(self.raw, later_body, "application/pdf")
        self.raw.put_new(sa.object_key(self.row["sha256"]), later_body, "text/html")
        self.write_samples(self.row, dict(self.row, sample_id="later", sha256=later,
                                         cache_path="later.pdf"))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(sa.cmd_fetch(self.args), 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn(f"expected {self.row['sha256']}, downloaded {later}", err.getvalue())
        self.assertFalse(Path(self.args.out).exists())

    def observation_args(self, **overrides):
        args = dict(raw=self.args.raw, endpoint_url=None, file=str(self.cache_original()),
                    source_id="sample", url=self.row["url"], observed_at=self.row["retrieved_at"],
                    content_type=None, extra=None)
        args.update(overrides)
        return argparse.Namespace(**args)

    def add_observation(self, args):
        with redirect_stdout(io.StringIO()) as out:
            code = sa.cmd_add_observation(args)
        self.assertEqual(code, 0)
        return json.loads(out.getvalue())

    def test_add_observation_infers_type_and_rerun_does_not_overwrite(self):
        args = self.observation_args()
        first = self.add_observation(args)
        second = self.add_observation(args)
        self.assertEqual(first["sha256"], self.row["sha256"])
        self.assertEqual((first["object"], first["observation_state"]), ("stored", "stored"))
        self.assertEqual((second["object"], second["observation_state"]),
                         ("already_present", "already_present"))
        observation = json.loads(self.raw.get(first["observation"]))
        self.assertEqual(observation["content_type"], "text/html")
        self.assertEqual(observation["object_key"], sa.object_key(first["sha256"]))
        self.assertEqual(observation["source_id"], "sample")

    def test_add_observation_explicit_type_and_extra_metadata(self):
        args = self.observation_args(content_type="application/custom", extra='{"doc_role":"약관"}')
        result = self.add_observation(args)
        observation = json.loads(self.raw.get(result["observation"]))
        self.assertEqual(observation["doc_role"], "약관")
        self.assertEqual(observation["content_type"], "application/custom")

    def test_invalid_extra_is_rejected_before_opening_store_or_reading_input(self):
        for extra in ('{"sha256":"forged"}', '{"object_key":"forged"}',
                      '[]', '[["sha256","forged"]]', 'null', 'false', '0', '""'):
            args = self.observation_args(extra=extra, file=str(self.cache / "missing.pdf"))
            with self.subTest(extra=extra), mock.patch.object(sa, "store") as store:
                with self.assertRaises(ValueError):
                    sa.cmd_add_observation(args)
                store.assert_not_called()
                self.assertEqual(self.raw.list(""), [])

    def observation_cli(self, extra, args=None):
        args = args or self.observation_args(extra=extra)
        return subprocess.run([
            sys.executable, "-I", str(Path(sa.__file__)), "add-observation",
            "--file", args.file, "--source-id", args.source_id, "--url", args.url,
            "--observed-at", args.observed_at, "--raw", args.raw, "--extra", extra,
        ], capture_output=True, text=True, check=False)

    def test_cli_reserved_keys_fail_without_writing_archive(self):
        for field in ("source_id", "url", "observed_at", "sha256", "bytes", "content_type", "object_key"):
            with self.subTest(field=field):
                result = self.observation_cli(json.dumps({field: "forged"}))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn("reserved", result.stderr)
                self.assertIn(field, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.raw.list(""), [])

    def test_cli_non_object_extra_fails_without_writing_archive(self):
        for extra in ('[]', '[["sha256","forged"]]', 'null', 'false', '0', '""'):
            with self.subTest(extra=extra):
                result = self.observation_cli(extra)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("JSON object", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.raw.list(""), [])

    def test_cli_rejection_preserves_existing_archive(self):
        args = self.observation_args(extra='{"doc_role":"약관"}')
        self.add_observation(args)
        before = {key: self.raw.get(key) for key in self.raw.list("")}
        Path(args.file).write_bytes(b"different public filing")
        result = self.observation_cli('{"sha256":"forged","object_key":"forged"}', args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("reserved", result.stderr)
        self.assertEqual({key: self.raw.get(key) for key in self.raw.list("")}, before)

    def test_add_observation_guesses_pdf_and_falls_back_for_unknown_extension(self):
        for extension, expected in (("pdf", "application/pdf"), ("unknown_extension", "application/octet-stream")):
            with self.subTest(extension=extension):
                path = self.cache / f"public.{extension}"
                path.write_bytes(f"public {extension} bytes".encode())
                args = self.observation_args(file=str(path))
                result = self.add_observation(args)
                self.assertEqual(json.loads(self.raw.get(result["observation"]))["content_type"], expected)

    def test_add_observation_missing_file_does_not_write_store(self):
        args = self.observation_args(file=str(self.cache / "missing.pdf"))
        with self.assertRaises(FileNotFoundError):
            sa.cmd_add_observation(args)
        self.assertEqual(self.raw.list(""), [])

    def test_changed_document_keeps_previous_object_and_observation(self):
        args = self.observation_args()
        old = self.add_observation(args)
        Path(args.file).write_bytes(b"new public filing")
        args.observed_at = "2026-10-23T01:02:03Z"
        new = self.add_observation(args)
        self.assertNotEqual(new["sha256"], old["sha256"])
        self.assertEqual(self.raw.get(sa.object_key(old["sha256"])), self.body)
        self.assertEqual(self.raw.get(sa.object_key(new["sha256"])), b"new public filing")
        self.assertEqual(len(self.raw.list("observations/")), 2)

    def test_conflicting_observation_does_not_replace_original_record(self):
        args = self.observation_args()
        result = self.add_observation(args)
        before = self.raw.get(result["observation"])
        args.url = "https://example.invalid/other"
        with self.assertRaises(sa.Conflict):
            sa.cmd_add_observation(args)
        self.assertEqual(self.raw.get(result["observation"]), before)

    def test_invalid_metadata_and_source_id_do_not_create_observations(self):
        for overrides, exception in ((dict(extra="invalid json"), json.JSONDecodeError),
                                     (dict(source_id="../unsafe"), SystemExit)):
            with self.subTest(overrides=overrides), self.assertRaises(exception):
                sa.cmd_add_observation(self.observation_args(**overrides))
        self.assertEqual(self.raw.list("observations/"), [])


if __name__ == "__main__":
    unittest.main()
