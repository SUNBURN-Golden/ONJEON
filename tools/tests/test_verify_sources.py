"""Regression tests for source verification and CLI dependencies in tools/verify_sources.py.

839ecdb review: a differing derived output was recorded but the sample stayed `reproduced` (exit 0).
Follow-up review: outputs were enumerated from the store, so a file listed in the manifest but
deleted from the store vanished from the comparison and the sample passed. Now the manifest to
verify is pinned by SHA-256 in samples.csv; its hash, raw link, every listed output's presence and
hash, and the absence of unlisted outputs are checked before any regeneration is compared.

The unit tests need no originals or extractors. The archive tests run only when
ONJEON_ARCHIVE_RAW and ONJEON_ARCHIVE_DERIVED point at local stores (the originals are not in
the public repository) and pdftotext is installed.
"""
import gc
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import warnings
from contextlib import closing
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))
import source_archive as sa  # noqa: E402
import verify_sources as vs  # noqa: E402


OK = {"state": "byte_identical"}


def rec(outputs, errors=(), manifest="m" * 64):
    return {"manifest": manifest, "record_errors": list(errors), "outputs": outputs}


class Decide(unittest.TestCase):
    def test_matrix(self):
        cases = [
            ((False, rec([OK, OK])), "reproduced"),
            ((False, rec([OK, {"state": "differs"}])), "derived_mismatch"),
            ((False, rec([OK, {"state": "tool_version_differs"}])), "derived_unverified"),
            ((False, rec([OK, {"state": "no_regenerator"}])), "derived_unverified"),
            ((False, rec([OK, {"state": "not_rerun"}])), "derived_unverified"),
            ((False, rec([])), "derived_unverified"),
            ((False, rec([OK], errors=["listed output missing"])), "derived_record_invalid"),
            ((False, rec([], manifest=None)), "derived_unverified"),
            ((False, None), "derived_unverified"),
            ((True, rec([OK])), "quote_mismatch"),
        ]
        for (missing, derived), want in cases:
            with self.subTest(derived=derived, missing=missing):
                self.assertEqual(vs.decide(missing, derived), want)


