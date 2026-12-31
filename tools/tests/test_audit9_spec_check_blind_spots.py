"""audit9-spec-check-blind-spots: G12/G17/G20 must not pass by only looking at the easy half.

G12 used to check the 02-contract test IDs only, so every 09 §6 product-purpose ID was
outside the design bundle's own checker. G17 locked only `Cargo.toml`/`Cargo.lock`, so
npm and Flutter manifests could be edited by any task without a declared conflict. G20
accepted any truthy `evidence` value, including a fixture-only claim or a missing-reason
placeholder. The README also quoted spec_check and ontology counts that no longer
matched their logs, and 03 said schema 0.2 while tasks.json said onjeon-tasks-0.3.

Every mutation works on an in-memory copy or a patched reader; the design bundle is not
written. The live-repository checks assert the current bundle passes and stays linked to
its logs.
"""
import copy
import importlib.util
import json
import re
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
_spec = importlib.util.spec_from_file_location("blind_spec_check", BUNDLE / "검증/spec_check.py")
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)

TASKS = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
RULES = json.loads((BUNDLE / "daemon_rules.json").read_text(encoding="utf-8"))


def run(D=None, T=None):
    sc.RESULTS.clear()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ResourceWarning)
        sc.run(str(ROOT), copy.deepcopy(TASKS) if T is None else T,
               copy.deepcopy(RULES) if D is None else D)
    out = list(sc.RESULTS)
    sc.RESULTS.clear()
    return out


def checks(res, prefix):
    return [r for r in res if r["check"].startswith(prefix)]


def one(res, prefix):
    found = checks(res, prefix)
    assert len(found) == 1, (prefix, [r["check"] for r in found])
    return found[0]


def tasks():
    return copy.deepcopy(TASKS)


def rules():
    return copy.deepcopy(RULES)


class Baseline(unittest.TestCase):
    def test_bundle_passes_and_new_checks_look_at_real_inputs(self):
        res = run()
        self.assertEqual([], [r for r in res if not r["ok"]], [r for r in res if not r["ok"]])
        self.assertEqual(1, len(checks(res, "G12c ")))
        self.assertTrue(one(res, "G12c ")["ok"])
        self.assertGreater(one(res, "G12c ")["detail"]["09 §6 ID 수"], 0)
        g17 = one(res, "G17 ")
        self.assertTrue(g17["ok"])
        self.assertGreater(g17["detail"]["검사한 파일 수"], 0)
        g20 = one(res, "G20 ")
        self.assertTrue(g20["ok"])
        self.assertGreater(g20["detail"]["기능 수"], 0)


