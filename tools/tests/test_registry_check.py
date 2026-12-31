"""Registry integrity: live snapshot, disposable regressions and the real CI command."""
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import registry_check as rc
from registry_normalize import HISTORICAL_TABLE

ROOT = Path(__file__).resolve().parents[2]
REG = ROOT / "data/registry"


class RegistryCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.reg = self.root / "data/registry"
        shutil.copytree(REG, self.reg)
        vocab = self.root / "packages/schemas/vocabulary.json"
        vocab.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "packages/schemas/vocabulary.json", vocab)
        self.manifest = self.root / rc.SUPERVISORY_REQUESTS
        self.manifest.parent.mkdir(parents=True)
        shutil.copy2(ROOT / rc.SUPERVISORY_REQUESTS, self.manifest)

    def rows(self, name, delimiter=","):
        with (self.reg / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f, delimiter=delimiter))

    def write(self, name, rows, delimiter=","):
        with (self.reg / name).open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=delimiter)
            writer.writeheader()
            writer.writerows(rows)

    def change(self, name, key, value, **changes):
        rows = self.rows(name)
        row = next(r for r in rows if r[key] == value)
        row.update(changes)
        self.write(name, rows)

    def assertFinding(self, expected):
        problems = rc.check(self.root)
        self.assertTrue(any(expected in p for p in problems), problems)

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.reg.glob("*.csv")}

    def copy_scripts(self):
        scripts = self.root / "tools"
        scripts.mkdir(exist_ok=True)
        for name in ("registry_check.py", "registry_normalize.py", "vocab_check.py"):
            shutil.copy2(ROOT / "tools" / name, scripts / name)

    def test_repository_passes_without_writing_and_historical_scope_is_independent_of_membership(self):
        before = self.snapshot()
        self.assertEqual(rc.check(self.root), [])
        self.assertEqual(self.snapshot(), before)
        historical = self.rows(HISTORICAL_TABLE)
        self.assertNotIn("status", historical[0])
        self.assertEqual(Counter(r["entity_evidence"] for r in historical),
                         Counter(two_or_more_sources=2, one_source=47))
        self.assertTrue(all(r["in_current_assoc_list"] == "false" for r in historical))
        self.assertEqual(Counter(r["historical_product_scope"] for r in historical),
                         Counter(in_scope=10, review_required=33, out_of_scope=6))
        for field in ("disclosure_status", "product_list_status"):
            self.assertEqual(Counter(r[field] for r in historical), Counter(unqueried=49))

        expected_successors = {
            "hist-nonlife-mg": "nonlife-yebyeol", "hist-nonlife-carrot": "nonlife-hanwha",
            "dart-1eb5f533": "life-miraeasset", "dart-592232da": "hist-nonlife-mg",
            "dart-9027ec66": "life-miraeasset", "dart-d8d5621b": "life-shinhan",
            "dart-471cd8bb": "life-miraeasset", "dart-da28807a": "dart-a3a75abb",
            "dart-a3a75abb": "life-kb", "dart-6da11385": "nonlife-hanwha",
        }
        self.assertEqual({r["insurer_id"]: r["successor_insurer_id"] for r in historical
                          if r["historical_product_scope"] == "in_scope"}, expected_successors)
        self.assertTrue(all((r["historical_product_scope"] == "out_of_scope") ==
                            r["insurer_id"].startswith("kidi-public-") for r in historical))

    def test_green_enters_historical_discovery_under_its_original_seller_id(self):
        green = next(r for r in self.rows(HISTORICAL_TABLE) if r["name_ko"] == "그린손해보험")
        self.assertEqual(green["insurer_id"], "dart-592232da")
        self.assertEqual(green["historical_product_scope"], "in_scope")
        self.assertEqual(green["product_list_status"], "unqueried")
        self.assertIn("awaiting_T-DT-04", green["product_list_reason_codes"].split(";"))
        self.assertEqual(green["successor_evidence_url"], "https://www.fsc.go.kr/po010103/70689")

    def test_hanil_awaits_t_dt_04_enumeration_after_scope_confirmation(self):
        hanil = next(r for r in self.rows(HISTORICAL_TABLE) if r["insurer_id"] == "dart-da28807a")
        self.assertEqual(hanil["product_list_status"], "unqueried")
        self.assertIn("awaiting_T-DT-04", hanil["product_list_reason_codes"].split(";"))

    def test_kookmin_and_handuk_enter_historical_discovery_under_original_seller_ids(self):
        rows = {r["insurer_id"]: r for r in self.rows(HISTORICAL_TABLE)}
        for insurer_id, name_ko in (("dart-1eb5f533", "국민생명보험"), ("dart-471cd8bb", "한덕생명보험")):
            with self.subTest(insurer_id=insurer_id):
                row = rows[insurer_id]
                self.assertEqual(row["name_ko"], name_ko)
                self.assertEqual(row["historical_product_scope"], "in_scope")
                self.assertEqual(row["successor_insurer_id"], "life-miraeasset")
                self.assertEqual(row["successor_evidence_url"],
                                 "https://www.law.go.kr/LSW/precInfoP.do?precSeq=70247")
                self.assertEqual(row["product_list_status"], "unqueried")
                self.assertIn("awaiting_T-DT-04", row["product_list_reason_codes"].split(";"))

    def test_historical_successor_evidence_points_to_issuer_filings(self):
        rows = {r["insurer_id"]: r for r in self.rows(HISTORICAL_TABLE)}
        expected = {
            "dart-9027ec66": "https://kind.krx.co.kr/external/2026/04/20/000545/20260420001513/11011.htm",
            "dart-da28807a": "https://www.kblife.co.kr/api/archive/archives/download/posting/130933/0",
            "dart-a3a75abb": "https://www.kbfg.com/common/jsp/fileDownUtil.jsp?" + urlencode({
                "filepath": "/kor/ir/disclosure/sales/__attachFile/2022회계연도_KB금융지주_영업보고서.pdf",
            }),
        }
        for insurer, filing in expected.items():
            with self.subTest(insurer=insurer):
                self.assertEqual(rows[insurer]["successor_evidence_url"], filing)

    def test_historical_registry_counts_match_readme_and_p01_evidence(self):
        rows = self.rows(HISTORICAL_TABLE)
        scopes = Counter(row["historical_product_scope"] for row in rows)
        linked = sum(bool(row["successor_insurer_id"]) for row in rows)
        readme = (REG / "README.md").read_text(encoding="utf-8")
        purpose = ROOT / "docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md"
        p01 = next(line for line in purpose.read_text(encoding="utf-8").splitlines()
                   if line.startswith("- P01의 과거 보험사 근거는"))

        for scope, count in scopes.items():
            with self.subTest(scope=scope):
                self.assertIn(f"`{scope}` {count}곳", readme)
        self.assertIn(f"`review_required` {scopes['review_required']}곳의 기관 유형", readme)
        self.assertIn(f"과거 목록에서 {linked}건을 근거와 함께 연결했다.", readme)
        self.assertIn(f"현행 협회 목록 밖 {len(rows)}행", p01)
        self.assertIn(f"{linked}곳에는 승계 기관을 연결했고", p01)
        self.assertIn(f"{scopes['review_required']}곳은 확인 대기", p01)
        self.assertIn(f"{scopes['out_of_scope']}곳은 범위 밖", p01)

    def test_historical_scope_rejects_invalid_disposition_reasons_and_progress(self):
        name = HISTORICAL_TABLE
        original = self.rows(name)
        cases = (
            ("hist-nonlife-mg", {"historical_product_scope": "excluded"}, "invalid historical_product_scope"),
            ("hist-nonlife-mg", {"in_current_assoc_list": "true"}, "requires in_current_assoc_list=false"),
            ("hist-nonlife-mg", {"historical_scope_reason": " "}, "missing historical_scope_reason"),
            ("hist-nonlife-mg", {"disclosure_gap_reason": ""}, "missing disclosure_gap_reason"),
            ("hist-nonlife-mg", {"product_list_reason": ""}, "missing product_list_reason"),
            ("hist-nonlife-carrot", {"product_list_reason_codes": ""}, "product_list_reason_codes must be"),
            ("kidi-public-5e3f7f", {"product_list_reason_codes": "awaiting_T-DT-04"}, "historical_out_of_scope"),
            ("dart-df7015d9", {"product_list_status": "archived"},
             "'review_required' requires product_list_status='unqueried'"),
        )
        for insurer, changes, expected in cases:
            with self.subTest(changes=changes):
                self.write(name, original)
                self.change(name, "insurer_id", insurer, **changes)
                self.assertFinding(expected)

    def test_historical_successor_requires_distinct_registered_insurer_and_evidence(self):
        name = HISTORICAL_TABLE
        original = self.rows(name)
        for successor in ("", "hist-nonlife-mg", "missing-insurer", "public-epost",
                          "kidi-public-326323", "dart-968e6028"):
            with self.subTest(successor=successor):
                self.write(name, original)
                self.change(name, "insurer_id", "hist-nonlife-mg", successor_insurer_id=successor)
                self.assertFinding(f"invalid successor_insurer_id {successor!r}")
        for url in ("", "http://example.invalid/notice", "https://", "https://[invalid",
                    "https://example.invalid/url with spaces"):
            with self.subTest(url=url):
                self.write(name, original)
                self.change(name, "insurer_id", "hist-nonlife-carrot", successor_evidence_url=url)
                self.assertFinding("successor_evidence_url must be a public HTTPS source")

    def test_historical_successor_chains_allow_multihop_and_reject_cycles(self):
        name = HISTORICAL_TABLE
        original = self.rows(name)
        by_id = {r["insurer_id"]: r for r in original}
        current = {r["insurer_id"] for r in self.rows("insurers.csv")}
        for start, expected_hops in (
            ("dart-592232da", ["dart-592232da", "hist-nonlife-mg", "nonlife-yebyeol"]),
            ("dart-da28807a", ["dart-da28807a", "dart-a3a75abb", "life-kb"]),
        ):
            with self.subTest(valid_chain=start):
                hops = [start]
                while hops[-1] in by_id and by_id[hops[-1]]["successor_insurer_id"]:
                    hops.append(by_id[hops[-1]]["successor_insurer_id"])
                self.assertEqual(hops, expected_hops)
                self.assertIn(hops[-1], current)
        self.assertEqual(rc.check(self.root), [])

        # Acyclic 3-hop chain through historical rows to a current insurer remains valid.
        self.change(name, "insurer_id", "dart-6da11385", successor_insurer_id="dart-592232da")
        self.assertEqual(rc.check(self.root), [])

        # 2-hop cycle: MG -> Green while Green -> MG never reaches 예별손보.
        self.write(name, original)
        self.change(name, "insurer_id", "hist-nonlife-mg", successor_insurer_id="dart-592232da")
        before = self.snapshot()
        problems = rc.check(self.root)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(problems, [
            "data/registry/excluded_or_historical.csv:2: "
            "circular successor_insurer_id chain: hist-nonlife-mg -> dart-592232da -> hist-nonlife-mg",
            "data/registry/excluded_or_historical.csv:12: "
            "circular successor_insurer_id chain: dart-592232da -> hist-nonlife-mg -> dart-592232da",
        ])

        # 3-hop cycle: Green -> MG -> Carrot -> Green.
        self.write(name, original)
        self.change(name, "insurer_id", "hist-nonlife-mg", successor_insurer_id="hist-nonlife-carrot")
        self.change(name, "insurer_id", "hist-nonlife-carrot", successor_insurer_id="dart-592232da")
        self.assertFinding(
            "circular successor_insurer_id chain: "
            "dart-592232da -> hist-nonlife-mg -> hist-nonlife-carrot -> dart-592232da"
        )

        # Tail leading into a 2-hop cycle: Carrot -> MG <-> Green.
        self.write(name, original)
        self.change(name, "insurer_id", "hist-nonlife-mg", successor_insurer_id="dart-592232da")
        self.change(name, "insurer_id", "hist-nonlife-carrot", successor_insurer_id="hist-nonlife-mg")
        self.assertFinding(
            "circular successor_insurer_id chain: "
            "hist-nonlife-carrot -> hist-nonlife-mg -> dart-592232da -> hist-nonlife-mg"
        )

    def test_successor_sector_column_is_required(self):
        for name in rc.ENTITY_TABLES:
            with self.subTest(name=name):
                original = self.rows(name)
                self.write(name, [{key: value for key, value in row.items() if key != "sector"}
                                  for row in original])
                self.assertFinding(f"{name}:1: missing required columns: sector")
                self.write(name, original)

    def test_source_map_preserves_all_entities_and_excludes_historical_rows(self):
        before = self.snapshot()
        links = rc.source_map(self.root)
        sources = {s["source_id"] for s in self.rows("sources.csv")}
        for table in rc.ENTITY_TABLES:
            for row in self.rows(table):
                entity = links[row["insurer_id"]]
                self.assertEqual(entity["table"], table)
                self.assertLessEqual(set(entity["source_ids"]), sources)
                if table == "excluded_or_historical.csv":
                    self.assertFalse(entity["in_denominator"])
        self.assertEqual(len(links), sum(len(self.rows(t)) for t in rc.ENTITY_TABLES))
        self.assertEqual(self.snapshot(), before)

    def test_hyundai_note_describes_initial_js_shell_and_failed_tls_followup(self):
        row = next(r for r in self.rows("insurers.csv") if r["insurer_id"] == "nonlife-hyundai")
        self.assertEqual(row["home_access"], "tls_error")
        self.assertIn("200_js_shell -> tls_handshake_fail", row["home_access_detail"])
        for phrase in ("초기", "200_js_shell", "후속", "tls_handshake_fail", "공시실 URL 미확인"):
            self.assertIn(phrase, row["notes"])
        self.assertNotIn("홈페이지는 응답했으나 정적 HTML에서 상품공시 링크를 찾지 못함", row["notes"])
        attempts = [r for r in self.rows("access_log.csv") if r["purpose"].endswith(":nonlife-hyundai")]
        self.assertEqual([r["host_access"] for r in attempts], ["js_shell", "tls_error"])

    def test_each_original_dangling_id_is_rejected(self):
        cases = [
            ("access_log.csv", "purpose", "homepage:public-epost", "homepage:other-epost", ":84:"),
            ("access_log.csv", "purpose", "homepage:nonlife-mitsuisumitomo-kr",
             "homepage:nonlife-mitsuisumitomo", ":77:"),
            ("sources.csv", "source_id", "homepage_nonlife-mitsuisumitomo-kr",
             "homepage_nonlife-mitsuisumitomo", ":49:"),
        ]
        for name, key, good, bad, line in cases:
            with self.subTest(name=name, bad=bad):
                self.change(name, key, good, **{key: bad})
                self.assertFinding(f"{name}{line}")
                self.assertFinding("unknown insurer_id")
                self.change(name, key, bad, **{key: good})

    def test_all_entity_purpose_and_source_prefixes_validate_ids(self):
        for prefix in rc.PREFIXES:
            with self.subTest(prefix=prefix):
                rows = self.rows("access_log.csv")
                original = rows[0]["purpose"]
                rows[0]["purpose"] = f"{prefix}:missing"
                self.write("access_log.csv", rows)
                self.assertFinding("purpose references unknown insurer_id 'missing'")
                rows[0]["purpose"] = original
                self.write("access_log.csv", rows)
                rows = self.rows("sources.csv")
                original = rows[0]["source_id"]
                rows[0]["source_id"] = f"{prefix}_missing"
                self.write("sources.csv", rows)
                self.assertFinding("source_id references unknown insurer_id 'missing'")
                rows[0]["source_id"] = original
                self.write("sources.csv", rows)

    def test_listed_in_references_are_checked_in_all_entity_tables(self):
        for name in rc.ENTITY_TABLES:
            rows = self.rows(name)
            original = rows[0]["listed_in"]
            rows[0]["listed_in"] += ";absent_source"
            self.write(name, rows)
            self.assertFinding("listed_in references unknown source_id 'absent_source'")
            rows[0]["listed_in"] = original
            self.write(name, rows)

    def test_listed_in_cannot_be_cleared_for_a_non_seed(self):
        self.change("insurers.csv", "insurer_id", "life-hanwha", listed_in="")
        self.assertFinding("insurers.csv:2: listed_in is empty for non-seed 'life-hanwha'")

    def test_snapshot_row_counts_reject_a_missing_record_in_each_table_and_survey(self):
        for name, column, date, expected in (
            ("insurers.csv", None, None, 53),
            ("cooperatives_and_others.csv", None, None, 16),
            ("excluded_or_historical.csv", None, None, 49),
            ("sources.csv", "retrieved_at", "2026-10-09", 66),
            ("access_log.csv", "attempted_at", "2026-10-09", 98),
            ("sources.csv", "retrieved_at", "2026-11-10", 9),
            ("access_log.csv", "attempted_at", "2026-11-10", 14),
        ):
            with self.subTest(name=name, date=date):
                original = (self.reg / name).read_bytes()
                rows = self.rows(name)
                i = next(i for i, row in enumerate(rows) if date is None or row[column].startswith(date))
                del rows[i]
                self.write(name, rows)
                date_label = f"{date!r}: " if date else ""
                self.assertFinding(f"{name}:1: {date_label}expected {expected} data rows, got {expected - 1}")
                (self.reg / name).write_bytes(original)

    def test_snapshot_count_rejects_date_drift_even_with_the_same_total(self):
        self.change("access_log.csv", "purpose", "source:klia_home.html", attempted_at="2026-10-10T04:21:35Z")
        self.assertFinding("'2026-10-09': expected 98 data rows, got 97")
        self.assertFinding("'2026-10-10': expected 0 data rows, got 1")

    def test_access_digest_cli_maps_each_reachable_200_to_its_exact_evidence(self):
        self.copy_scripts()
        command = [sys.executable, "-I", "tools/registry_check.py", "--access-digests"]
        before = self.snapshot()
        manifest_before = self.manifest.read_bytes()
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        report = list(csv.DictReader(result.stdout.splitlines()))
        access = {str(i): r for i, r in enumerate(self.rows("access_log.csv"), 2)
                  if r["http_code"] == "200" and r["host_access"] == "reachable"}
        sources = {r["source_id"]: r for r in self.rows("sources.csv")}
        requests = {str(i): r for i, r in enumerate(self.rows(self.manifest, delimiter="\t"), 2)}
        self.assertEqual([r["line"] for r in report], list(access))
        self.assertEqual(Counter(r["digest_kind"] for r in report),
                         Counter(response_body=63, access_record_only=5))
        self.assertEqual([r["line"] for r in report if r["digest_kind"] == "access_record_only"],
                         ["10", "14", "15", "20", "27"])
        self.assertEqual(sum(r["evidence"].startswith(rc.SUPERVISORY_REQUESTS) for r in report), 14)
        dart = {r["purpose"]: r["evidence"] for r in report if r["purpose"].startswith("source:dart_search_")}
        self.assertEqual(dart, {
            "source:dart_search_6511_p1.html": "data/registry/sources.csv#dart_ind_6511",
            "source:dart_search_6512_p1.html": "data/registry/sources.csv#dart_ind_6512",
            "source:dart_search_651_p1.html": "data/registry/sources.csv#dart_ind_651_p1",
            "source:dart_search_651_p2.html": "data/registry/sources.csv#dart_ind_651_p2",
            "source:dart_search_652_p1.html": "data/registry/sources.csv#dart_ind_652",
        })
        for record in report:
            with self.subTest(line=record["line"], purpose=record["purpose"]):
                row = access[record["line"]]
                for field in ("attempted_at", "purpose", "url", "final_url"):
                    self.assertEqual(record[field], row[field])
                evidence = record["evidence"]
                self.assertRegex(record["sha256"], r"^[0-9a-f]{64}$")
                if record["digest_kind"] == "access_record_only":
                    self.assertEqual(evidence, f"data/registry/access_log.csv:{record['line']}")
                    payload = json.dumps(row, ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":")).encode("utf-8")
                    self.assertEqual(record["sha256"], hashlib.sha256(payload).hexdigest())
                elif evidence.startswith("data/registry/sources.csv#"):
                    source = sources[evidence.split("#", 1)[1]]
                    self.assertEqual((row["attempted_at"], row["url"]), (source["retrieved_at"], source["url"]))
                    self.assertEqual(record["final_url"], rc.expected_source_final_url(source))
                    self.assertEqual(source["sha256"], record["sha256"])
                else:
                    request = requests[evidence.rsplit(":", 1)[1]]
                    self.assertEqual((row["attempted_at"], row["url"]), (request["started_at"], request["url"]))
                    self.assertEqual(record["final_url"], request["final_url"])
                    self.assertEqual(request["sha256"], record["sha256"])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.manifest.read_bytes(), manifest_before)

        self.change("sources.csv", "source_id", "klia_home", retrieved_at="2026-10-09T04:21:36Z")
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("access_log.csv:2: no matching response SHA-256", result.stderr)

    def test_access_digest_cli_rejects_mismatched_final_url_against_sources_and_manifest(self):
        self.copy_scripts()
        command = [sys.executable, "-I", "tools/registry_check.py", "--access-digests"]
        access_original = (self.reg / "access_log.csv").read_bytes()
        sources_original = (self.reg / "sources.csv").read_bytes()
        access_cases = (
            ("disclosure:life-aia",
             dict(final_url="https://www.aia.co.kr/ko/disclosure/our-products.html"),
             "access_log.csv:85: source_id 'disclosure_life-aia' expects final_url "
             "'https://www.aia.co.kr/ko/disclosure/our-products/disclosing-process.html'"),
            ("homepage:life-aia",
             dict(final_url="https://www.aia.co.kr/"),
             "access_log.csv:57: source_id 'homepage_life-aia' expects final_url 'https://www.aia.co.kr/ko.html'"),
            ("homepage_redirect:nonlife-db",
             dict(final_url="https://www.idbins.com/main.do"),
             "access_log.csv:92: source_id 'homepage_redirect_nonlife-db' expects final_url "
             "'https://www.idbins.com/FWMAIV0001.do'"),
            ("disclosure:life-bnpcardif",
             dict(final_url=""),
             "access_log.csv:86: source_id 'disclosure_life-bnpcardif' expects final_url "
             "'https://www.cardif.co.kr/disclosure/product/papag001.do'"),
            ("disclosure:life-bnpcardif",
             dict(final_url="https://www.cardif.co.kr/other.do"),
             "access_log.csv:86: source_id 'disclosure_life-bnpcardif' expects final_url "
             "'https://www.cardif.co.kr/disclosure/product/papag001.do'"),
            ("source:klia_home.html",
             dict(final_url="https://www.klia.or.kr/"),
             "access_log.csv:2: source_id 'klia_home' expects final_url ''"),
            ("probe:fisis_home.html",
             dict(final_url="https://fisis.fss.or.kr/"),
             f"access_log.csv:100: no matching supervisory request for 'probe:fisis_home.html' "
             f"(conflicts with {rc.SUPERVISORY_REQUESTS}:2)"),
            ("disclosure:life-aia",
             dict(host="example.invalid"),
             "access_log.csv:85: host='example.invalid' disagrees with url"),
        )
        for purpose, changes, expected in access_cases:
            with self.subTest(table="access_log.csv", purpose=purpose, changes=changes):
                self.change("access_log.csv", "purpose", purpose, **changes)
                before = self.snapshot()
                result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(expected, result.stderr)
                self.assertEqual(self.snapshot(), before)
                (self.reg / "access_log.csv").write_bytes(access_original)

        # Non-200 entity pages must also match their recorded final_url.
        self.change("access_log.csv", "purpose", "homepage:life-abl", final_url="https://www.abllife.co.kr/moved")
        self.assertFinding("sources.csv:24: no matching access_log observation for 'homepage:life-abl'")
        (self.reg / "access_log.csv").write_bytes(access_original)

        source_cases = (
            ("disclosure_life-aia", "",
             "access_log.csv:85: source_id 'disclosure_life-aia' expects final_url "
             "'https://www.aia.co.kr/ko/disclosure/our-products.html'"),
            ("disclosure_life-aia", "final_url=https://www.aia.co.kr/ko/disclosure/other.html",
             "access_log.csv:85: source_id 'disclosure_life-aia' expects final_url "
             "'https://www.aia.co.kr/ko/disclosure/other.html'"),
            ("disclosure_life-aia", "final_url=",
             "sources.csv:54: invalid final_url note 'final_url=' for source_id 'disclosure_life-aia'"),
            ("disclosure_life-aia", "redirected without prefix",
             "sources.csv:54: invalid final_url note 'redirected without prefix' for source_id 'disclosure_life-aia'"),
            ("klia_home", "[KLIA] final_url=https://www.klia.or.kr/",
             "sources.csv:12: invalid final_url note '[KLIA] final_url=https://www.klia.or.kr/' for source_id 'klia_home'"),
        )
        for source_id, notes, expected in source_cases:
            with self.subTest(table="sources.csv", source_id=source_id, notes=notes):
                self.change("sources.csv", "source_id", source_id, notes=notes)
                self.assertFinding(expected)
                (self.reg / "sources.csv").write_bytes(sources_original)

    def test_access_digest_check_rejects_invalid_source_hashes_and_ambiguous_observations(self):
        original = (self.reg / "sources.csv").read_bytes()
        for bad in ("", "a" * 63, "g" * 64):
            with self.subTest(hash=bad):
                self.change("sources.csv", "source_id", "klia_member", sha256=bad)
                self.assertFinding("sources.csv:2: invalid SHA-256 for source_id 'klia_member'")
                (self.reg / "sources.csv").write_bytes(original)

        sources = self.rows("sources.csv")
        source = dict(sources[0], source_id="conflicting_klia_member", sha256="a" * 64)
        self.write("sources.csv", [source, *sources[:-1]])
        self.assertFinding("duplicate HTTP 200 source observation")
        (self.reg / "sources.csv").write_bytes(original)
        attempts = self.rows("access_log.csv")
        attempts[1] = dict(attempts[0])
        self.write("access_log.csv", attempts)
        self.assertFinding("access_log.csv:3: duplicate access observation")

    def test_access_record_hashes_cannot_replace_response_body_hashes(self):
        for digest in rc.LEGACY_ACCESS_RECORD_DIGESTS:
            with self.subTest(digest=digest):
                self.change("sources.csv", "source_id", "klia_member", sha256=digest)
                self.assertFinding("access record hash cannot serve as response SHA-256")
                self.assertFinding("expected 63 response body digests, got 62")

    def test_access_record_digest_applies_only_to_the_original_probes(self):
        self.change("access_log.csv", "purpose", "source:dart_dsae001.html",
                    detail="changed historical request evidence")
        self.assertFinding("access_log.csv:27: no matching response SHA-256 for 'source:dart_dsae001.html'")

    def test_swapping_same_url_dart_source_timestamps_rejects_both_digest_links(self):
        rows = self.rows("sources.csv")
        life, nonlife = (next(row for row in rows if row["source_id"] == f"dart_ind_{code}")
                         for code in (6511, 6512))
        self.assertEqual(life["url"], nonlife["url"])
        life["retrieved_at"], nonlife["retrieved_at"] = nonlife["retrieved_at"], life["retrieved_at"]
        self.write("sources.csv", rows)
        self.assertFinding("access_log.csv:34: source_id 'dart_ind_6511' expects purpose "
                           "'source:dart_search_6511_p1.html'")
        self.assertFinding("access_log.csv:35: source_id 'dart_ind_6512' expects purpose "
                           "'source:dart_search_6512_p1.html'")

    def test_success_cannot_be_hidden_by_changing_http_code_or_curl_result(self):
        original = (self.reg / "access_log.csv").read_bytes()
        for changes in (dict(http_code="302"), dict(curl_exit="28"), dict(result="302"),
                        dict(http_code="302", result="302")):
            with self.subTest(changes=changes):
                self.change("access_log.csv", "purpose", "source:klia_home.html", **changes)
                self.assertFinding("access_log.csv:2: inconsistent reachable HTTP 200 observation")
                (self.reg / "access_log.csv").write_bytes(original)

    def test_supervisory_success_cannot_be_hidden_by_access_status_fields(self):
        self.copy_scripts()
        command = [sys.executable, "-I", "tools/registry_check.py", "--access-digests"]
        original = (self.reg / "access_log.csv").read_bytes()
        for changes, finding in (
            (dict(http_code="302", result="302"),
             f"probe:fisis_home.html' (conflicts with {rc.SUPERVISORY_REQUESTS}:2)"),
            (dict(result="200_js_shell", host_access="js_shell"),
             "inconsistent reachable HTTP 200 observation for 'probe:fisis_home.html'"),
        ):
            with self.subTest(changes=changes):
                self.change("access_log.csv", "purpose", "probe:fisis_home.html", **changes)
                result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(finding, result.stderr)
                (self.reg / "access_log.csv").write_bytes(original)

    def test_evidence_cannot_be_orphaned_by_changing_a_request_key_and_status(self):
        original = (self.reg / "access_log.csv").read_bytes()
        for purpose, timestamp, finding in (
            ("source:klia_home.html", "2026-10-09T04:21:36Z",
             "no matching access_log observation for HTTP 200 source_id 'klia_home'"),
            ("probe:fisis_home.html", "2026-11-10T11:09:05Z",
             f"{rc.SUPERVISORY_REQUESTS}:2: no matching access_log observation"),
        ):
            with self.subTest(purpose=purpose):
                self.change("access_log.csv", "purpose", purpose, attempted_at=timestamp,
                            http_code="302", result="302")
                self.assertFinding(finding)
                (self.reg / "access_log.csv").write_bytes(original)

    def test_original_hashed_access_record_cannot_be_hidden_by_redirect_fields(self):
        self.change("access_log.csv", "purpose", "source:dart_dsae001.html", http_code="302", result="302")
        self.assertFinding("missing 1 original reachable HTTP 200 access record")

    def test_supervisory_digests_require_the_original_request_and_agreement_with_sources(self):
        manifest = self.rows(self.manifest, delimiter="\t")
        self.write(self.manifest, manifest[1:], delimiter="\t")
        self.assertFinding("no matching supervisory request for 'probe:fisis_home.html'")
        for index, changes, expected in (
            (0, dict(final_url="https://fisis.fss.or.kr/"), "no matching supervisory request"),
            (0, dict(sha256="g" * 64), "invalid response SHA-256"),
            (0, dict(http_code="302"), "no matching supervisory request"),
            (0, dict(url="https://fisis.fss.or.kr/unknown"), "no matching supervisory request"),
            (2, dict(method="GET"), "no matching supervisory request"),
            (4, dict(post_data="partDiv=I&baseMonth=202606"), "no matching supervisory request"),
            (4, dict(sha256="a" * 64), "conflicting response SHA-256"),
            (1, manifest[0], "duplicate request"),
        ):
            with self.subTest(index=index, changes=changes):
                modified = list(manifest)
                modified[index] = dict(manifest[index], **changes)
                self.write(self.manifest, modified, delimiter="\t")
                self.assertFinding(expected)
        self.manifest.unlink()
        self.assertFinding(f"{rc.SUPERVISORY_REQUESTS}:1: cannot read TSV")

    def test_supervisory_request_purposes_cannot_be_mislabeled_or_swapped(self):
        self.copy_scripts()
        command = [sys.executable, "-I", "tools/registry_check.py", "--access-digests"]
        access_original = (self.reg / "access_log.csv").read_bytes()
        manifest_original = self.manifest.read_bytes()
        self.assertEqual(len(rc.SUPERVISORY_NON_SOURCE_PURPOSES), 5)
        self.assertEqual(len(rc.SUPERVISORY_REQUEST_SPECS), 14)

        cases = (
            ("probe:fisis_home.html", "meta:fsv302_getPartDiv.json", 100, 2),
            ("discover:fsv302.jsp", "probe:fisis_home.html", 101, 3),
            ("meta:fsv302_getPartDiv.json", "meta:fsv000_selectEndMonth.json", 102, 4),
            ("meta:fsv000_selectEndMonth.json", "discover:fsv302.jsp", 103, 5),
            ("probe:fine_home.html", "probe:fisis_home.html", 106, 8),
            ("source:fisis_20261110_life_list.json", "source:fisis_20261110_nonlife_list.json", 104, 6),
        )
        for original_purpose, bad_purpose, access_line, manifest_line in cases:
            with self.subTest(original=original_purpose, bad=bad_purpose):
                self.change("access_log.csv", "purpose", original_purpose, purpose=bad_purpose)
                before = self.snapshot()
                result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(
                    f"access_log.csv:{access_line}: supervisory request {rc.SUPERVISORY_REQUESTS}:{manifest_line} "
                    f"expects purpose {original_purpose!r}, got {bad_purpose!r}",
                    result.stderr,
                )
                self.assertEqual(self.snapshot(), before)
                (self.reg / "access_log.csv").write_bytes(access_original)

        # Swapping two non-source supervisory purposes must reject both rows.
        attempts = self.rows("access_log.csv")
        probe = next(r for r in attempts if r["purpose"] == "probe:fisis_home.html")
        meta = next(r for r in attempts if r["purpose"] == "meta:fsv302_getPartDiv.json")
        probe["purpose"], meta["purpose"] = meta["purpose"], probe["purpose"]
        self.write("access_log.csv", attempts)
        problems = rc.check(self.root)
        self.assertTrue(any("access_log.csv:100:" in p and "expects purpose 'probe:fisis_home.html'" in p
                            for p in problems), problems)
        self.assertTrue(any("access_log.csv:102:" in p and "expects purpose 'meta:fsv302_getPartDiv.json'" in p
                            for p in problems), problems)
        (self.reg / "access_log.csv").write_bytes(access_original)

        # Direct matcher also rejects a mislabeled purpose.
        attempt = next(r for r in self.rows("access_log.csv") if r["purpose"] == "probe:fisis_home.html")
        request = self.rows(self.manifest, delimiter="\t")[0]
        self.assertTrue(rc.matches_manifest_request(attempt, request))
        self.assertFalse(rc.matches_manifest_request(dict(attempt, purpose="meta:fsv302_getPartDiv.json"), request))

        # Editing both access_log.csv and requests.tsv to a non-200 status or unknown endpoint still fails.
        for access_changes, manifest_changes in (
            (dict(http_code="302", result="302"), dict(http_code="302")),
            (dict(url="https://fisis.fss.or.kr/unknown", final_url="https://fisis.fss.or.kr/unknown"),
             dict(url="https://fisis.fss.or.kr/unknown", final_url="https://fisis.fss.or.kr/unknown")),
        ):
            with self.subTest(access_changes=access_changes):
                self.change("access_log.csv", "purpose", "probe:fisis_home.html", **access_changes)
                manifest = self.rows(self.manifest, delimiter="\t")
                manifest[0].update(manifest_changes)
                self.write(self.manifest, manifest, delimiter="\t")
                self.assertFinding(
                    f"access_log.csv:100: no matching supervisory request for 'probe:fisis_home.html' "
                    f"(conflicts with {rc.SUPERVISORY_REQUESTS}:2)"
                )
                (self.reg / "access_log.csv").write_bytes(access_original)
                self.manifest.write_bytes(manifest_original)

    def test_supervisory_request_cannot_be_replaced_by_duplicate_preserving_counts(self):
        self.copy_scripts()
        access_original = (self.reg / "access_log.csv").read_bytes()
        manifest_original = self.manifest.read_bytes()

        # Reproduce count-preserving replacement: replace Fine homepage probe with a copy
        # of the FISIS homepage probe in both inputs while keeping the original timestamps.
        manifest = self.rows(self.manifest, delimiter="\t")
        manifest[6] = dict(manifest[0], seq=manifest[6]["seq"],
                           started_at=manifest[6]["started_at"],
                           finished_at=manifest[6]["finished_at"])
        self.write(self.manifest, manifest, delimiter="\t")

        attempts = self.rows("access_log.csv")
        fisis_attempt = next(r for r in attempts if r["purpose"] == "probe:fisis_home.html")
        fine_index = next(i for i, r in enumerate(attempts) if r["purpose"] == "probe:fine_home.html")
        attempts[fine_index] = dict(fisis_attempt, attempted_at=attempts[fine_index]["attempted_at"])
        self.write("access_log.csv", attempts)

        self.assertEqual(len(self.rows(self.manifest, delimiter="\t")), 14)
        self.assertEqual(sum(r["attempted_at"].startswith("2026-11-10T") for r in self.rows("access_log.csv")), 14)

        expected_duplicate = (
            f"{rc.SUPERVISORY_REQUESTS}:8: duplicate supervisory request "
            "('GET', 'https://fisis.fss.or.kr/', '') (already recorded at line 2)"
        )
        expected_missing = (
            f"{rc.SUPERVISORY_REQUESTS}:1: missing expected supervisory request 'probe:fine_home.html' "
            "(('GET', 'https://fine.fss.or.kr/fine/main/main.do?menuNo=900000', ''))"
        )
        problems = rc.check(self.root)
        self.assertIn(expected_duplicate, problems)
        self.assertIn(expected_missing, problems)

        for flag, error_stream in (([], "stdout"), (["--access-digests"], "stderr"), (["--denominator"], "stderr")):
            with self.subTest(flag=flag):
                before = self.snapshot()
                manifest_before = self.manifest.read_bytes()
                result = subprocess.run(
                    [sys.executable, "-I", "tools/registry_check.py", *flag],
                    cwd=self.root, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                errors = getattr(result, error_stream)
                other = result.stderr if error_stream == "stdout" else result.stdout
                self.assertEqual(other, "")
                self.assertIn(expected_duplicate, errors)
                self.assertIn(expected_missing, errors)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.manifest.read_bytes(), manifest_before)

        (self.reg / "access_log.csv").write_bytes(access_original)
        self.manifest.write_bytes(manifest_original)

        # Count-preserving replacement of POST metadata requests is also rejected.
        manifest = self.rows(self.manifest, delimiter="\t")
        manifest[3] = dict(manifest[2], seq=manifest[3]["seq"],
                           started_at=manifest[3]["started_at"],
                           finished_at=manifest[3]["finished_at"])
        self.write(self.manifest, manifest, delimiter="\t")
        attempts = self.rows("access_log.csv")
        part_div = next(r for r in attempts if r["purpose"] == "meta:fsv302_getPartDiv.json")
        end_month_index = next(i for i, r in enumerate(attempts) if r["purpose"] == "meta:fsv000_selectEndMonth.json")
        attempts[end_month_index] = dict(part_div, attempted_at=attempts[end_month_index]["attempted_at"])
        self.write("access_log.csv", attempts)
        problems = rc.check(self.root)
        self.assertIn(
            f"{rc.SUPERVISORY_REQUESTS}:5: duplicate supervisory request "
            "('POST', 'https://fisis.fss.or.kr/fss/wa/fsv302_getPartDiv.do', '') (already recorded at line 4)",
            problems,
        )
        self.assertIn(
            f"{rc.SUPERVISORY_REQUESTS}:1: missing expected supervisory request 'meta:fsv000_selectEndMonth.json' "
            "(('POST', 'https://fisis.fss.or.kr/fss/wa/fsv000_selectEndMonth.do', ''))",
            problems,
        )
        (self.reg / "access_log.csv").write_bytes(access_original)
        self.manifest.write_bytes(manifest_original)

        # An extra duplicate manifest row or an unexpected manifest identity is also rejected.
        manifest = self.rows(self.manifest, delimiter="\t")
        extra = dict(manifest[0], seq="15", started_at="2026-11-10T11:09:50Z", finished_at="2026-11-10T11:09:51Z")
        self.write(self.manifest, [*manifest, extra], delimiter="\t")
        self.assertFinding(
            f"{rc.SUPERVISORY_REQUESTS}:16: duplicate supervisory request "
            "('GET', 'https://fisis.fss.or.kr/', '') (already recorded at line 2)"
        )
        self.manifest.write_bytes(manifest_original)

        manifest = self.rows(self.manifest, delimiter="\t")
        manifest[6]["url"] = "https://fine.fss.or.kr/fine/main/unknown.do"
        self.write(self.manifest, manifest, delimiter="\t")
        problems = rc.check(self.root)
        self.assertIn(
            f"{rc.SUPERVISORY_REQUESTS}:8: unexpected supervisory request "
            "('GET', 'https://fine.fss.or.kr/fine/main/unknown.do', '')",
            problems,
        )
        self.assertIn(expected_missing, problems)

    def test_seed_and_artifact_purposes_are_not_dangling_entity_references(self):
        self.assertTrue(any(not r["listed_in"] and r["entity_evidence"] == "seed"
                            for r in self.rows("cooperatives_and_others.csv")))
        rows = self.rows("access_log.csv")
        redirect = next(r for r in rows if r["result"] == "307")
        for purpose in ("source:artifact.html", "probe:artifact.html", "meta:artifact.json",
                        "discover:artifact.jsp", "wikipedia_search (tertiary source attempt)"):
            redirect["purpose"] = purpose
            self.write("access_log.csv", rows)
            self.assertEqual(rc.check(self.root), [])

    def test_empty_untrimmed_and_duplicate_ids_fail_in_each_namespace(self):
        for name, field in (("insurers.csv", "insurer_id"), ("sources.csv", "source_id")):
            rows = self.rows(name)
            original = rows[1][field]
            for bad in ("", " " + original, rows[0][field]):
                with self.subTest(name=name, bad=bad):
                    rows[1][field] = bad
                    self.write(name, rows)
                    self.assertFinding(field)
            rows[1][field] = original
            self.write(name, rows)

    def test_entity_ids_cannot_collide_across_tables(self):
        self.change("cooperatives_and_others.csv", "insurer_id", "coop-suhyup", insurer_id="life-hanwha")
        self.assertFinding("duplicate insurer_id: 'life-hanwha'")

    def test_scope_columns_are_required_in_both_denominator_inputs(self):
        for name in ("insurers.csv", "cooperatives_and_others.csv"):
            original = self.rows(name)
            for column in ("in_denominator", "scope_adr"):
                with self.subTest(name=name, column=column):
                    self.write(name, [{k: v for k, v in row.items() if k != column} for row in original])
                    self.assertFinding(f"{name}:1: missing required columns: {column}")
            self.write(name, original)

    def test_scope_values_must_follow_adr_0018(self):
        cases = (
            ("insurers.csv", "life-hanwha", "in_denominator", "false"),
            ("cooperatives_and_others.csv", "public-epost", "in_denominator", "false"),
            ("cooperatives_and_others.csv", "public-epost", "in_denominator", "True"),
            ("cooperatives_and_others.csv", "public-epost", "in_denominator", ""),
            ("cooperatives_and_others.csv", "coop-suhyup", "in_denominator", "true"),
            ("cooperatives_and_others.csv", "seed-coop-nh", "in_denominator", "true"),
            ("cooperatives_and_others.csv", "public-ksure", "in_denominator", "true"),
            ("cooperatives_and_others.csv", "public-epost", "scope_adr", ""),
            ("insurers.csv", "life-hanwha", "scope_adr", "ADR-0004"),
        )
        for name, entity, column, bad in cases:
            with self.subTest(entity=entity, column=column, value=bad):
                original = (self.reg / name).read_bytes()
                self.change(name, "insurer_id", entity, **{column: bad})
                self.assertFinding(f"{column}={bad!r} for {entity!r}")
                (self.reg / name).write_bytes(original)

    def test_epost_is_required_in_the_separate_institution_table(self):
        name = "cooperatives_and_others.csv"
        self.write(name, [row for row in self.rows(name) if row["insurer_id"] != "public-epost"])
        self.assertFinding(f"{name}:1: ADR-0018 requires 'public-epost'")

    def test_denominator_cli_selects_all_53_insurers_and_epost_and_rejects_drift(self):
        self.copy_scripts()
        command = [sys.executable, "-I", "tools/registry_check.py", "--denominator"]
        snapshot = self.snapshot()
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        insurers = [r["insurer_id"] for r in self.rows("insurers.csv")]
        self.assertEqual(len(insurers), 53)
        self.assertEqual(len(set(insurers)), 53)
        self.assertNotIn("public-epost", insurers)
        self.assertEqual(result.stdout.splitlines(), insurers + ["public-epost"])
        self.assertEqual(self.snapshot(), snapshot)

        self.change("cooperatives_and_others.csv", "insurer_id", "public-epost", in_denominator="false")
        snapshot = self.snapshot()
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("in_denominator='false' for 'public-epost'", result.stderr)
        self.assertEqual(self.snapshot(), snapshot)

    def test_denominator_cli_rejects_invalid_historical_evidence_without_emitting_ids(self):
        self.copy_scripts()
        original = self.rows(HISTORICAL_TABLE)
        for successor, expected in (
            ("missing-insurer", "invalid successor_insurer_id 'missing-insurer'"),
            ("dart-592232da", "circular successor_insurer_id chain: hist-nonlife-mg -> dart-592232da -> hist-nonlife-mg"),
        ):
            with self.subTest(successor=successor):
                self.write(HISTORICAL_TABLE, original)
                self.change(HISTORICAL_TABLE, "insurer_id", "hist-nonlife-mg", successor_insurer_id=successor)
                snapshot = self.snapshot()
                result = subprocess.run([sys.executable, "-I", "tools/registry_check.py", "--denominator"],
                                        cwd=self.root, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(expected, result.stderr)
                self.assertEqual(self.snapshot(), snapshot)

    def test_in_scope_institution_cannot_become_a_seed_without_listed_in(self):
        self.copy_scripts()
        command = [sys.executable, "-I", "tools/registry_check.py", "--denominator"]
        cases = (
            ("cooperatives_and_others.csv", "public-epost", ":15:",
             dict(listed_in="", entity_evidence="seed")),
            ("insurers.csv", "life-hanwha", ":2:",
             dict(listed_in="", entity_evidence="seed")),
            ("cooperatives_and_others.csv", "public-epost", ":15:",
             dict(listed_in="", entity_evidence="seed", in_denominator="false")),
        )
        for name, entity, line, changes in cases:
            with self.subTest(name=name, entity=entity, changes=changes):
                original = (self.reg / name).read_bytes()
                self.change(name, "insurer_id", entity, **changes)
                before = self.snapshot()
                result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(f"{name}{line} entity_evidence='seed' cannot be in the denominator for {entity!r}",
                              result.stderr)
                if changes.get("in_denominator") == "false":
                    self.assertIn(f"in_denominator='false' for {entity!r}", result.stderr)
                self.assertEqual(self.snapshot(), before)
                (self.reg / name).write_bytes(original)

    def test_entity_evidence_must_match_distinct_list_source_organizations(self):
        cases = (
            ("cooperatives_and_others.csv", "seed-coop-nh", dict(listed_in="kidi_sitelink"),
             "cooperatives_and_others.csv:17: listed_in must be empty for seed 'seed-coop-nh'"),
            ("cooperatives_and_others.csv", "coop-suhyup", dict(entity_evidence="seed"),
             "cooperatives_and_others.csv:2: listed_in must be empty for seed 'coop-suhyup'"),
            ("cooperatives_and_others.csv", "public-epost", dict(listed_in="homepage_life-aia"),
             "cooperatives_and_others.csv:15: listed_in references non-list source_id 'homepage_life-aia'"),
            ("cooperatives_and_others.csv", "public-epost", dict(listed_in="klia_home"),
             "cooperatives_and_others.csv:15: listed_in references non-list source_id 'klia_home'"),
            ("cooperatives_and_others.csv", "public-epost", dict(listed_in="fss_outage_fine"),
             "cooperatives_and_others.csv:15: listed_in references non-list source_id 'fss_outage_fine'"),
            ("cooperatives_and_others.csv", "public-epost", dict(listed_in="klia_member_history"),
             "cooperatives_and_others.csv:15: listed_in references non-list source_id 'klia_member_history'"),
            ("cooperatives_and_others.csv", "public-epost", dict(listed_in="kidi_sitelink;kidi_sitelink"),
             "cooperatives_and_others.csv:15: duplicate source_id 'kidi_sitelink' in listed_in for 'public-epost'"),
            ("cooperatives_and_others.csv", "public-epost", dict(entity_evidence="two_or_more_sources"),
             "cooperatives_and_others.csv:15: entity_evidence='two_or_more_sources' disagrees with 1 distinct "
             "source organization(s) in listed_in for 'public-epost' (expected 'one_source')"),
            ("insurers.csv", "life-hanwha", dict(listed_in="klia_member;klia_pub_mngtdis"),
             "insurers.csv:2: entity_evidence='two_or_more_sources' disagrees with 1 distinct "
             "source organization(s) in listed_in for 'life-hanwha' (expected 'one_source')"),
            ("insurers.csv", "life-hanwha", dict(entity_evidence="one_source"),
             "insurers.csv:2: entity_evidence='one_source' disagrees with 3 distinct "
             "source organization(s) in listed_in for 'life-hanwha' (expected 'two_or_more_sources')"),
        )
        for name, entity, changes, expected in cases:
            with self.subTest(name=name, entity=entity, changes=changes):
                original = (self.reg / name).read_bytes()
                self.change(name, "insurer_id", entity, **changes)
                self.assertFinding(expected)
                (self.reg / name).write_bytes(original)

    def test_rephrasing_notes_cannot_turn_exploratory_or_supervisory_pages_into_list_sources(self):
        sources_original = (self.reg / "sources.csv").read_bytes()
        others_original = (self.reg / "cooperatives_and_others.csv").read_bytes()
        insurers_original = (self.reg / "insurers.csv").read_bytes()

        non_list_sources = (
            "klia_home", "klia_pub_home", "klia_member_history", "knia_home", "knia_kpub_main",
            "kidi_home", "dart_corp_form", "einsmarket_home",
            "fisis_20261110_life_list", "fine_20261110_life_domestic_p1",
        )
        for source_id in non_list_sources:
            with self.subTest(source_id=source_id):
                self.change("sources.csv", "source_id", source_id,
                            notes="[KLIA] 회원사 목록으로 문구 변경",
                            what_it_lists="생명보험협회 회원사 목록")
                self.change("cooperatives_and_others.csv", "insurer_id", "public-epost", listed_in=source_id)
                self.assertFinding(
                    f"cooperatives_and_others.csv:15: listed_in references non-list source_id {source_id!r} "
                    "for 'public-epost'"
                )
                (self.reg / "sources.csv").write_bytes(sources_original)
                (self.reg / "cooperatives_and_others.csv").write_bytes(others_original)

        # Rephrasing the organization tag in notes cannot split one organization into two.
        self.change("sources.csv", "source_id", "klia_member", notes="[OTHER] 재표기한 메모")
        self.change("insurers.csv", "insurer_id", "life-hanwha", listed_in="klia_member;klia_pub_mngtdis")
        self.assertFinding(
            "insurers.csv:2: entity_evidence='two_or_more_sources' disagrees with 1 distinct "
            "source organization(s) in listed_in for 'life-hanwha' (expected 'one_source')"
        )
        (self.reg / "sources.csv").write_bytes(sources_original)
        (self.reg / "insurers.csv").write_bytes(insurers_original)

        # Even an explicit list source must still have HTTP 200 status.
        self.change("sources.csv", "source_id", "kidi_sitelink", http_status="200_service_outage_notice")
        self.assertFinding(
            "cooperatives_and_others.csv:15: listed_in references non-list source_id 'kidi_sitelink' "
            "for 'public-epost'"
        )
        (self.reg / "sources.csv").write_bytes(sources_original)

    def test_legacy_status_column_and_values_fail_without_rewriting(self):
        name = "excluded_or_historical.csv"
        original = (self.reg / name).read_bytes()
        for field, value in (("status", "verified_2_sources"), ("entity_evidence", "verified_2_sources")):
            with self.subTest(field=field):
                rows = self.rows(name)
                for row in rows:
                    row[field] = row.pop("entity_evidence") if field == "status" else value
                self.write(name, rows)
                before = self.snapshot()
                self.assertFinding("deprecated field `status`" if field == "status" else "expected entity_evidence code")
                self.assertEqual(self.snapshot(), before)
                (self.reg / name).write_bytes(original)

    def test_log_classification_cannot_disagree_with_raw_result(self):
        self.change("access_log.csv", "purpose", "homepage:life-aia", host_access="tls_error")
        self.assertFinding("host_access='tls_error' disagrees with raw access evidence '200'")

    def test_reachable_disclosures_with_response_hashes_cannot_claim_archival(self):
        name = "insurers.csv"
        rows = self.rows(name)
        sources = {r["source_id"]: r for r in self.rows("sources.csv")}
        mislabelled = []
        for line, row in enumerate(rows, start=2):
            if row["disclosure_access"] != "reachable":
                continue
            insurer_id = row["insurer_id"]
            source = sources[f"disclosure_{insurer_id}"]
            self.assertEqual(source["http_status"], "200")
            self.assertRegex(source["sha256"], r"^[0-9a-f]{64}$")
            row.update(disclosure_status="archived", disclosure_gap_reason="")
            mislabelled.append((line, insurer_id))
        self.assertEqual(len(mislabelled), 8)
        self.write(name, rows)

        before = self.snapshot()
        self.assertEqual(rc.check(self.root), [
            f"data/registry/{name}:{line}: disclosure_status='archived' is unsupported "
            f"in the access registry for {insurer_id!r}"
            for line, insurer_id in mislabelled
        ])
        self.assertEqual(self.snapshot(), before)

    def test_disclosure_archive_check_is_independent_of_product_list_status(self):
        name = "cooperatives_and_others.csv"
        self.change(name, "insurer_id", "coop-suhyup", product_list_status="archived")
        self.assertEqual(rc.check(self.root), [])
        self.change(name, "insurer_id", "coop-suhyup", disclosure_status="archived")
        self.assertFinding("disclosure_status='archived' is unsupported in the access registry for 'coop-suhyup'")

    def test_unknown_raw_evidence_fails_cleanly(self):
        self.change("access_log.csv", "purpose", "homepage:life-aia", result="mystery")
        self.assertFinding("unmapped raw access evidence 'mystery'")

    def test_home_and_disclosure_summaries_use_final_observation_even_if_rows_are_reordered(self):
        attempts = self.rows("access_log.csv")
        self.write("access_log.csv", list(reversed(attempts)))
        self.assertEqual(rc.check(self.root), [])
        for key, changes, expected in (
            ("nonlife-hyundai", dict(home_access="js_shell", home_access_detail="200_js_shell"), "home_access"),
            ("life-aia", dict(disclosure_access="tls_error", disclosure_access_detail="tls_handshake_fail"),
             "disclosure_access"),
        ):
            with self.subTest(key=key):
                self.change("insurers.csv", "insurer_id", key, **changes)
                self.assertFinding(f"{expected}={changes[expected]!r} disagrees with latest access_log")

    def test_raw_detail_cannot_contradict_final_state(self):
        self.change("insurers.csv", "insurer_id", "nonlife-hyundai", home_access_detail="200_js_shell -> 200")
        self.assertFinding("home_access='tls_error' disagrees with raw access evidence")

    def test_entity_sources_must_trace_to_url_timestamp_result_and_purpose(self):
        name = "sources.csv"
        original = (self.reg / name).read_bytes()
        for column, bad in (("url", "https://example.invalid/"), ("retrieved_at", "2026-10-09T00:00:00Z"),
                            ("http_status", "403"), ("source_id", "disclosure_nonlife-mitsuisumitomo-kr-extra")):
            with self.subTest(column=column):
                self.change(name, "source_id", "homepage_nonlife-mitsuisumitomo-kr", **{column: bad})
                self.assertFinding("no matching access_log observation")
                (self.reg / name).write_bytes(original)

    def test_supervisory_coverage_rejects_missing_row_or_one_sided_match(self):
        snapshot = self.rows(rc.CROSSCHECK)
        for insurer in ("life-hanwha", "nonlife-mybrown"):
            with self.subTest(insurer=insurer):
                self.write(rc.CROSSCHECK, [r for r in snapshot if r["registry_id"] != insurer])
                self.assertFinding(f"no supervisory cross-check for {insurer!r}")
        for column, ref in (("fisis_id", "fisis_source_id"), ("fine_id", "fine_source_ids")):
            with self.subTest(column=column):
                self.write(rc.CROSSCHECK, snapshot)
                self.change(rc.CROSSCHECK, "registry_id", "life-hanwha", **{column: "", ref: ""})
                self.assertFinding("insurer 'life-hanwha' requires both FISIS and Fine IDs")

    def test_active_insurer_requires_fisis_reference_from_its_crosscheck(self):
        for source in ("", "fisis_20261110_life_list", "fss_outage_fisis",
                       "fine_20261110_nonlife_domestic_p1"):
            with self.subTest(source=source):
                refs = ";".join(filter(None, ("knia_partner01", source)))
                self.change(rc.INSURERS, "insurer_id", "nonlife-mybrown", listed_in=refs)
                self.assertFinding("listed_in requires supervisory list 'fisis_20261110_nonlife_list'")
                if source:
                    self.assertFinding(f"listed_in source {source!r} is not a supported institution list")

    def test_active_insurer_rejects_stale_grade_after_regulator_confirmation(self):
        self.change(rc.INSURERS, "insurer_id", "nonlife-mybrown", entity_evidence="one_source")
        self.assertFinding("entity_evidence='one_source', expected 'two_or_more_sources'")

    def test_dart_and_fisis_belong_to_one_publisher(self):
        self.change(rc.INSURERS, "insurer_id", "life-hanwha",
                    listed_in="dart_ind_6511;dart_ind_651_p1;fisis_20261110_life_list")
        self.assertFinding("entity_evidence='two_or_more_sources', expected 'one_source'")

    def test_supervisory_rows_reject_broken_registry_joins_and_ids(self):
        snapshot = self.rows(rc.CROSSCHECK)
        cases = (
            (dict(registry_id="no-such-insurer"), "invalid registry reference"),
            (dict(registry_name="다른 기관"), "invalid registry reference"),
            (dict(registry_id="life-kyobo", registry_name="교보생명보험"), "duplicate registry_id"),
            (dict(comparison="excluded"), "invalid comparison"),
            (dict(category="unknown"), "unknown supervisory category"),
            (dict(fisis_id="0010619"), "duplicate fisis_id"),
            (dict(fine_id=" 18942"), "invalid or duplicate fine_id"),
        )
        for changes, expected in cases:
            with self.subTest(changes=changes):
                self.write(rc.CROSSCHECK, snapshot)
                self.change(rc.CROSSCHECK, "registry_id", "life-hanwha", **changes)
                self.assertFinding(expected)

    def test_supervisory_row_requires_the_right_lists_and_all_fine_pages(self):
        snapshot = self.rows(rc.CROSSCHECK)
        cases = (
            ("life-hanwha", "fisis_source_id", ""),
            ("life-hanwha", "fisis_source_id", "fisis_20261110_nonlife_list"),
            ("life-hanwha", "fine_source_ids", "fine_20261110_life_domestic_p1"),
            ("life-hanwha", "fine_source_ids", "fine_20261110_life_foreign_p1"),
            ("dart-df7015d9", "fisis_source_id", "fisis_20261110_nonlife_list"),
        )
        for insurer, column, value in cases:
            with self.subTest(insurer=insurer, column=column, value=value):
                self.write(rc.CROSSCHECK, snapshot)
                self.change(rc.CROSSCHECK, "registry_id", insurer, **{column: value})
                self.assertFinding(f"{column} disagrees with")

    def test_supervisory_provenance_requires_successful_sources_and_matching_requests(self):
        source_id = "fisis_20261110_life_list"
        sources = self.rows("sources.csv")
        requests = self.rows("access_log.csv")
        self.write("sources.csv", [r for r in sources if r["source_id"] != source_id])
        self.assertFinding(f"missing supervisory list source {source_id!r}")
        for column, value in (("url", "https://dart.fss.or.kr/"), ("sha256", "bad"),
                              ("http_status", "200_service_outage_notice"),
                              ("retrieved_at", "2026-10-09T04:23:09Z")):
            with self.subTest(source_column=column):
                self.write("sources.csv", sources)
                self.change("sources.csv", "source_id", source_id, **{column: value})
                self.assertFinding(f"invalid supervisory list source {source_id!r}")
        self.write("sources.csv", sources)
        for column, value in (("detail", "POST partDiv=I&baseMonth=202606"), ("http_code", "503"),
                              ("curl_exit", "56"), ("final_url", "https://fisis.fss.or.kr/"),
                              ("attempted_at", "2026-11-10T11:09:16Z"), ("result", "200_service_outage_notice")):
            with self.subTest(request_column=column):
                self.write("access_log.csv", requests)
                self.change("access_log.csv", "purpose", f"source:{source_id}.json", **{column: value})
                self.assertFinding(f"no matching successful access_log observation for {source_id!r}")

    def test_missing_files_columns_and_malformed_csv_fail_with_locations(self):
        name = "sources.csv"
        path = self.reg / name
        original = path.read_bytes()
        for contents, expected in (
            (None, "cannot read CSV"), (b"", "missing or duplicate CSV header"),
            (b"source_id,source_id\n", "missing or duplicate CSV header"),
            (b"source_id\n", "missing required columns"),
            (b"source_id,url,retrieved_at,http_status,sha256\n", "missing required columns: notes"),
            (b"source_id,url,retrieved_at,http_status,sha256,notes\na,b\n", ":2: expected 6 cells, got 2"),
            (b"source_id,url,retrieved_at,http_status,sha256,notes\na,b,c,d,e,f,g\n", ":2: expected 6 cells, got 7"),
            (b'source_id,url,retrieved_at,http_status,sha256,notes\na,"unterminated\n', "invalid CSV"),
        ):
            with self.subTest(contents=contents):
                if contents is None:
                    path.unlink()
                else:
                    path.write_bytes(contents)
                self.assertFinding(expected)
                path.write_bytes(original)

    def test_multiline_cells_keep_physical_line_diagnostics(self):
        rows = self.rows("insurers.csv")
        rows[0]["notes"] += "\nextra evidence"
        rows[1]["listed_in"] = "absent_source"
        self.write("insurers.csv", rows)
        self.assertFinding("insurers.csv:4: listed_in references unknown source_id")

    def test_declared_ci_command_passes_and_rejects_original_findings_read_only(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        match = re.search(r"^      - name: Registry CSV references and access evidence\n"
                          r"        run: (.+)$", workflow, re.MULTILINE)
        self.assertIsNotNone(match)
        command = match[1]
        self.assertEqual(command, "python3 -I tools/registry_check.py")
        self.assertLess(match.start(), workflow.index("python3 -m pip install"))
        self.assertLess(match.start(), workflow.index("run: cargo build"))
        self.copy_scripts()
        baseline = self.snapshot()
        aia_row = next(row for row in baseline["insurers.csv"].splitlines() if row.startswith(b"life-aia,"))
        mg_row = next(row for row in baseline[HISTORICAL_TABLE].splitlines()
                      if row.startswith(b"hist-nonlife-mg,"))
        hanwha_row = baseline["insurers.csv"].splitlines()[1]
        epost_row = next(row for row in baseline["cooperatives_and_others.csv"].splitlines()
                         if row.startswith(b"public-epost,"))
        aia_disclosure_access = next(row for row in baseline["access_log.csv"].splitlines()
                                     if b",disclosure:life-aia," in row)
        fisis_home_access = next(row for row in baseline["access_log.csv"].splitlines()
                                 if b",probe:fisis_home.html," in row)
        mybrown_row = next(row for row in baseline["insurers.csv"].splitlines()
                           if row.startswith(b"nonlife-mybrown,"))
        cases = (
            (None, None, None, "registry check passed"),
            ("insurers.csv", aia_row, aia_row.replace(b",unqueried,", b",archived,", 1),
             "disclosure_status='archived' is unsupported in the access registry for 'life-aia'"),
            ("access_log.csv", b"homepage:public-epost,", b"homepage:other-epost,",
             "purpose references unknown insurer_id 'other-epost'"),
            ("access_log.csv", b"homepage:nonlife-mitsuisumitomo-kr,", b"homepage:nonlife-mitsuisumitomo,",
             "purpose references unknown insurer_id 'nonlife-mitsuisumitomo'"),
            ("sources.csv", b"homepage_nonlife-mitsuisumitomo-kr,", b"homepage_nonlife-mitsuisumitomo,",
             "source_id references unknown insurer_id 'nonlife-mitsuisumitomo'"),
            ("access_log.csv", b"source:klia_home.html,200,0,200,,,reachable", b"source:klia_home.html,200,0,200,,,reachable,",
             "expected 10 cells, got 11"),
            ("sources.csv", b"\nklia_pub_mngtdis,", b"\nklia_member,", "duplicate source_id"),
            ("insurers.csv", aia_row + b"\r\n", b"", "expected 53 data rows, got 52"),
            ("insurers.csv", hanwha_row, hanwha_row.replace(b"klia_member;", b"absent_source;", 1),
             "listed_in references unknown source_id 'absent_source'"),
            ("insurers.csv", aia_row, aia_row.replace(b",unqueried,", b",invented_code,", 1),
             "expected acquisition_status code"),
            ("sources.csv", b"2026-10-09T04:21:35Z,dc950", b"2026-10-09T04:21:36Z,dc950",
             "no matching response SHA-256"),
            ("access_log.csv", aia_disclosure_access,
             aia_disclosure_access.replace(
                 b",https://www.aia.co.kr/ko/disclosure/our-products/disclosing-process.html,",
                 b",https://www.aia.co.kr/ko/disclosure/our-products.html,", 1),
             "source_id 'disclosure_life-aia' expects final_url"),
            ("access_log.csv", fisis_home_access,
             fisis_home_access.replace(b",probe:fisis_home.html,", b",meta:fsv302_getPartDiv.json,", 1),
             f"access_log.csv:100: supervisory request {rc.SUPERVISORY_REQUESTS}:2 expects purpose "
             "'probe:fisis_home.html', got 'meta:fsv302_getPartDiv.json'"),
            ("cooperatives_and_others.csv", epost_row,
             epost_row.replace(b",kidi_sitelink,", b",,", 1).replace(b",one_source,", b",seed,", 1),
             "entity_evidence='seed' cannot be in the denominator for 'public-epost'"),
            ("excluded_or_historical.csv", b"entity_evidence,", b"status,", "deprecated field `status`"),
            ("excluded_or_historical.csv", b",historical_product_scope,", b",unknown_scope,",
             "missing required columns: historical_product_scope"),
            ("excluded_or_historical.csv", mg_row, mg_row.replace(b",nonlife-yebyeol,", b",dart-592232da,", 1),
             "circular successor_insurer_id chain: hist-nonlife-mg -> dart-592232da -> hist-nonlife-mg"),
            ("cooperatives_and_others.csv", b",in_denominator,scope_adr\r\n", b",scope_adr\r\n",
             "missing required columns: in_denominator"),
            (rc.CROSSCHECK, b",life-hanwha,", b",unmatched-hanwha,",
             "no supervisory cross-check for 'life-hanwha'"),
            ("insurers.csv", mybrown_row, mybrown_row.replace(b";fisis_20261110_nonlife_list", b""),
             "listed_in requires supervisory list 'fisis_20261110_nonlife_list' for 'nonlife-mybrown'"),
            ("insurers.csv", mybrown_row, mybrown_row.replace(b",two_or_more_sources,", b",one_source,"),
             "entity_evidence='one_source', expected 'two_or_more_sources' for 'nonlife-mybrown'"),
        )
        for name, old, new, expected in cases:
            with self.subTest(name=name, expected=expected):
                for filename, contents in baseline.items():
                    (self.reg / filename).write_bytes(contents)
                if name:
                    self.assertEqual(baseline[name].count(old), 1)
                    (self.reg / name).write_bytes(baseline[name].replace(old, new))
                before = self.snapshot()
                result = subprocess.run(["bash", "-e", "-c", command], cwd=self.root,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, int(name is not None), result.stdout + result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertIn(expected, result.stdout)
                self.assertEqual(self.snapshot(), before)

        # Rephrasing an exploratory source's note still fails under the real CI command.
        for filename, contents in baseline.items():
            (self.reg / filename).write_bytes(contents)
        self.change("sources.csv", "source_id", "klia_home", notes="[KLIA] 회원사 링크 탐색용")
        self.change("cooperatives_and_others.csv", "insurer_id", "public-epost", listed_in="klia_home")
        before = self.snapshot()
        result = subprocess.run(["bash", "-e", "-c", command], cwd=self.root,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("cooperatives_and_others.csv:15: listed_in references non-list source_id 'klia_home'",
                      result.stdout)
        self.assertEqual(self.snapshot(), before)

        # Count-preserving duplicate supervisory replacement fails under the real CI command.
        for filename, contents in baseline.items():
            (self.reg / filename).write_bytes(contents)
        manifest_original = self.manifest.read_bytes()
        manifest = self.rows(self.manifest, delimiter="\t")
        manifest[6] = dict(manifest[0], seq=manifest[6]["seq"],
                           started_at=manifest[6]["started_at"],
                           finished_at=manifest[6]["finished_at"])
        self.write(self.manifest, manifest, delimiter="\t")
        attempts = self.rows("access_log.csv")
        fisis_attempt = next(r for r in attempts if r["purpose"] == "probe:fisis_home.html")
        fine_index = next(i for i, r in enumerate(attempts) if r["purpose"] == "probe:fine_home.html")
        attempts[fine_index] = dict(fisis_attempt, attempted_at=attempts[fine_index]["attempted_at"])
        self.write("access_log.csv", attempts)
        before = self.snapshot()
        manifest_before = self.manifest.read_bytes()
        result = subprocess.run(["bash", "-e", "-c", command], cwd=self.root,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn(f"{rc.SUPERVISORY_REQUESTS}:8: duplicate supervisory request", result.stdout)
        self.assertIn("missing expected supervisory request 'probe:fine_home.html'", result.stdout)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.manifest.read_bytes(), manifest_before)
        self.manifest.write_bytes(manifest_original)


class CrossReferences(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.reg = Path(tmp.name)
        self.write("insurers.csv", [dict(insurer_id="nonlife-mitsuisumitomo-kr", listed_in="association;regulator")])
        self.write("cooperatives_and_others.csv", [dict(insurer_id="public-epost", listed_in="association"),
                                                  dict(insurer_id="seed-other", listed_in="")])
        self.write("excluded_or_historical.csv", [dict(insurer_id="hist-old", listed_in="regulator")])
        sources = [dict(source_id=s) for s in ("association", "regulator")]
        purposes = [dict(purpose="source:original_scratch_file.html"),
                    dict(purpose="wikipedia_search (tertiary source attempt)")]
        for entity in ("nonlife-mitsuisumitomo-kr", "public-epost", "hist-old"):
            for kind in rc.PREFIXES:
                sources.append(dict(source_id=f"{kind}_{entity}"))
                purposes.append(dict(purpose=f"{kind}:{entity}"))
        self.write("sources.csv", sources)
        self.write("access_log.csv", purposes)

    def write(self, name, rows, fields=None):
        with (self.reg / name).open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields or list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    def change(self, name, old, new):
        path = self.reg / name
        path.write_bytes(path.read_bytes().replace(old.encode(), new.encode()))

    def test_valid_references_include_all_entity_tables_kinds_and_seed(self):
        before = {p.name: p.read_bytes() for p in self.reg.iterdir()}
        self.assertEqual(rc.check_references(self.reg), [])
        self.assertEqual({p.name: p.read_bytes() for p in self.reg.iterdir()}, before)

    def test_audit_id_mismatches_report_file_line_and_reference(self):
        self.change("sources.csv", "homepage_nonlife-mitsuisumitomo-kr", "homepage_nonlife-mitsuisumitomo")
        self.change("access_log.csv", "homepage:nonlife-mitsuisumitomo-kr", "homepage:nonlife-mitsuisumitomo")
        self.change("access_log.csv", "homepage:public-epost", "homepage:other-epost")
        problems = rc.check_references(self.reg)
        self.assertEqual(len(problems), 3)
        for message, location, bad in zip(problems, ("sources.csv:5:", "access_log.csv:5:", "access_log.csv:8:"),
                                          ("nonlife-mitsuisumitomo", "nonlife-mitsuisumitomo", "other-epost")):
            self.assertIn(location, message)
            self.assertIn(f"unknown insurer_id '{bad}'", message)

    def test_unknown_entity_in_every_structured_prefix_is_rejected(self):
        for name, field, separator in (("sources.csv", "source_id", "_"), ("access_log.csv", "purpose", ":")):
            for kind in rc.PREFIXES:
                with self.subTest(name=name, kind=kind):
                    self.write(name, [{field: kind + separator + "missing"}])
                    self.assertTrue(any(f"{name}:2:" in p and "unknown insurer_id 'missing'" in p
                                        for p in rc.check_references(self.reg)))

    def test_listed_in_is_checked_in_all_three_tables(self):
        for name in rc.ENTITY_TABLES:
            with self.subTest(name=name):
                self.change(name, "association", "unknown")
                self.change(name, "regulator", "unknown")
                self.assertTrue(any(p.startswith(f"{name}:2: listed_in references unknown source_id 'unknown'")
                                    for p in rc.check_references(self.reg)))

    def test_empty_or_whitespace_reference_components_are_rejected(self):
        for value in ("association;", ";association", "association;;regulator", " association"):
            with self.subTest(value=value):
                self.write("insurers.csv", [dict(insurer_id="nonlife-mitsuisumitomo-kr", listed_in=value)])
                self.assertTrue(any("listed_in references unknown source_id" in p for p in rc.check_references(self.reg)))
        for kind in rc.PREFIXES:
            for suffix in ("", " public-epost", "public-epost "):
                with self.subTest(kind=kind, suffix=suffix):
                    self.write("access_log.csv", [dict(purpose=kind + ":" + suffix)])
                    self.assertTrue(any("unknown insurer_id" in p for p in rc.check_references(self.reg)))

    def test_duplicate_entity_ids_within_and_across_tables_are_rejected(self):
        for name in ("insurers.csv", "cooperatives_and_others.csv"):
            with self.subTest(name=name):
                self.write(name, [dict(insurer_id="nonlife-mitsuisumitomo-kr", listed_in=""),
                                  dict(insurer_id="nonlife-mitsuisumitomo-kr", listed_in="")])
                self.assertTrue(any("duplicate insurer_id" in p and name in p for p in rc.check_references(self.reg)))

    def test_duplicate_source_ids_are_rejected(self):
        self.write("sources.csv", [dict(source_id="association"), dict(source_id="association")])
        self.assertIn("sources.csv:3: duplicate source_id: 'association' (first at sources.csv:2)", rc.check_references(self.reg))

    def test_empty_and_whitespace_ids_are_rejected(self):
        for name, field, extra in (("sources.csv", "source_id", {}),
                                   ("insurers.csv", "insurer_id", dict(listed_in=""))):
            for value in ("", " ", " public-epost", "public-epost "):
                with self.subTest(name=name, value=value):
                    self.write(name, [dict(extra, **{field: value})])
                    self.assertTrue(any(f"{field} must be non-empty" in p for p in rc.check_references(self.reg)))

    def test_missing_each_input_and_required_column_fails(self):
        for name, field in [(n, "listed_in") for n in rc.ENTITY_TABLES] + [("sources.csv", "source_id"),
                                                                       ("access_log.csv", "purpose")]:
            with self.subTest(name=name):
                path = self.reg / name
                before = path.read_bytes()
                path.unlink()
                self.assertTrue(any(f"{name}:1: cannot read CSV" in p for p in rc.check_references(self.reg)))
                self.write(name, [dict(unrelated="value")])
                self.assertTrue(any(name in p and "missing required columns" in p and field in p
                                    for p in rc.check_references(self.reg)))
                path.write_bytes(before)

    def test_malformed_csv_fails_with_location(self):
        for content, expected in (("", "missing or duplicate CSV header (no fields)"),
                                  ("purpose,\n", "empty CSV column name"),
                                  ("purpose,  \n", "empty CSV column name"),
                                  ("purpose,purpose\n", "duplicate CSV column"),
                                  ("purpose\na,b\n", "expected 1 cells, got 2"),
                                  ('purpose\n"unterminated\n', "invalid CSV")):
            with self.subTest(content=content):
                (self.reg / "access_log.csv").write_text(content, encoding="utf-8")
                self.assertTrue(any(p.startswith("access_log.csv:") and expected in p for p in rc.check_references(self.reg)))
        (self.reg / "access_log.csv").write_bytes(b"purpose\n\xff\n")
        self.assertIn("access_log.csv:1: cannot read CSV (UnicodeDecodeError)", rc.check_references(self.reg))

    def test_physical_line_number_accounts_for_quoted_newline(self):
        self.write("access_log.csv", [dict(purpose="historical\nprobe"), dict(purpose="homepage:missing")])
        self.assertTrue(any(p.startswith("access_log.csv:4:") for p in rc.check_references(self.reg)))

    def test_header_only_access_log_is_valid(self):
        self.write("access_log.csv", [], ["purpose"])
        self.assertEqual(rc.check_references(self.reg), [])

    def test_standalone_mode_cannot_emit_snapshot_outputs(self):
        for option in ("--denominator", "--access-digests"):
            with self.subTest(option=option):
                command = [sys.executable, "-I", str(ROOT / "tools/registry_check.py"),
                           "--registry-dir", str(self.reg), option]
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("not allowed with argument", result.stderr)

    def test_cli_success_failure_and_read_only_operation(self):
        command = [sys.executable, "-I", str(ROOT / "tools/registry_check.py"), "--registry-dir", str(self.reg)]
        good = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(good.returncode, 0, good.stderr + good.stdout)
        self.assertIn("registry cross-references ok", good.stdout)
        self.change("access_log.csv", "homepage:public-epost", "homepage:other-epost")
        before = {p.name: p.read_bytes() for p in self.reg.iterdir()}
        bad = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1, bad.stderr + bad.stdout)
        self.assertIn("unknown insurer_id 'other-epost'", bad.stdout)
        self.assertNotIn("Traceback", bad.stderr)
        self.assertEqual({p.name: p.read_bytes() for p in self.reg.iterdir()}, before)


class LiveRegistry(unittest.TestCase):
    def test_repository_cross_references(self):
        self.assertEqual(rc.check(), [])
        self.assertEqual(rc.check_references(REG), [])

    def test_ci_runs_cross_reference_checker(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn("        run: python3 -I tools/registry_check.py\n", workflow)


if __name__ == "__main__":
    unittest.main()