class RowsFileHandling(unittest.TestCase):
    """rows() built its DictReader on an unmanaged open(), so samples.csv stayed
    open until garbage collection and the suite surfaced ResourceWarning noise."""

    def test_rows_returns_the_samples_without_leaking_the_handle(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            rows = vs.rows()
            gc.collect()
        self.assertTrue(rows)
        self.assertIn("sample_id", rows[0])
        self.assertIn("sha256", rows[0])
        leaked = [w for w in caught
                  if issubclass(w.category, ResourceWarning) and "samples.csv" in str(w.message)]
        self.assertEqual(leaked, [], f"rows() left samples.csv open: {leaked}")

    def test_rows_closes_samples_before_returning(self):
        sample_path = vs.VAL / "samples.csv"
        with sample_path.open(encoding="utf-8", newline="") as sample_file, \
                mock.patch.object(Path, "open", return_value=sample_file):
            rows = vs.rows()
            self.assertTrue(sample_file.closed)
        self.assertTrue(rows)
        self.assertIn("sample_id", rows[0])
        self.assertIn("sha256", rows[0])

    def test_rows_closes_samples_on_header_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            val_dir = Path(tmp)
            bad_samples = val_dir / "samples.csv"
            bad_samples.write_text("sample_id,cache_path\nsample,nested/page.html\n", encoding="utf-8")
            with bad_samples.open(encoding="utf-8", newline="") as sample_file, \
                    mock.patch.object(vs, "VAL", val_dir), \
                    mock.patch.object(Path, "open", return_value=sample_file):
                with self.assertRaisesRegex(sa.UnsafeStoreKey, "sha256"):
                    vs.rows()
                self.assertTrue(sample_file.closed)


class VerifyDerived(unittest.TestCase):
    """839ecdb follow-up: outputs were enumerated from the store, so a file listed in the manifest
    but deleted from the store simply disappeared from the comparison and the sample passed."""

    RAW = "d" * 64
    LAYOUT = f"derived/{'d' * 64}/text/poppler-pdftotext-layout@24.02.0/x.layout.txt"
    READING = f"derived/{'d' * 64}/text/poppler-pdftotext-reading-order@24.02.0/x.raw.txt"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = sa.LocalStore(self.root)
        sa.put_once(self.store, self.LAYOUT, b"layout", "text/plain")
        sa.put_once(self.store, self.READING, b"reading", "text/plain")
        self.pin = self.write_manifest({"raw_sha256": self.RAW, "sample_id": "s", "outputs": [
            {"key": self.LAYOUT, "sha256": sa.sha256_bytes(b"layout")},
            {"key": self.READING, "sha256": sa.sha256_bytes(b"reading")}]})

    def tearDown(self):
        self.tmp.cleanup()

    def write_manifest(self, m, raw=None):
        body = (json.dumps(m, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
        pin = sa.sha256_bytes(body)
        sa.put_once(self.store, vs.manifest_key(raw or self.RAW, pin), body, "application/json")
        return pin

    @staticmethod
    def regen(layout=b"layout", reading=b"reading"):
        def f(kind, tool, name):
            return layout if "layout" in tool else reading
        return f

    def status(self, pin, regen=None):
        d = vs.verify_derived(self.store, self.RAW, pin, "s", regen or self.regen())
        return vs.decide(False, d), d

    def path(self, key):
        return self.root / key

    def test_intact_record_and_identical_regeneration_is_reproduced(self):
        self.assertEqual(self.status(self.pin)[0], "reproduced")

    def test_listed_output_deleted_is_invalid(self):
        self.path(self.READING).unlink()  # the reviewer's reproduction: 2 listed, 1 deleted
        st, d = self.status(self.pin)
        self.assertEqual(st, "derived_record_invalid")
        self.assertTrue(any("listed output missing" in e for e in d["record_errors"]))

    def test_listed_output_bytes_changed_is_invalid(self):
        self.path(self.LAYOUT).write_bytes(b"other")
        st, d = self.status(self.pin, self.regen(layout=b"other"))  # even if regeneration agrees
        self.assertEqual(st, "derived_record_invalid")
        self.assertTrue(any("hash differs from manifest" in e for e in d["record_errors"]))

    def test_manifest_tampered_is_invalid(self):
        mk = self.path(vs.manifest_key(self.RAW, self.pin))
        m = json.loads(mk.read_bytes())
        m["outputs"] = m["outputs"][:1]  # drop an entry to hide a deleted file
        mk.write_bytes((json.dumps(m) + "\n").encode())
        self.path(self.READING).unlink()
        st, d = self.status(self.pin)
        self.assertEqual(st, "derived_record_invalid")
        self.assertTrue(any("do not hash to the pin" in e for e in d["record_errors"]))

    def test_pinned_manifest_missing_is_invalid(self):
        self.path(vs.manifest_key(self.RAW, self.pin)).unlink()
        st, d = self.status(self.pin)
        self.assertEqual(st, "derived_record_invalid")
        self.assertTrue(any("pinned manifest missing" in e for e in d["record_errors"]))

    def test_no_pinned_manifest_is_not_success(self):
        self.assertEqual(self.status(None)[0], "derived_unverified")

    def test_manifest_for_another_raw_is_invalid(self):
        pin = self.write_manifest({"raw_sha256": "e" * 64, "sample_id": "s", "outputs": [
            {"key": self.LAYOUT, "sha256": sa.sha256_bytes(b"layout")}]})
        st, d = self.status(pin)
        self.assertEqual(st, "derived_record_invalid")
        self.assertTrue(any("manifest links raw" in e for e in d["record_errors"]))

    def test_unlisted_output_in_store_is_invalid(self):
        extra = f"derived/{self.RAW}/text/poppler-pdftotext-layout@24.02.0/extra.layout.txt"
        sa.put_once(self.store, extra, b"x", "text/plain")
        st, d = self.status(self.pin)
        self.assertEqual(st, "derived_record_invalid")
        self.assertTrue(any("not in the pinned manifest" in e for e in d["record_errors"]))

    def test_regeneration_differs_is_mismatch(self):
        self.assertEqual(self.status(self.pin, self.regen(layout=b"changed"))[0], "derived_mismatch")

    def test_unregenerable_output_is_unverified(self):
        def f(kind, tool, name):
            return b"layout" if "layout" in tool else "no_regenerator"
        self.assertEqual(self.status(self.pin, f)[0], "derived_unverified")


@unittest.skipUnless(os.environ.get("ONJEON_ARCHIVE_RAW") and os.environ.get("ONJEON_ARCHIVE_DERIVED")
                     and shutil.which("pdftotext"), "local archive and pdftotext required")
class ArchiveReproduce(unittest.TestCase):
    SAMPLE = "kyobo_cancer_summary"
    DIGEST = "11b72fb0f018d55f6f1c3c53d28660d5ecf6cecec47331634f4fc4a9e4a9d6f1"

    def run_reproduce(self, derived_root):
        with tempfile.TemporaryDirectory() as t:
            rep = Path(t) / "r.json"
            p = subprocess.run([sys.executable, "-I", str(TOOLS / "verify_sources.py"), "reproduce",
                                "--raw", f"file://{os.environ['ONJEON_ARCHIVE_RAW']}",
                                "--derived", f"file://{derived_root}", "--report", str(rep)],
                               capture_output=True, text=True)
            doc = json.loads(rep.read_text())
        return p.returncode, {x["sample_id"]: x for x in doc["results"]}

    def test_tampered_stored_output_fails_with_exit_1(self):
        with tempfile.TemporaryDirectory() as t:
            copy = Path(t) / "derived"
            shutil.copytree(os.environ["ONJEON_ARCHIVE_DERIVED"], copy)
            target = next((copy / "derived" / self.DIGEST / "text").glob("poppler-pdftotext-layout@*/*.txt"))
            target.write_bytes(target.read_bytes() + b"\ntampered\n")
            code, res = self.run_reproduce(copy)
        # caught by the record check (hash differs from the pinned manifest) before regeneration;
        # the regeneration-differs path (derived_mismatch) is covered by VerifyDerived
        self.assertEqual(res[self.SAMPLE]["status"], "derived_record_invalid")
        self.assertEqual(code, 1)

    def test_deleted_listed_output_fails_with_exit_1(self):
        with tempfile.TemporaryDirectory() as t:
            copy = Path(t) / "derived"
            shutil.copytree(os.environ["ONJEON_ARCHIVE_DERIVED"], copy)
            next((copy / "derived" / self.DIGEST / "text").glob("poppler-pdftotext-layout@*/*.txt")).unlink()
            code, res = self.run_reproduce(copy)
        self.assertEqual(res[self.SAMPLE]["status"], "derived_record_invalid")
        self.assertEqual(code, 1)

    def test_untampered_sample_is_reproduced(self):
        code, res = self.run_reproduce(os.environ["ONJEON_ARCHIVE_DERIVED"])
        self.assertEqual(res[self.SAMPLE]["status"], "reproduced")


class CliDependencies(unittest.TestCase):
    """Audit 1: detect must run without pdfplumber; reproduce still requires it."""

    def run_main(self, argv, pdfplumber=None):
        with mock.patch.object(sys, "argv", ["verify_sources.py", *argv]), \
                mock.patch.dict(sys.modules, {"pdfplumber": pdfplumber}), \
                mock.patch.object(vs.shutil, "which", return_value="/usr/bin/pdftotext"), \
                mock.patch.object(vs, "tool_version", return_value=None), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
            code = vs.main()
        return code, stdout.getvalue()

    def test_detect_cli_reports_exact_audit5_download_filename_changes(self):
        import html_content_hash as hch
        for before in (b'<a href=x.pdf>terms</a>',
                       b'<a href="#" onclick="fileDown(\'x.pdf\')">terms</a>',
                       b'<button onclick="fileDown(\'x.pdf\')">terms</button>'):
            for change in (False, True):
                with self.subTest(before=before, change=change), tempfile.TemporaryDirectory() as d:
                    after = before.replace(b"x.pdf", b"y.pdf") if change else before
                    status = "changed" if change else "unchanged_bytes"
                    row = {"sample_id": "s1", "url": "https://www.kyobo.com/disclosure",
                           "format": "html", "cache_path": "s1/page.html",
                           "sha256": sa.sha256_bytes(before), "content_hash_rule": hch.RULE,
                           "content_sha256": hch.content_sha256(before, "www.kyobo.com")}
                    out, report = Path(d) / "out", Path(d) / "report.json"
                    with mock.patch.object(vs, "rows", return_value=[row]), \
                            mock.patch.object(vs, "fetch", return_value=(after, "text/html", row["url"])):
                        code, _ = self.run_main(["detect", "--out", str(out), "--report", str(report)])
                    self.assertEqual(code, 0)
                    doc = json.loads(report.read_text())
                    self.assertEqual(doc["summary"], {status: 1})
                    result, = doc["results"]
                    self.assertEqual(result["status"], status)
                    self.assertEqual(result["baseline_sha256"], sa.sha256_bytes(before))
                    self.assertEqual(result["sha256_now"], sa.sha256_bytes(after))
                    if change:
                        self.assertEqual(result["content_hash_rule"], hch.RULE)
                    self.assertEqual((out / row["cache_path"]).read_bytes(), after)

    def test_detect_cli_reports_exact_audit6_link_extraction_changes(self):
        import html_content_hash as hch
        pages = (b'<a href=x.pdf>terms</a>',
                 b'<a href="#" onclick="fnDown(\'x.pdf\')">terms</a>',
                 b'<button onclick="fnDown(\'x.pdf\')">terms</button>',
                 b'<a data-href="decoy.pdf" href="x.pdf">terms</a>',
                 b'<a href="x.pdf" data-href="decoy.pdf">terms</a>',
                 b'<a data-href=decoy.pdf href=x.pdf>terms</a>')
        for before in pages:
            responses = [(before, "unchanged_bytes"),
                         (before.replace(b"x.pdf", b"y.pdf"), "changed")]
            if b"decoy.pdf" in before:
                responses.append((before.replace(b"decoy.pdf", b"other.pdf"),
                                  "bytes_changed_content_same"))
            for after, status in responses:
                with self.subTest(before=before, status=status), tempfile.TemporaryDirectory() as d:
                    row = {"sample_id": "s1", "url": "https://www.kyobo.com/disclosure",
                           "format": "html", "cache_path": "s1/page.html",
                           "sha256": sa.sha256_bytes(before), "content_hash_rule": hch.RULE,
                           "content_sha256": hch.content_sha256(before, "www.kyobo.com")}
                    out, report = Path(d) / "out", Path(d) / "report.json"
                    with mock.patch.object(vs, "rows", return_value=[row]), \
                            mock.patch.object(vs, "fetch", return_value=(after, "text/html", row["url"])):
                        code, _ = self.run_main(["detect", "--out", str(out), "--report", str(report)])
                    self.assertEqual(code, 0)
                    doc = json.loads(report.read_text())
                    self.assertEqual(doc["summary"], {status: 1})
                    result, = doc["results"]
                    self.assertEqual(result["status"], status)
                    self.assertEqual(result["baseline_sha256"], sa.sha256_bytes(before))
                    self.assertEqual(result["sha256_now"], sa.sha256_bytes(after))
                    if after != before:
                        self.assertEqual(result["content_hash_rule"], hch.RULE)
                    self.assertEqual((out / row["cache_path"]).read_bytes(), after)

    def test_detect_reuses_last_success_across_runs_and_archives_each_observation(self):
        original = b'<p>147,000</p><a href="/terms?_t=A">Terms</a>'
        first = original.replace(b"147,000", b"149,000")
        equivalent = first.replace(b"_t=A", b"_t=B")
        row = {"sample_id": "kb", "url": "https://www.kbinsure.co.kr/CG802130001.ec",
               "format": "html", "cache_path": "kb/page.html", "sha256": sa.sha256_bytes(original),
               "content_hash_rule": vs.hch.RULE, "content_sha256": vs.hch.content_sha256(original, "www.kbinsure.co.kr")}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "rows", return_value=[row]):
            out, report, raw = (Path(d) / name for name in ("downloads", "report.json", "raw"))
            args = ["detect", "--out", str(out), "--report", str(report), "--raw", raw.as_uri(),
                    "--archive-new", "--keep-unarchived-changes-pending"]
            previous = original
            for body, status in ((first, "changed"), (None, "fetch_failed"),
                                 (equivalent, "bytes_changed_content_same"), (equivalent, "unchanged_bytes"),
                                 (original, "changed")):
                with self.subTest(status=status), mock.patch.object(vs, "fetch") as fetch:
                    if body is None:
                        fetch.side_effect = vs.FetchRejected("block_page: fixture denial")
                    else:
                        fetch.return_value = body, "text/html", row["url"]
                    code, _ = self.run_main(args)
                    result, = json.loads(report.read_text())["results"]
                    self.assertEqual(code, int(body is None))
                    self.assertEqual(result["status"], status)
                    if body is None:
                        self.assertEqual((out / row["cache_path"]).read_bytes(), previous)
                        continue
                    self.assertEqual(result["baseline_sha256"], sa.sha256_bytes(previous))
                    self.assertEqual(result["baseline_source"], "samples.csv" if body == first else "last_observation")
                    self.assertEqual(result["content_sha256_now"], vs.hch.content_sha256(body, "www.kbinsure.co.kr"))
                    self.assertEqual(result["content_hash_rule"], vs.hch.RULE)
                    self.assertEqual((out / row["cache_path"]).read_bytes(), body)
                    observation = json.loads(sa.LocalStore(raw).get(result["observation"]))
                    self.assertEqual(observation["detect_status"], status)
                    self.assertEqual(sa.LocalStore(raw).get(observation["object_key"]), body)
                    previous = body
            self.assertEqual(len(sa.LocalStore(raw).list("observations/")), 4)

    def test_unarchived_price_change_stays_pending_when_later_fetch_only_changes_session(self):
        url = "https://www.kbinsure.co.kr/CG802130001.ec"
        original = b'<p>147,000</p><a href="/terms?_t=A">Terms</a>'
        same = original.replace(b"_t=A", b"_t=B")
        changed = same.replace(b"147,000", b"149,000")
        refetched = changed.replace(b"_t=B", b"_t=C")
        row = {"sample_id": "kb", "url": url, "format": "html", "cache_path": "kb/page.html",
               "sha256": sa.sha256_bytes(original), "content_hash_rule": vs.hch.RULE,
               "content_sha256": vs.hch.content_sha256(original, "www.kbinsure.co.kr")}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "rows", return_value=[row]):
            report = Path(d) / "report.json"
            previous_state = None
            for run, (body, status, baseline) in enumerate((
                (same, "bytes_changed_content_same", original),
                (changed, "changed", same),
                (refetched, "changed", same),
            )):
                with self.subTest(run=run), mock.patch.object(vs, "fetch", return_value=(body, "text/html", url)):
                    out = Path(d) / str(run)
                    state = out / vs.DETECT_STATE_DIR / "baselines.sqlite3"
                    if previous_state is not None:
                        state.parent.mkdir(parents=True)
                        shutil.copyfile(previous_state, state)
                    code, _ = self.run_main(["detect", "--out", str(out), "--report", str(report),
                                             "--keep-unarchived-changes-pending"])
                    result, = json.loads(report.read_text())["results"]
                    self.assertEqual((code, result["status"], result["baseline_sha256"]),
                                     (0, status, sa.sha256_bytes(baseline)))
                    self.assertEqual(result.get("detail"), "pending_private_archive" if status == "changed" else None)
                    previous_state = state

    def run_kb_detect(self, out, row, body, *options):
        report = out.parent / "report.json"
        with mock.patch.object(vs, "rows", return_value=[row]), \
                mock.patch.object(vs, "fetch", return_value=(body, "text/html", row["url"])):
            code, _ = self.run_main(["detect", "--out", str(out), "--report", str(report), *options])
        self.assertEqual(code, 0)
        result, = json.loads(report.read_text())["results"]
        return result

    def test_detect_uses_refreshed_csv_hashes_over_saved_observation(self):
        approved = b'<p>147,000</p><a href="/terms?_t=A">Terms</a>'
        variant = approved.replace(b"_t=A", b"_t=B")
        previous = approved.replace(b"147,000", b"145,000")
        row = {"sample_id": "kb", "url": "https://www.kbinsure.co.kr/CG802130001.ec",
               "format": "html", "cache_path": "kb/page.html", "sha256": sa.sha256_bytes(approved),
               "content_hash_rule": vs.hch.RULE, "content_sha256": vs.hch.content_sha256(approved, "www.kbinsure.co.kr")}
        for field, old_value in (("sha256", sa.sha256_bytes(previous)),
                                 ("content_sha256", vs.hch.content_sha256(previous, "www.kbinsure.co.kr")),
                                 ("content_hash_rule", "html-visible-text-v1")):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                out, published = root / "out", root / "archived.json"
                old_row = {**row, field: old_value}
                self.run_kb_detect(out, old_row, previous, "--raw", (root / "raw").as_uri(), "--archive-new",
                                   "--export-archived-baselines", str(published))
                pending = ("--keep-unarchived-changes-pending", "--archived-baselines", str(published))
                result = self.run_kb_detect(out, old_row, previous, *pending)
                self.assertEqual(result["baseline_source"], "archived_baselines")
                result = self.run_kb_detect(out, row, variant, *pending)
                self.assertEqual(result["status"], "bytes_changed_content_same")
                self.assertEqual(result["baseline_source"], "samples.csv")
                self.assertEqual(result["baseline_sha256"], row["sha256"])
                self.assertNotIn("detail", result)

    def test_plain_detect_cannot_hide_an_unarchived_price_change(self):
        original = b'<p>147,000</p><a href="/terms?_t=A">Terms</a>'
        archived = original.replace(b"147,000", b"149,000")
        changed = archived.replace(b"149,000", b"151,000")
        variant = changed.replace(b"_t=A", b"_t=B")
        row = {"sample_id": "kb", "url": "https://www.kbinsure.co.kr/CG802130001.ec",
               "format": "html", "cache_path": "kb/page.html", "sha256": sa.sha256_bytes(original),
               "content_hash_rule": vs.hch.RULE, "content_sha256": vs.hch.content_sha256(original, "www.kbinsure.co.kr")}
        pending = "--keep-unarchived-changes-pending"
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            out, raw, published = root / "out", root / "raw", root / "archived.json"
            archive = ("--raw", raw.as_uri(), "--archive-new", "--export-archived-baselines", str(published))
            result = self.run_kb_detect(out, row, changed)
            self.assertEqual(result["status"], "changed")
            result = self.run_kb_detect(out, row, variant, pending)
            self.assertEqual((result["status"], result.get("detail"), result["baseline_source"]),
                             ("changed", "pending_private_archive", "samples.csv"))

            result = self.run_kb_detect(out, row, archived, *archive)
            self.assertEqual((result["status"], result["baseline_sha256"]), ("changed", row["sha256"]))
            self.assertIn("observation", result)
            archived_baselines = published.read_bytes()
            pending = (pending, "--archived-baselines", str(published))
            self.run_kb_detect(out, row, changed)
            result = self.run_kb_detect(out, row, variant)
            self.assertEqual(result["status"], "bytes_changed_content_same")
            result = self.run_kb_detect(out, row, variant, *pending)
            self.assertEqual((result["status"], result.get("detail"), result["baseline_sha256"]),
                             ("changed", "pending_private_archive", sa.sha256_bytes(archived)))

            with mock.patch.object(sa, "put_observation", side_effect=OSError("archive observation failed")):
                with self.assertRaisesRegex(OSError, "archive observation failed"):
                    self.run_kb_detect(out, row, variant, *archive)
            self.assertEqual(published.read_bytes(), archived_baselines)
            result = self.run_kb_detect(out, row, variant, *pending)
            self.assertEqual((result["status"], result.get("detail"), result["baseline_sha256"]),
                             ("changed", "pending_private_archive", sa.sha256_bytes(archived)))

            result = self.run_kb_detect(out, row, variant, *archive)
            self.assertEqual((result["status"], result["baseline_sha256"]), ("changed", sa.sha256_bytes(archived)))
            observation = json.loads(sa.LocalStore(raw).get(result["observation"]))
            self.assertEqual(sa.LocalStore(raw).get(observation["object_key"]), variant)
            result = self.run_kb_detect(out, row, changed, *pending)
            self.assertEqual((result["status"], result["baseline_sha256"]),
                             ("bytes_changed_content_same", sa.sha256_bytes(variant)))
            self.assertNotIn("detail", result)

    def test_separate_detector_imports_private_archive_baseline_over_its_cache(self):
        url = "https://www.kbinsure.co.kr/CG802130001.ec"
        original = b'<p>147,000</p><a href="/terms?_t=A">Terms</a>'
        archived = original.replace(b"147,000", b"149,000")
        variant = archived.replace(b"_t=A", b"_t=B")
        row = {"sample_id": "kb", "url": url, "format": "html", "cache_path": "kb/page.html",
               "sha256": sa.sha256_bytes(original), "content_hash_rule": vs.hch.RULE,
               "content_sha256": vs.hch.content_sha256(original, "www.kbinsure.co.kr")}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            cached, runner, private, raw = (root / name for name in ("cached", "runner", "private", "raw"))
            published = root / "archived.json"
            published.write_text("{}")
            pending = ("--keep-unarchived-changes-pending", "--archived-baselines", str(published))
            self.run_kb_detect(cached, row, original, *pending)
            result = self.run_kb_detect(cached, row, variant, *pending)
            self.assertEqual((result["status"], result["detail"], result["baseline_source"]),
                             ("changed", "pending_private_archive", "last_observation"))

            result = self.run_kb_detect(private, row, archived, "--raw", raw.as_uri(), "--archive-new",
                                        "--export-archived-baselines", str(published))
            self.assertEqual(result["status"], "changed")
            observation = json.loads(sa.LocalStore(raw).get(result["observation"]))
            self.assertEqual(sa.LocalStore(raw).get(observation["object_key"]), archived)
            entry = json.loads(published.read_text())[row["sample_id"]]
            self.assertEqual(set(entry), {"seed", "sha256", "content_sha256", "content_hash_rule"})
            self.assertEqual(entry["sha256"], observation["sha256"])

            state = vs.DETECT_STATE_DIR + "/baselines.sqlite3"
            (runner / state).parent.mkdir(parents=True)
            shutil.copyfile(cached / state, runner / state)
            result = self.run_kb_detect(runner, row, variant, *pending)
            self.assertEqual((result["status"], result["baseline_source"], result["baseline_sha256"]),
                             ("bytes_changed_content_same", "archived_baselines", sa.sha256_bytes(archived)))
            self.assertNotIn("detail", result)
            result = self.run_kb_detect(runner, row, variant, *pending)
            self.assertEqual((result["status"], result["baseline_source"]), ("unchanged_bytes", "last_observation"))
            result = self.run_kb_detect(runner, row, variant.replace(b"149,000", b"151,000"), *pending)
            self.assertEqual((result["status"], result["detail"]), ("changed", "pending_private_archive"))

            published.write_text("{}")
            result = self.run_kb_detect(runner, row, variant, *pending)
            self.assertEqual((result["status"], result["detail"], result["baseline_source"]),
                             ("changed", "pending_private_archive", "samples.csv"))

    def test_reusing_output_isolates_staging_and_private_archive_observations(self):
        url = "https://www.kbinsure.co.kr/CG802130001.ec"
        original = b'<p>147,000</p><a href="/terms?_t=A">Terms</a>'
        staging_body = original.replace(b"147,000", b"149,000")
        private_body = staging_body.replace(b"_t=A", b"_t=B")
        row = {"sample_id": "kb", "url": url, "format": "html", "cache_path": "kb/page.html",
               "sha256": sa.sha256_bytes(original), "content_hash_rule": vs.hch.RULE,
               "content_sha256": vs.hch.content_sha256(original, "www.kbinsure.co.kr")}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            out, staging, private, exported = (root / name for name in ("out", "staging", "private", "export.json"))
            for archive, body, expected in ((staging, staging_body, "changed"),
                                            (private, private_body, "changed"),
                                            (staging, staging_body, "unchanged_bytes"),
                                            (private, staging_body, "bytes_changed_content_same")):
                with self.subTest(archive=archive.name, expected=expected):
                    result = self.run_kb_detect(out, row, body, "--raw", archive.as_uri(), "--archive-new",
                                                "--export-archived-baselines", str(exported))
                    observation = json.loads(sa.LocalStore(archive).get(result["observation"]))
                    self.assertEqual((result["status"], observation["detect_status"]), (expected, expected))
                    self.assertEqual(sa.LocalStore(archive).get(observation["object_key"]), body)
                    self.assertEqual(json.loads(exported.read_text())["kb"]["sha256"], observation["sha256"])

    def test_archive_scope_includes_s3_endpoint_bucket_and_prefix(self):
        raw = mock.Mock(spec=sa.S3Store, s3=mock.Mock())
        raw.s3.meta.endpoint_url, raw.bucket, raw.prefix = "https://account.r2.cloudflarestorage.com", "archive", "private"
        scope = vs.archive_scope(raw)
        raw.s3.meta.endpoint_url += ":443/"
        self.assertEqual(vs.archive_scope(raw), scope)
        for target, field, value in ((raw.s3.meta, "endpoint_url", "https://different.r2.cloudflarestorage.com"),
                                     (raw, "prefix", "staging"), (raw, "bucket", "different-bucket")):
            with self.subTest(field=field), mock.patch.object(target, field, value):
                self.assertNotEqual(vs.archive_scope(raw), scope)

    def test_partial_archive_exports_previous_successes_from_same_target(self):
        rows = [dict(sample_id=sid, url=f"https://www.kyobo.com/{sid}.pdf", format="text_pdf",
                     cache_path=f"{sid}/doc.pdf", sha256="0" * 64) for sid in ("first", "second")]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "rows", return_value=rows):
            root = Path(d)
            out, published = root / "out", root / "archived.json"
            flags = ["detect", "--out", str(out), "--raw", (root / "archive").as_uri(), "--archive-new",
                     "--export-archived-baselines", str(published)]

            def fetch(url, **kwargs):
                if url == rows[1]["url"]:
                    raise vs.FetchRejected("fixture unavailable")
                return b"%PDF-1.4 revision", "application/pdf", url

            with mock.patch.object(vs, "fetch", side_effect=lambda url, **kw: (b"%PDF-1.4 seed", "application/pdf", url)):
                self.assertEqual(self.run_main(flags)[0], 0)
            old = json.loads(published.read_text())
            with mock.patch.object(vs, "fetch", side_effect=fetch):
                self.assertEqual(self.run_main(flags)[0], 1)
            current = json.loads(published.read_text())
            self.assertEqual(current["second"], old["second"])
            self.assertEqual(current["first"]["sha256"], sa.sha256_bytes(b"%PDF-1.4 revision"))
            self.assertEqual(vs.read_archived_baselines(published), current)

    def test_invalid_archived_baselines_stop_before_fetch(self):
        row = {"sample_id": "kb", "url": "https://www.kbinsure.co.kr/CG802130001.ec",
               "format": "html", "cache_path": "kb/page.html", "sha256": "0" * 64}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "rows", return_value=[row]), \
                mock.patch.object(vs, "fetch") as fetch, mock.patch("sys.stderr", new_callable=io.StringIO):
            root = Path(d)
            published = root / "archived.json"
            for body in ("[]", '{"kb": {"sha256": "wrong"}}', "not JSON"):
                with self.subTest(body=body):
                    published.write_text(body)
                    code, _ = self.run_main(["detect", "--out", str(root / "out"),
                                             "--keep-unarchived-changes-pending", "--archived-baselines", str(published)])
                    self.assertEqual(code, 2)
            fetch.assert_not_called()

    def test_archive_discards_legacy_state_without_target_identity(self):
        url = "https://www.kbinsure.co.kr/CG802130001.ec"
        original = b'<p>147,000</p>'
        changed = b'<p>149,000</p>'
        row = {"sample_id": "kb", "url": url, "format": "html", "cache_path": "kb/page.html",
               "sha256": sa.sha256_bytes(original), "content_hash_rule": vs.hch.RULE,
               "content_sha256": vs.hch.content_sha256(original, "www.kbinsure.co.kr")}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            out, raw = root / "out", root / "archive"
            state = out / vs.DETECT_STATE_DIR / "baselines.sqlite3"
            state.parent.mkdir(parents=True)
            with closing(sqlite3.connect(state)) as db, db:
                db.execute("PRAGMA user_version = 1")
                db.execute("""CREATE TABLE baselines (
                    sample_id TEXT, archive_safe INTEGER, url TEXT, format TEXT, seed_sha256 TEXT,
                    seed_content_sha256 TEXT, seed_content_hash_rule TEXT, sha256 TEXT, content_sha256 TEXT,
                    content_hash_rule TEXT, PRIMARY KEY (sample_id, archive_safe)
                )""")
                db.execute("INSERT INTO baselines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           ("kb", 1, url, "html", row["sha256"], row["content_sha256"], vs.hch.RULE,
                            sa.sha256_bytes(changed), vs.hch.content_sha256(changed, "www.kbinsure.co.kr"), vs.hch.RULE))
            result = self.run_kb_detect(out, row, changed, "--raw", raw.as_uri(), "--archive-new")
            self.assertEqual((result["status"], result["baseline_source"]), ("changed", "samples.csv"))

    def test_detect_reseeds_legacy_state_without_seed_or_archive_provenance(self):
        original = b'<p>147,000</p>'
        changed = b'<p>149,000</p>'
        row = {"sample_id": "kb", "url": "https://www.kbinsure.co.kr/CG802130001.ec",
               "format": "html", "cache_path": "kb/page.html", "sha256": sa.sha256_bytes(original),
               "content_hash_rule": vs.hch.RULE, "content_sha256": vs.hch.content_sha256(original, "www.kbinsure.co.kr")}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out"
            state = out / vs.DETECT_STATE_DIR / "baselines.sqlite3"
            state.parent.mkdir(parents=True)
            with closing(sqlite3.connect(state)) as db, db:
                db.execute("""CREATE TABLE baselines (
                    sample_id TEXT PRIMARY KEY, url TEXT NOT NULL, format TEXT NOT NULL,
                    sha256 TEXT NOT NULL, content_sha256 TEXT, content_hash_rule TEXT
                )""")
                db.execute("INSERT INTO baselines VALUES (?, ?, ?, ?, ?, ?)",
                           (row["sample_id"], row["url"], "html", sa.sha256_bytes(changed),
                            vs.hch.content_sha256(changed, "www.kbinsure.co.kr"), vs.hch.RULE))
            result = self.run_kb_detect(out, row, changed, "--keep-unarchived-changes-pending")
            self.assertEqual((result["status"], result.get("detail"), result["baseline_source"]),
                             ("changed", "pending_private_archive", "samples.csv"))
            result = self.run_kb_detect(out, row, original)
            self.assertEqual((result["status"], result["baseline_source"]), ("unchanged_bytes", "samples.csv"))

    def test_detect_reseeds_changed_source_identity_and_relearns_old_hash_rules(self):
        original = b'<p>October</p>'
        versions = [f'<p>December</p><!-- session {n} -->'.encode() for n in range(4)]
        row = {"sample_id": "kb", "url": "https://www.kbinsure.co.kr/old", "format": "html",
               "cache_path": "kb/page.html", "sha256": sa.sha256_bytes(original), "content_hash_rule": vs.hch.RULE,
               "content_sha256": vs.hch.content_sha256(original, "www.kbinsure.co.kr")}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "rows", return_value=[row]):
            out, report = Path(d) / "out", Path(d) / "report.json"
            args = ["detect", "--out", str(out), "--report", str(report)]
            cases = ((row["url"], "html-visible-text-v2", "changed", row["sha256"]),
                     (row["url"], vs.hch.RULE, "changed", sa.sha256_bytes(versions[0])),
                     (row["url"], vs.hch.RULE, "bytes_changed_content_same", sa.sha256_bytes(versions[1])),
                     ("https://www.kbinsure.co.kr/new", vs.hch.RULE, "changed", row["sha256"]))
            for body, (url, rule, status, baseline) in zip(versions, cases, strict=True):
                row["url"] = url
                with self.subTest(rule=rule, status=status, url=url), mock.patch.object(vs.hch, "RULE", rule), \
                        mock.patch.object(vs, "fetch", return_value=(body, "text/html", url)):
                    code, _ = self.run_main(args)
                    result, = json.loads(report.read_text())["results"]
                    self.assertEqual((code, result["status"], result["baseline_sha256"]), (0, status, baseline))

    def test_detect_does_not_advance_baseline_if_reporting_fails(self):
        original, current = b"%PDF-1.4 October", b"%PDF-1.4 December"
        row = {"sample_id": "s1", "url": "https://www.kyobo.com/source.pdf", "format": "pdf",
               "cache_path": "s1/source.pdf", "sha256": sa.sha256_bytes(original)}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "rows", return_value=[row]), \
                mock.patch.object(vs, "fetch", return_value=(current, "application/pdf", row["url"])):
            out, report = Path(d) / "out", Path(d) / "report.json"
            with self.assertRaises(IsADirectoryError):
                self.run_main(["detect", "--out", str(out), "--report", d])
            code, _ = self.run_main(["detect", "--out", str(out), "--report", str(report)])
            result, = json.loads(report.read_text())["results"]
            self.assertEqual((code, result["status"], result["baseline_sha256"]), (0, "changed", row["sha256"]))

    def test_detect_reserves_its_state_directory(self):
        row = {"sample_id": "s1", "url": "https://www.kyobo.com/source.pdf", "format": "pdf",
               "cache_path": f"{vs.DETECT_STATE_DIR}/baselines.sqlite3", "sha256": "0" * 64}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "rows", return_value=[row]), \
                mock.patch.object(vs, "fetch") as fetch, mock.patch("sys.stderr", new_callable=io.StringIO):
            out, report = Path(d) / "out", Path(d) / "report.json"
            code, _ = self.run_main(["detect", "--out", str(out), "--report", str(out / row["cache_path"])])
            self.assertEqual(code, 1)
            code, _ = self.run_main(["detect", "--out", str(out), "--report", str(report)])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(report.read_text())["summary"], {"unsafe_cache_path": 1})
            fetch.assert_not_called()
            self.assertFalse(out.exists())

    def test_detect_without_pdfplumber_writes_report_and_preserves_exit_status(self):
        body = b"%PDF-1.4 sample bytes"
        row = {"sample_id": "s1", "url": "https://www.kyobo.com/source.pdf", "format": "pdf",
               "cache_path": "s1/source.pdf", "sha256": sa.sha256_bytes(body)}
        cases = [(body, "unchanged_bytes", 0), (b"new PDF bytes", "changed", 0),
                 (OSError("offline"), "fetch_failed", 1)]
        for response, status, expected_code in cases:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as d:
                out = Path(d) / "downloads"
                report = Path(d) / "report.json"
                fetch = mock.Mock(side_effect=response) if isinstance(response, Exception) else \
                    mock.Mock(return_value=(response, "application/pdf", row["url"]))
                with mock.patch.object(vs, "rows", return_value=[row]), \
                        mock.patch.object(vs, "fetch", fetch):
                    code, _ = self.run_main(["detect", "--out", str(out), "--report", str(report)])
                self.assertEqual(code, expected_code)
                fetch.assert_called_once_with(row["url"], expected_format=row["format"])
                doc = json.loads(report.read_text())
                self.assertEqual(doc["check"], "detect")
                self.assertEqual(doc["summary"], {status: 1})
                self.assertIsNone(doc["tools"]["pdfplumber"])
                downloaded = out / row["cache_path"]
                if status == "fetch_failed":
                    self.assertFalse(downloaded.exists())
                else:
                    self.assertEqual(downloaded.read_bytes(), response)
                    self.assertEqual(doc["results"][0]["sha256_now"], sa.sha256_bytes(response))

    def test_reproduce_without_pdfplumber_stops_before_processing(self):
        with mock.patch.object(vs, "cmd_reproduce") as reproduce, \
                mock.patch.object(sa, "with_budget") as budget:
            code, output = self.run_main(["reproduce", "--cache", "unused"])
        self.assertEqual(code, 2)
        self.assertIn("pdfplumber is required (pip install pdfplumber==0.11.10)", output)
        reproduce.assert_not_called()
        budget.assert_not_called()

    def test_detect_with_only_robots_disallowed_samples_fails_without_requests(self):
        blocked = [r for r in vs.rows() if vs.urllib.parse.urlsplit(r["url"]).hostname == "pub.insure.or.kr"]
        self.assertEqual(len(blocked), 2)
        with tempfile.TemporaryDirectory() as d:
            out, report = Path(d) / "out", Path(d) / "report.json"
            with mock.patch.object(vs, "rows", return_value=blocked), mock.patch.object(vs, "fetch") as fetch:
                code, output = self.run_main(["detect", "--out", str(out), "--report", str(report)])
            self.assertEqual(code, 1)
            self.assertIn("fetch_failed 2 (of 2)", output)
            self.assertEqual(json.loads(report.read_text())["summary"], {"fetch_failed": 2})
            fetch.assert_not_called()
            self.assertFalse(out.exists())

    def test_reproduce_with_pdfplumber_dispatches(self):
        with mock.patch.object(vs, "cmd_reproduce", return_value=0) as reproduce:
            code, _ = self.run_main(["reproduce", "--cache", "unused"], pdfplumber=mock.Mock())
        self.assertEqual(code, 0)
        reproduce.assert_called_once()
        self.assertEqual(reproduce.call_args.args[0].cache, "unused")