class G12PurposeTestIds(unittest.TestCase):
    def test_every_section_six_id_is_in_the_static_list_and_registered(self):
        ids = set(re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)+)`",
                             (BUNDLE / "09_제품목적_대응표.md").read_text(encoding="utf-8")
                             .split("## 6.", 1)[1].split("## 7.", 1)[0]))
        self.assertTrue(ids)
        self.assertEqual(ids, set(sc.PURPOSE_TEST_IDS))
        have = {x for t in TASKS["tasks"] for x in t.get("required_test_ids", [])}
        self.assertEqual(set(), ids - have)

    def test_removing_each_section_six_id_fails_g12_and_g12c(self):
        for test_id in sorted(sc.PURPOSE_TEST_IDS):
            with self.subTest(test_id=test_id):
                data = tasks()
                for task in data["tasks"]:
                    task["required_test_ids"] = [
                        x for x in task.get("required_test_ids", []) if x != test_id]
                res = run(T=data)
                failed = [r for r in checks(res, "G12 ") if not r["ok"]]
                self.assertEqual(1, len(failed), [r["check"] for r in failed])
                self.assertIn(test_id, failed[0]["check"])
                self.assertFalse(one(res, "G12c ")["ok"])

    def test_id_only_in_tests_or_done_criteria_is_not_registration(self):
        data = tasks()
        task = next(t for t in data["tasks"] if t["id"] == "T-OP-08")
        task["required_test_ids"].remove("purpose-rows-all-closed")
        task["tests"] = task.get("tests", []) + ["purpose-rows-all-closed"]
        task["done_criteria"] = task.get("done_criteria", []) + ["purpose-rows-all-closed"]
        res = run(T=data)
        failed = [r for r in checks(res, "G12 ") if not r["ok"]]
        self.assertEqual(1, len(failed))
        self.assertIn("purpose-rows-all-closed", failed[0]["check"])

    def _read_replacing_section_six(self, old, new):
        original = sc.read

        def read(name):
            text = original(name)
            if name == "09_제품목적_대응표.md":
                return text.replace(old, new, 1)
            return text
        return mock.patch.object(sc, "read", read)

    def test_section_six_addition_not_in_the_static_list_fails_g12c(self):
        with self._read_replacing_section_six(
                "`purpose-rows-all-closed`(T-OP-08)",
                "`purpose-rows-all-closed`(T-OP-08), `new-purpose-id`(T-OP-08)"):
            res = run()
        result = one(res, "G12c ")
        self.assertFalse(result["ok"])
        self.assertIn("new-purpose-id", result["detail"]["목록 차이"])
        self.assertIn("new-purpose-id", result["detail"]["미등록"])

    def test_section_six_removal_fails_g12c_as_drift(self):
        with self._read_replacing_section_six(
                "`mobile-screen-accessibility`(T-MB-03)",
                "모바일 접근성 시험"):
            res = run()
        result = one(res, "G12c ")
        self.assertFalse(result["ok"])
        self.assertIn("mobile-screen-accessibility", result["detail"]["목록 차이"])

    def test_unparseable_or_empty_section_six_fails_closed(self):
        for replacement in ("## 6-최종 관문과의 연결", ""):
            with self.subTest(replacement=replacement[:20]):
                original = sc.read

                def read(name):
                    text = original(name)
                    if name != "09_제품목적_대응표.md":
                        return text
                    if not replacement:
                        return ""
                    return text.replace("## 6.", replacement, 1)
                with mock.patch.object(sc, "read", read):
                    res = run()
                result = one(res, "G12c ")
                self.assertFalse(result["ok"])
                self.assertEqual(0, result["detail"]["09 §6 ID 수"])


class G17SharedManifests(unittest.TestCase):
    def test_build_outputs_do_not_change_the_manifest_set(self):
        declared = {"web": {"allowed_paths": ["apps/web/package-lock.json"]}}
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            web = repo / "apps/web"
            web.mkdir(parents=True)
            (web / "package.json").touch()
            clean = sc.shared_manifest_paths(repo, declared)
            self.assertEqual(clean, ["apps/web/package-lock.json", "apps/web/package.json"])

            for path in ("apps/web/.next/package.json", "apps/web/dist/package.json",
                         "apps/mobile/.dart_tool/pubspec.yaml", "apps/mobile/build/pubspec.lock",
                         ".venv/lib/pyproject.toml"):
                output = repo / path
                output.parent.mkdir(parents=True)
                output.touch()
            self.assertEqual(sc.shared_manifest_paths(repo, declared), clean)

    def test_non_cargo_manifests_are_locked(self):
        data = tasks()
        by_id = {t["id"]: t for t in data["tasks"]}
        for task_id, manifest in (
                ("T-WB-01", "apps/web/package.json"),
                ("T-WB-01", "apps/web/package-lock.json"),
                ("T-MB-01", "apps/mobile/pubspec.yaml"),
                ("T-MB-01", "apps/mobile/pubspec.lock"),
                ("T-MB-03", "apps/mobile/pubspec.lock"),
                ("T-TW-04", "packages/twin-runtime/Cargo.toml")):
            with self.subTest(task=task_id, manifest=manifest):
                self.assertIn(manifest, by_id[task_id]["conflict_paths"])

    def test_allowed_npm_manifest_without_conflict_fails(self):
        data = tasks()
        task = next(t for t in data["tasks"] if t["id"] == "T-WB-01")
        task["conflict_paths"].remove("apps/web/package.json")
        result = one(run(T=data), "G17 ")
        self.assertFalse(result["ok"])
        self.assertTrue(any("T-WB-01" in item and "apps/web/package.json" in item
                            for item in result["detail"]["문제"]), result["detail"])

    def test_allowed_flutter_lock_without_conflict_fails(self):
        data = tasks()
        task = next(t for t in data["tasks"] if t["id"] == "T-MB-03")
        task["conflict_paths"].remove("apps/mobile/pubspec.lock")
        result = one(run(T=data), "G17 ")
        self.assertFalse(result["ok"])
        self.assertTrue(any("T-MB-03" in item and "apps/mobile/pubspec.lock" in item
                            for item in result["detail"]["문제"]), result["detail"])

    def test_manifest_glob_in_conflict_paths_still_locks(self):
        data = tasks()
        task = next(t for t in data["tasks"] if t["id"] == "T-WB-01")
        task["conflict_paths"].remove("apps/web/package.json")
        task["conflict_paths"].append("apps/web/package*.json")
        self.assertTrue(one(run(T=data), "G17 ")["ok"])

    def test_no_manifests_found_fails_instead_of_passing_vacuously(self):
        with mock.patch.object(sc, "shared_manifest_paths", return_value=[]):
            result = one(run(), "G17 ")
        self.assertFalse(result["ok"])
        self.assertEqual(0, result["detail"]["검사한 파일 수"])


class G20EvidenceContent(unittest.TestCase):
    def _mutate(self, mutate):
        data = tasks()
        feature = next(f for f in data["feature_registry"] if f["id"] == "entry-points")
        mutate(feature)
        return one(run(T=data), "G20 ")

    def test_empty_evidence_fails(self):
        result = self._mutate(lambda f: f.__setitem__("evidence", "   "))
        self.assertFalse(result["ok"])
        self.assertTrue(any("entry-points" in item for item in result["detail"]["문제"]))

    def test_truthy_non_string_evidence_fails(self):
        for value in (1, {"kind": "log"}, ["log"]):
            with self.subTest(value=value):
                result = self._mutate(lambda f, v=value: f.__setitem__("evidence", v))
                self.assertFalse(result["ok"])

    def test_placeholder_and_fixture_only_evidence_fails(self):
        for value in ("TBD", "추후 작성 예정", "합성 픽스처 통과", "fixture_only 기록",
                      "미확보 사유만 기록", "증거 없음"):
            with self.subTest(value=value):
                result = self._mutate(lambda f, v=value: f.__setitem__("evidence", v))
                self.assertFalse(result["ok"], value)

    def test_evidence_without_an_observable_artifact_fails(self):
        result = self._mutate(lambda f: f.__setitem__("evidence", "좋음"))
        self.assertFalse(result["ok"])

    def test_empty_or_non_string_acceptance_tests_fail(self):
        for value in ([], [""], ["   "], [1], None):
            with self.subTest(value=value):
                result = self._mutate(lambda f, v=value: f.__setitem__("acceptance_tests", v))
                self.assertFalse(result["ok"])

    def test_empty_or_unknown_task_list_fails(self):
        for value in ([], ["T-NOPE-99"], [1]):
            with self.subTest(value=value):
                result = self._mutate(lambda f, v=value: f.__setitem__("tasks", v))
                self.assertFalse(result["ok"])

    def test_excluded_feature_needs_a_real_scope_decision(self):
        data = tasks()
        feature = next(f for f in data["feature_registry"] if f["id"] == "entry-points")
        feature["excluded"] = True
        for value in ("", "   ", "TBD", "추후"):
            with self.subTest(value=value):
                feature["scope_decision"] = value
                self.assertFalse(one(run(T=data), "G20 ")["ok"])
        feature["scope_decision"] = "DEC-D-16, 승인된 범위 제외"
        self.assertTrue(one(run(T=data), "G20 ")["ok"])


class DocumentCounters(unittest.TestCase):
    def test_task_spec_schema_matches_tasks_json(self):
        text = (BUNDLE / "03_작업명세.md").read_text(encoding="utf-8")
        self.assertIn(f"schema {TASKS['schema'].removeprefix('onjeon-tasks-')}", text.splitlines()[2])
        self.assertNotIn("schema 0.2", text.splitlines()[2])

    def test_readme_spec_check_summary_is_the_preserved_log_summary(self):
        log = (BUNDLE / "검증/실행로그_spec_check.txt").read_text(encoding="utf-8")
        summaries = re.findall(r"^요약: (.+)$", log, re.M)
        self.assertEqual(1, len(summaries))
        readme = (BUNDLE / "README.md").read_text(encoding="utf-8")
        row = next(line for line in readme.splitlines()
                   if line.startswith("| `python3 -I ") and "spec_check.py" in line)
        self.assertIn(summaries[0], row)
        self.assertIn("보존", row)

    def test_preserved_spec_check_counts_are_current(self):
        res = run()
        mech = [r for r in res if r["kind"] == "기계"]
        presence = [r for r in res if r["kind"] != "기계"]
        self.assertTrue(mech)
        self.assertTrue(presence)
        expected = f"기계 검사 {sum(r['ok'] for r in mech)}/{len(mech)} · 존재 검사 {sum(r['ok'] for r in presence)}/{len(presence)}"
        log = (BUNDLE / "검증/실행로그_spec_check.txt").read_text(encoding="utf-8")
        self.assertIn(expected, log)

    def test_readme_ontology_count_matches_the_ontology_log(self):
        ontology = (ROOT / "docs/blueprint/proposals/온톨로지/검증/결과.txt").read_text(encoding="utf-8")
        summary = next(line for line in ontology.splitlines() if line.startswith("## 요약:"))
        self.assertIn("릴리스·문서 모델 시험 25/25", summary)
        readme = (BUNDLE / "README.md").read_text(encoding="utf-8")
        row = next(line for line in readme.splitlines()
                   if line.startswith("| `python3 -I ") and "ontology_check.py" in line)
        self.assertIn("릴리스·문서 모델 시험 25/25", row)
        self.assertNotIn("릴리스·문서 모델 시험 24/24", row)


if __name__ == "__main__":
    unittest.main()