class DetectExit(unittest.TestCase):
    """A green detect run must mean every source was observed: a fetch failure exits 1."""

    def run_detect(self, fetch):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            import argparse
            args = argparse.Namespace(raw=None, out=d, archive_new=False, report=str(Path(d) / "r.json"),
                                      endpoint_url=None, cache=None, derived=None, ocr=False)
            with mock.patch.object(vs, "fetch", side_effect=fetch), \
                    mock.patch("sys.stdout", new_callable=__import__("io").StringIO):
                code = vs.cmd_detect(args)
            return code, json.loads(Path(args.report).read_text())["summary"]

    def test_any_fetch_failure_fails_the_run(self):
        rows = [self.html_row("unused", b"x")]
        calls = {"n": 0}

        def fetch(url, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("blocked")
            return b"other bytes", "application/pdf", url
        with mock.patch.object(vs, "rows", return_value=rows):
            code, summary = self.run_detect(fetch)
        self.assertEqual(code, 1)
        self.assertEqual(summary.get("fetch_failed"), 1)
        self.assertEqual(sum(summary.values()), len(rows))

    def test_changed_sources_are_a_successful_observation(self):
        with mock.patch.object(vs, "rows", return_value=[self.html_row("unused", b"x")]):
            code, summary = self.run_detect(lambda url, **kw: (b"other bytes", "text/html", url))
        self.assertEqual(code, 0)
        self.assertNotIn("fetch_failed", summary)

    def test_traversing_cache_path_is_not_fetched_or_written(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "out"
            out.mkdir()
            row = self.html_row(__import__("html_content_hash").RULE, b"x")
            row["cache_path"] = "../escaped.html"
            args = __import__("argparse").Namespace(raw=None, out=str(out), archive_new=False,
                                                    report=str(Path(t) / "r.json"), endpoint_url=None,
                                                    cache=None, derived=None, ocr=False)
            fetch = mock.Mock(return_value=(b"y", "text/html"))
            with mock.patch.object(vs, "rows", return_value=[row]), mock.patch.object(vs, "fetch", fetch), \
                    mock.patch("sys.stdout", new_callable=__import__("io").StringIO):
                code = vs.cmd_detect(args)
            summary = json.loads(Path(args.report).read_text())["summary"]
            self.assertEqual(code, 1)
            self.assertEqual(summary, {"unsafe_cache_path": 1})
            fetch.assert_not_called()
            self.assertFalse((Path(t) / "escaped.html").exists())

    def test_reproduce_materializes_only_cache_paths_inside_cache(self):
        with tempfile.TemporaryDirectory() as t:
            cache = Path(t) / "cache"
            cache.mkdir()
            body = b"x"
            inside = cache / "inside.pdf"
            inside.write_bytes(body)
            (Path(t) / "outside.pdf").write_bytes(body)
            args = __import__("argparse").Namespace(raw=None, cache=str(cache))
            digest = sa.sha256_bytes(body)
            rows = [dict(sample_id="inside", sha256=digest, cache_path="inside.pdf"),
                    dict(sample_id="outside", sha256=digest, cache_path="../outside.pdf")]
            with vs.materialize(args, rows) as paths:
                self.assertEqual(paths, {"inside": inside})

    def test_oversized_body_is_fetch_failed_too_large(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            import argparse
            args = argparse.Namespace(raw=None, out=d, archive_new=False, report=str(Path(d) / "r.json"),
                                      endpoint_url=None, cache=None, derived=None, ocr=False)
            with mock.patch.object(vs, "fetch", side_effect=vs.FetchTooLarge("body exceeds 5 bytes")), \
                    mock.patch.object(vs, "rows", return_value=[self.html_row("unused", b"x")]), \
                    mock.patch("sys.stdout", new_callable=__import__("io").StringIO):
                code = vs.cmd_detect(args)
            doc = json.loads(Path(args.report).read_text())
            self.assertEqual(code, 1)
            self.assertEqual(doc["summary"], {"fetch_failed": len(doc["results"])})
            self.assertTrue(all(x["detail"].startswith("too_large:") for x in doc["results"]))
            self.assertFalse(any("sha256_now" in x for x in doc["results"]))
            self.assertEqual(list(Path(d).glob("*/")), [])  # nothing written for a refused body

    def html_row(self, rule, body):
        import html_content_hash as hch
        return {"sample_id": "s1", "url": "https://www.kyobo.com/p", "sha256": "0" * 64, "format": "html",
                "cache_path": "s1/page.html", "content_sha256": hch.content_sha256(body, "www.kyobo.com"),
                "content_hash_rule": rule}

    def detect_html(self, rule, before, after):
        from unittest import mock
        row = self.html_row(rule, before)
        with mock.patch.object(vs, "rows", return_value=[row]):
            return self.run_detect(lambda url, **kw: (after, "text/html", url))[1]

    def test_current_rule_hash_reports_bytes_changed_content_same(self):
        import html_content_hash as hch
        a = b'<a href="/d?id=7&jsessionid=A">x</a>'
        b = b'<a href="/d?id=7&jsessionid=B">x</a>'
        self.assertEqual(self.detect_html(hch.RULE, a, b), {"bytes_changed_content_same": 1})

    def test_sid_document_id_change_is_changed_not_same(self):
        import html_content_hash as hch
        a = b'<a href="/d?sid=1001">x</a>'
        b = b'<a href="/d?sid=1002">x</a>'
        self.assertEqual(self.detect_html(hch.RULE, a, b), {"changed": 1})

    def test_baseline_under_an_older_rule_is_not_compared(self):
        a = b'<a href="/d?id=7&jsessionid=A">x</a>'
        b = b'<a href="/d?id=7&jsessionid=B">x</a>'
        for rule in ("html-visible-text-v1", "html-visible-text-v2"):
            with self.subTest(rule=rule):
                self.assertEqual(self.detect_html(rule, a, b), {"changed": 1})

    def test_download_target_changes_are_changed_not_content_same(self):
        import html_content_hash as hch
        for before in (b'<a href=/old.pdf>terms</a>',
                       b'<a href="#" onclick="download(\'old.pdf\')">terms</a>',
                       b'<button onclick=download(\'old.pdf\')>terms</button>'):
            with self.subTest(before=before):
                self.assertEqual(self.detect_html(hch.RULE, before, before.replace(b"old.pdf", b"new.pdf")),
                                 {"changed": 1})


class RecordedRobotsPolicy(unittest.TestCase):
    def test_real_samples_are_reported_without_fetching_writing_or_archiving(self):
        # Exercise the real denominator, including both KLIA pages, with no network or archive.
        import argparse
        rows = vs.rows()
        blocked = [r for r in rows if vs.urllib.parse.urlsplit(r["url"]).hostname == "pub.insure.or.kr"]
        self.assertEqual({r["sample_id"] for r in blocked},
                         {"klia_pub_cancer_compare", "klia_pub_cancer_criteria"})
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(raw=(Path(d) / "unused").as_uri(), out=str(Path(d) / "out"),
                                      archive_new=True, report=str(Path(d) / "report.json"),
                                      endpoint_url=None)
            with mock.patch.object(vs, "fetch", side_effect=lambda url, **kw: (b"changed", "text/html", url)) as fetch, \
                    mock.patch.object(vs.sa, "put_raw", return_value=("key", "new")) as put_raw, \
                    mock.patch.object(vs.sa, "put_observation", return_value=("obs", "new")) as put_obs, \
                    mock.patch("sys.stdout", new_callable=io.StringIO):
                code = vs.cmd_detect(args)
            doc = json.loads(Path(args.report).read_text())
            self.assertEqual(code, 1)
            self.assertEqual(doc["summary"], {"changed": len(rows) - 2, "fetch_failed": 2})
            self.assertEqual(len(doc["results"]), len(rows))
            self.assertEqual([c.args[0] for c in fetch.call_args_list],
                             [r["url"] for r in rows if r not in blocked])
            self.assertEqual(put_raw.call_count, len(rows) - 2)
            self.assertEqual(put_obs.call_count, len(rows) - 2)
            for r in blocked:
                res = next(x for x in doc["results"] if x["sample_id"] == r["sample_id"])
                self.assertEqual(res["status"], "fetch_failed")
                self.assertTrue(res["detail"].startswith("robots_disallow:"))
                self.assertIn(vs.ROBOTS_POLICY_SOURCE, res["detail"])
                self.assertEqual(res["baseline_sha256"], r["sha256"])
                for key in ("sha256_now", "archived_object", "observation"):
                    self.assertNotIn(key, res)
                self.assertFalse((Path(args.out) / r["cache_path"]).exists())

    def test_policy_applies_to_host_regardless_of_path_case_port_or_scheme(self):
        for url in ("https://pub.insure.or.kr/", "http://PUB.INSURE.OR.KR:80/new/path?x=1",
                    "https://pub.insure.or.kr./download.pdf"):
            with self.subTest(url=url), mock.patch.object(vs.subprocess, "run") as run:
                with self.assertRaises(vs.RobotsDisallowed):
                    vs.fetch(url)
                run.assert_not_called()

    def test_policy_matches_hostname_not_url_substrings(self):
        for url in ("https://pub.insure.or.kr.www.kyobo.com/", "https://www.kyobo.com/pub.insure.or.kr",
                    "https://www.kyobo.com/?url=https://pub.insure.or.kr/", "https://www.klia.or.kr/"):
            with self.subTest(url=url):
                vs.check_recorded_robots_policy(url)

    def test_redirect_to_recorded_disallow_is_refused_before_request(self):
        handler = vs.PolicyRedirectHandler()
        req = vs.urllib.request.Request("https://www.kyobo.com/source")
        for code in (301, 302, 303, 307, 308):
            with self.subTest(code=code), mock.patch.object(
                    vs.urllib.request.HTTPRedirectHandler, "redirect_request") as redirect:
                with self.assertRaises(vs.RobotsDisallowed):
                    handler.redirect_request(req, None, code, "redirect", {}, "https://pub.insure.or.kr/p")
                redirect.assert_not_called()

    def test_permitted_redirect_uses_standard_handler(self):
        req = vs.urllib.request.Request("https://www.kyobo.com/source")
        redirected = vs.PolicyRedirectHandler().redirect_request(
            req, None, 302, "redirect", {}, "https://www.kyobo.com/new")
        self.assertEqual(redirected.full_url, "https://www.kyobo.com/new")

    def test_blocked_redirect_is_reported_and_not_retried(self):
        import argparse
        row = {"sample_id": "redirect", "url": "https://www.kyobo.com/source", "sha256": "0" * 64,
               "format": "html", "cache_path": "redirect/page.html"}
        opener = mock.Mock()
        opener.open.side_effect = vs.RobotsDisallowed("robots_disallow: redirected target")
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(raw=None, out=str(Path(d) / "out"), archive_new=False,
                                      report=str(Path(d) / "r.json"))
            # tool_version is mocked because report() probes pdftotext/tesseract with
            # subprocess.run(timeout=...), whose POSIX busy-wait polls the *global*
            # time.sleep this test patches (0.001s doubling to 0.05s). Under load those
            # polls land in the mock and masquerade as fetch retries.
            with mock.patch.object(vs, "rows", return_value=[row]), \
                    mock.patch.object(vs, "fetch", vs._fetch_https), \
                    mock.patch.object(vs, "tool_version", return_value=None), \
                    mock.patch.object(vs.urllib.request, "build_opener", return_value=opener) as build, \
                    mock.patch.object(vs.time, "sleep") as sleep, \
                    mock.patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(vs.cmd_detect(args), 1)
            self.assertIsInstance(build.call_args.args[0], vs.PolicyRedirectHandler)
            opener.open.assert_called_once()
            sleep.assert_not_called()
            doc = json.loads(Path(args.report).read_text())
            self.assertEqual(doc["summary"], {"fetch_failed": 1})
            self.assertEqual(doc["results"][0]["detail"], "robots_disallow: redirected target")
            self.assertFalse(Path(args.out).exists())


class FetchSizeCap(unittest.TestCase):
    """fetch() must stop reading at the cap instead of buffering an unbounded body (audit 1)."""

    class Resp:
        def __init__(self, data, length=None):
            import io
            from email.message import Message

            self.buf, self.reads = io.BytesIO(data), 0
            self.headers = Message()
            self.headers["Content-Type"] = "application/pdf"
            if length is not None:
                self.headers["Content-Length"] = str(length)
            self.status = 200

        def geturl(self):
            return "https://www.kyobo.com/x"

        def read(self, n=-1):
            self.reads += 1
            return self.buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fetch_with(self, resp, max_bytes):
        from unittest import mock
        opener = mock.Mock()
        opener.open.return_value = resp
        with mock.patch.object(vs.urllib.request, "build_opener", return_value=opener):
            return vs._fetch_https("https://www.kyobo.com/x", max_bytes=max_bytes)

    def test_body_at_the_cap_is_returned(self):
        pdf = (Path(__file__).resolve().parent / "fixtures/crawler/minimal.pdf").read_bytes()
        body, ctype, final_url = self.fetch_with(self.Resp(pdf), len(pdf))
        self.assertEqual((body, ctype, final_url), (pdf, "application/pdf", "https://www.kyobo.com/x"))

    def test_streamed_body_over_the_cap_is_refused(self):
        resp = self.Resp(b"x" * 100)
        with self.assertRaises(vs.FetchTooLarge):
            self.fetch_with(resp, 10)
        self.assertEqual(resp.buf.tell(), 11)  # stopped one byte past the cap, did not drain the rest

    def test_declared_content_length_over_the_cap_is_refused_unread(self):
        resp = self.Resp(b"x" * 100, length="100")
        with self.assertRaises(vs.FetchTooLarge):
            self.fetch_with(resp, 10)
        self.assertEqual(resp.reads, 0)


if __name__ == "__main__":
    unittest.main()
