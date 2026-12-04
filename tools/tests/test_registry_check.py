"""Registry integrity: live snapshot, disposable regressions and the real CI command."""
import csv
import hashlib
import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from html import escape
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import registry_check as rc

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

    def rows(self, name):
        with (self.reg / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def write(self, name, rows):
        with (self.reg / name).open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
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
        scripts.mkdir()
        for name in ("registry_check.py", "registry_normalize.py", "registry_map.py",
                     "source_metadata.py", "vocab_check.py"):
            shutil.copy2(ROOT / "tools" / name, scripts / name)
        shutil.copytree(ROOT / "tools/crawler", scripts / "crawler",
                        ignore=shutil.ignore_patterns("__pycache__"))

    def synthetic_originals_directory(self):
        originals = self.root / "originals"
        originals.mkdir()
        return originals

    def run_synthetic_cli(self, *args):
        # Synthetic bytes exercise the CLI and parser under fixture-specific hashes.
        # The real CI command also checks those hashes against immutable history.
        stdout, stderr = io.StringIO(), io.StringIO()
        with (patch.object(rc.rm, "verify_history"), patch.object(rc, "ROOT", self.root),
              patch.object(sys, "argv", ["registry_check.py", *map(str, args)]),
              redirect_stdout(stdout), redirect_stderr(stderr)):
            status = rc.main()
        return status, stdout.getvalue(), stderr.getvalue()

    def copy_recovered_bodies(self, originals):
        # Keep the verified survey claims intact when substituting missing bodies.
        digests = set()
        for body in (self.reg / rc.rm.ORIGINALS).iterdir():
            if body.name != ".gitattributes":
                shutil.copy2(body, originals)
                digests.add(body.name)
        return digests

    def test_repository_passes_without_writing_and_historical_rows_stay_excluded(self):
        before = self.snapshot()
        self.assertEqual(rc.check(self.root), [])
        self.assertEqual(self.snapshot(), before)
        excluded = self.rows("excluded_or_historical.csv")
        self.assertNotIn("status", excluded[0])
        self.assertNotIn("product_list_status", excluded[0])
        self.assertEqual(Counter(r["entity_evidence"] for r in excluded),
                         Counter(two_or_more_sources=2, one_source=47))
        self.assertTrue(all(r["in_current_assoc_list"] == "false" for r in excluded))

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

    def test_seed_and_artifact_purposes_are_not_dangling_entity_references(self):
        self.assertTrue(any(not r["listed_in"] and r["entity_evidence"] == "seed"
                            for r in self.rows("cooperatives_and_others.csv")))
        for purpose in ("source:artifact.html", "probe:artifact.html", "meta:artifact.json",
                        "discover:artifact.jsp", "wikipedia_search (tertiary source attempt)"):
            original = (self.reg / "access_log.csv").read_bytes()
            self.change("access_log.csv", "purpose", "source:probe_www.kdic.or.kr.html", purpose=purpose)
            self.assertEqual(rc.check(self.root), [])
            (self.reg / "access_log.csv").write_bytes(original)

    def test_counts_reject_deleted_rows_even_when_they_are_unreferenced(self):
        cases = (
            ("insurers.csv", 53), ("cooperatives_and_others.csv", 16),
            ("excluded_or_historical.csv", 49), ("sources.csv", 75),
            ("access_log.csv", 112), (rc.CROSSCHECK, 57), (rc.rm.SURVEY, 66),
        )
        for name, count in cases:
            with self.subTest(table=name):
                rows = self.rows(name)
                for mutated in (rows[:-1], [*rows, rows[-1]]):
                    self.write(name, mutated)
                    self.assertFinding(f"{name}:1: expected {count} data rows, found {len(mutated)}")
                self.write(name, rows)

    def test_https_is_required_for_requests_sources_and_in_scope_homepages(self):
        cases = (
            ("sources.csv", "source_id", "klia_member", "url"),
            ("access_log.csv", "purpose", "homepage:public-epost", "url"),
            ("access_log.csv", "purpose", "homepage:public-epost", "final_url"),
            ("insurers.csv", "insurer_id", "life-aia", "disclosure_url"),
            ("cooperatives_and_others.csv", "insurer_id", "public-epost", "home_url"),
            (rc.rm.RECOVERED, "source_id", "klia_home", "recovery_url"),
        )
        for name, key, value, column in cases:
            with self.subTest(table=name, column=column):
                original = (self.reg / name).read_bytes()
                for url in ("http://example.org/", "file:///data/example", "https:///missing",
                            "https://example.org:abc", "https://example.org/ with space",
                            "https://user@example.org", " https://example.org",
                            "https://%zz/", "https://example.org/path%2",
                            "https://example.org/?param=%GG", "https://[::1]suffix/",
                            "https://example..org/", "https://example.org:/"):
                    with self.subTest(url=url):
                        self.change(name, key, value, **{column: url})
                        self.assertFinding(f"{column} must be a valid HTTPS URL without credentials")
                (self.reg / name).write_bytes(original)

        # The survey preserved 17 HTTP homepage hints for unqueried excluded rows.
        for name in (rc.OTHER_INSTITUTIONS, "excluded_or_historical.csv"):
            with self.subTest(table=name):
                original = (self.reg / name).read_bytes()
                hint = next(row for row in self.rows(name) if row["home_url"].startswith("http://"))
                self.change(name, "insurer_id", hint["insurer_id"], home_url="ftp://example.org")
                self.assertFinding("home_url must be a valid HTTPS URL without credentials")
                (self.reg / name).write_bytes(original)
        self.assertEqual(rc.check(self.root), [])

    def test_listed_in_tokens_reject_duplicates_empty_values_and_nonlist_sources(self):
        name = rc.OTHER_INSTITUTIONS
        for value, message in (
            ("kidi_sitelink;kidi_sitelink", "duplicate listed_in token 'kidi_sitelink'"),
            ("kidi_sitelink;", "listed_in references unknown source_id ''"),
            ("kidi_sitelink; kidi_sitelink", "listed_in references unknown source_id ' kidi_sitelink'"),
            ("kidi_home", "listed_in disagrees with the recorded source mapping"),
            ("", "listed_in disagrees with the recorded source mapping"),
        ):
            with self.subTest(listed_in=value):
                self.change(name, "insurer_id", "public-epost", listed_in=value)
                self.assertFinding(message)

    def test_survey_manifest_detects_broken_source_and_institution_joins(self):
        name = rc.rm.SURVEY
        snapshot = self.snapshot()
        for key, changes, message in (
            ("klia_member", {"source_id": "unknown"}, "unknown 2026-10-09 source_id"),
            ("klia_pub_mngtdis", {"source_id": "klia_member"}, "duplicate source_id: 'klia_member'"),
            ("klia_member", {"sha256": "0" * 64}, "SHA-256 disagrees with sources.csv"),
            ("klia_member", {"access_purpose": "source:klia_home.html"}, "no matching access_log observation"),
            ("klia_member", {"institution_ids": "absent"}, "unknown mapped insurer_id 'absent'"),
            ("kidi_sitelink", {"institution_ids": "public-epost;public-epost"},
             "duplicate mapped insurer_id 'public-epost'"),
            ("klia_home", {"institution_ids": "public-epost"}, "'klia_home' is not an institution list"),
        ):
            with self.subTest(source=key, changes=changes):
                (self.reg / name).write_bytes(snapshot[name])
                self.change(name, "source_id", key, **changes)
                self.assertFinding(message)
        (self.reg / name).write_bytes(snapshot[name])
        self.change("sources.csv", "source_id", "klia_member", sha256="bad")
        self.assertFinding("sha256 must be 64 lowercase hex characters")
        self.write(name, [row for row in self.rows(name) if row["source_id"] != "klia_member"])
        self.assertFinding("missing survey source 'klia_member'")

    def test_non_seed_requires_listing_even_when_survey_and_registry_agree(self):
        for name, key in ((rc.OTHER_INSTITUTIONS, "public-epost"),
                          ("excluded_or_historical.csv", "kidi-public-08b753")):
            with self.subTest(insurer_id=key):
                survey = self.rows(rc.rm.SURVEY)
                kidi = next(row for row in survey if row["source_id"] == "kidi_sitelink")
                ids = kidi["institution_ids"].split(";")
                ids.remove(key)
                self.change(rc.rm.SURVEY, "source_id", "kidi_sitelink", institution_ids=";".join(ids))
                self.change(name, "insurer_id", key, listed_in="")
                self.assertFinding(f"listed_in requires a listing source for {key!r}")

        self.change(rc.OTHER_INSTITUTIONS, "insurer_id", "public-epost", entity_evidence="seed")
        self.assertFinding("listed_in requires a listing source for 'public-epost'")

    def test_evidence_counts_publishers_in_all_tables(self):
        self.change(rc.OTHER_INSTITUTIONS, "insurer_id", "public-epost",
                    entity_evidence="two_or_more_sources")
        self.assertFinding("entity_evidence='two_or_more_sources', expected 'one_source' for 'public-epost'")
        self.change("excluded_or_historical.csv", "insurer_id", "hist-nonlife-mg",
                    entity_evidence="one_source")
        self.assertFinding("entity_evidence='one_source', expected 'two_or_more_sources' for 'hist-nonlife-mg'")

    def test_mapping_cli_replays_all_entities_from_survey_and_current_supervisory_links(self):
        self.copy_scripts()
        cmd = [sys.executable, "-I", "tools/registry_check.py", "--mapping"]
        before = self.snapshot()
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        exported = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual(len(exported), 118)
        self.assertEqual(
            {row["insurer_id"]: set(row["listed_in"].split(";")) for row in exported},
            {row["insurer_id"]: set(row["listed_in"].split(";"))
             for name in rc.ENTITY_TABLES for row in self.rows(name)},
        )
        self.assertEqual(self.snapshot(), before)

        self.change("insurers.csv", "insurer_id", "life-hanwha",
                    listed_in="klia_member;fisis_20261110_life_list")
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("listed_in disagrees with the recorded source mapping for 'life-hanwha'", result.stderr)

    def test_verify_originals_cli_rejects_missing_and_altered_bytes(self):
        originals = self.synthetic_originals_directory()
        self.copy_scripts()
        cmd = [sys.executable, "-I", "tools/registry_check.py", "--verify-originals", str(originals)]
        before = self.snapshot()
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.count("missing original file for"), 66)
        self.assertEqual(self.snapshot(), before)

        # A disposable corpus keeps the production manifests and original byte claims intact.
        recovered = self.copy_recovered_bodies(originals)
        survey = self.rows(rc.rm.SURVEY)
        replacements = {}
        for row in survey:
            if row["sha256"] in recovered:
                continue
            body = f"synthetic test body for {row['sha256']}".encode()
            digest = hashlib.sha256(body).hexdigest()
            (originals / digest).write_bytes(body)
            replacements[row["source_id"]] = row["sha256"] = digest
        self.write(rc.rm.SURVEY, survey)
        sources = self.rows("sources.csv")
        for row in sources:
            row["sha256"] = replacements.get(row["source_id"], row["sha256"])
        self.write("sources.csv", sources)
        status, stdout, stderr = self.run_synthetic_cli("--verify-originals", originals)
        self.assertEqual(status, 0, stderr)
        self.assertIn("66 survey source bodies verified", stdout)

        outage_digest = next(row["sha256"] for row in survey if row["source_id"] == "fss_outage_www")
        (originals / outage_digest).write_bytes(b"altered")
        status, stdout, stderr = self.run_synthetic_cli("--verify-originals", originals)
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        for key in ("fss_outage_www", "fss_outage_fisis"):
            self.assertIn(f"SHA-256 mismatch for {key!r}", stderr)

    def test_mapping_from_originals_uses_visible_names_and_checks_for_missing_and_extra_links(self):
        originals = self.synthetic_originals_directory()
        recovered = self.copy_recovered_bodies(originals)
        entities = {row["insurer_id"]: row["name_ko"]
                    for name in rc.ENTITY_TABLES for row in self.rows(name)}
        labels = {
            ("klia_member", "life-kyobo-lifeplanet"): "교보라이프플래닛",
            ("kidi_sitelink", "life-im"): "DGB생명",
            ("kidi_sitelink", "life-nh"): "농협생명",
            ("kidi_sitelink", "life-shinhan"): "신한라이프",
            ("kidi_sitelink", "public-epost"): "우체국<span>보험</span> (주)",
            ("kidi_sitelink", "nonlife-mitsuisumitomo-kr"): "미쓰이스미토모해상화재보험(지)",
            ("knia_kpub_regular", "guarantee-sgi"): "서울보증",
            ("knia_partner01", "nonlife-mitsuisumitomo-kr"): "미쓰이스미토모",
            ("dart_ind_6511", "life-im"): "아이엠라이프생명보험",
        }
        listing_tags = {
            "klia_member": "h5", "klia_pub_mngtdis": "option", "knia_partner01": "strong",
            "knia_kpub_regular": "th", "kidi_sitelink": "p",
        }
        seed_label = entities["seed-coop-nh"]
        verified = {}
        survey = self.rows(rc.rm.SURVEY)
        for row in survey:
            source = row["source_id"]
            if row["sha256"] in recovered:
                continue
            ids = row["institution_ids"].split(";") if row["institution_ids"] else []
            tag = listing_tags.get(source, "td")
            attrs = {
                "kidi_sitelink": ' class="subline_txt subline"',
                "knia_partner01": ' class="company" class="legacy"',
            }.get(source, "")
            home = '<a href="https://example.org/">example.org</a>'
            text = []
            for key in ids:
                label = labels.get((source, key), escape(entities[key]))
                if source == "kidi_sitelink":
                    label += home if key == "nonlife-mitsuisumitomo-kr" else " | " + home
                text.append(f"<{tag}{attrs}>{label}</{tag}>")
            body = (f"<!-- <{tag}{attrs}>{seed_label}</{tag}> -->"
                    f"<nav><{tag}{attrs}>{seed_label}</{tag}></nav>"
                    f"<{tag}{attrs} hidden>{seed_label}</{tag}>"
                    f"<article>{''.join(text)}</article>").encode()
            digest = hashlib.sha256(body).hexdigest()
            (originals / digest).write_bytes(body)
            verified[source] = row["sha256"] = digest
        self.write(rc.rm.SURVEY, survey)
        sources = self.rows("sources.csv")
        for row in sources:
            row["sha256"] = verified.get(row["source_id"], row["sha256"])
        self.write("sources.csv", sources)

        before = self.snapshot()
        status, stdout, stderr = self.run_synthetic_cli("--mapping-from-originals", originals)
        self.assertEqual(status, 0, stderr)
        replay_status, replay_stdout, replay_stderr = self.run_synthetic_cli("--mapping")
        self.assertEqual(replay_status, 0, replay_stderr)
        self.assertEqual(stdout, replay_stdout)
        self.assertEqual(self.snapshot(), before)

        source = "kidi_sitelink"
        body = (originals / verified[source]).read_text(encoding="utf-8")
        # Valid hash records alone cannot make a removed listing reappear.
        body = body.replace("우체국<span>보험</span> (주)", seed_label).encode()
        digest = hashlib.sha256(body).hexdigest()
        (originals / digest).write_bytes(body)
        self.change(rc.rm.SURVEY, "source_id", source, sha256=digest)
        self.change("sources.csv", "source_id", source, sha256=digest)
        before = self.snapshot()
        status, stdout, stderr = self.run_synthetic_cli("--mapping-from-originals", originals)
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertIn("original HTML mapping disagrees for 'public-epost' "
                      "(missing listings: ['kidi_sitelink'], extra listings: [])", stderr)
        self.assertIn("original HTML mapping disagrees for 'seed-coop-nh' "
                      "(missing listings: [], extra listings: ['kidi_sitelink'])", stderr)
        self.assertEqual(self.snapshot(), before)

    def test_ci_rejects_rewriting_missing_kidi_source_hash_in_both_manifests(self):
        self.copy_scripts()
        for name in (rc.rm.SURVEY, "sources.csv"):
            self.change(name, "source_id", "kidi_sitelink", sha256="0" * 64)
        result = subprocess.run([sys.executable, "-I", "tools/registry_check.py"], cwd=self.root,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("source observations disagree with the historical survey baseline", result.stdout)

    def test_ci_rejects_rewriting_a_joined_historical_observation(self):
        url = "https://www.kidi.or.kr/user/nd15720.do"
        timestamp = "2026-10-09T04:24:58Z"
        self.change("sources.csv", "source_id", "kidi_sitelink", retrieved_at=timestamp)
        self.change("access_log.csv", "url", url, attempted_at=timestamp)
        self.assertFinding("source observations disagree with the historical survey baseline")

    def test_ci_rejects_removing_an_unrecovered_listing_link_from_both_tables(self):
        source, company = "kidi_sitelink", "life-hanwha"
        observation = next(row for row in self.rows(rc.rm.SURVEY) if row["source_id"] == source)
        entity = next(row for row in self.rows(rc.INSURERS) if row["insurer_id"] == company)
        ids = observation["institution_ids"].split(";")
        ids.remove(company)
        links = entity["listed_in"].split(";")
        links.remove(source)
        self.change(rc.rm.SURVEY, "source_id", source, institution_ids=";".join(ids))
        self.change(rc.INSURERS, "insurer_id", company, listed_in=";".join(links))
        self.assertFinding("institution links disagree with the historical survey baseline")

    def test_historical_baseline_ignores_record_and_institution_order(self):
        rows = self.rows(rc.rm.SURVEY)
        for row in rows:
            row["institution_ids"] = ";".join(reversed(row["institution_ids"].split(";")))
        self.write(rc.rm.SURVEY, list(reversed(rows)))
        self.write("sources.csv", list(reversed(self.rows("sources.csv"))))
        self.assertEqual(rc.check(self.root), [])

    def test_ci_verifies_recovered_bodies_against_the_survey(self):
        key = "klia_home"
        body = self.reg / rc.rm.ORIGINALS / rc.rm.RECOVERED_BASELINE[key]
        original = body.read_bytes()
        body.write_bytes(original + b"changed")
        self.assertFinding(f"SHA-256 mismatch for {key!r}")
        body.unlink()
        self.assertFinding(f"missing original file for {key!r}")
        body.write_bytes(original)
        self.assertEqual(rc.check(self.root), [])
        self.change(rc.rm.RECOVERED, "source_id", key, source_id="absent")
        self.assertFinding("unknown recovered survey source_id 'absent'")

    def test_ci_rejects_deleting_recovered_manifest_row_and_body_together(self):
        self.copy_scripts()
        key = "klia_home"
        self.write(rc.rm.RECOVERED, [row for row in self.rows(rc.rm.RECOVERED) if row["source_id"] != key])
        (self.reg / rc.rm.ORIGINALS / rc.rm.RECOVERED_BASELINE[key]).unlink()

        result = subprocess.run([sys.executable, "-I", "tools/registry_check.py"], cwd=self.root,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing required recovered survey source_id 'klia_home'", result.stdout)

    def test_ci_rejects_replacing_recovered_bytes_and_both_recorded_hashes(self):
        key = "klia_home"
        directory = self.reg / rc.rm.ORIGINALS
        (directory / rc.rm.RECOVERED_BASELINE[key]).unlink()
        body = b"different observation"
        digest = hashlib.sha256(body).hexdigest()
        (directory / digest).write_bytes(body)
        for name in (rc.rm.SURVEY, "sources.csv"):
            self.change(name, "source_id", key, sha256=digest)

        self.assertFinding("SHA-256 disagrees with recovered baseline for 'klia_home'")

    def test_ci_derives_links_from_the_recovered_dart_listings(self):
        source = "dart_ind_652"
        institution = "re-koreanre"
        observation = next(row for row in self.rows(rc.rm.SURVEY) if row["source_id"] == source)
        korean_re = next(row for row in self.rows(rc.INSURERS) if row["insurer_id"] == institution)

        ids = observation["institution_ids"].split(";")
        ids.remove(institution)
        self.change(rc.rm.SURVEY, "source_id", source, institution_ids=";".join(ids))
        links = korean_re["listed_in"].split(";")
        links.remove(source)
        self.change(rc.INSURERS, "insurer_id", institution, listed_in=";".join(links))

        self.assertFinding(f"original HTML mapping disagrees for {institution!r} "
                           f"(missing listings: [], extra listings: [{source!r}])")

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

    def test_scope_columns_are_required_in_institution_tables(self):
        for name in rc.ENTITY_TABLES:
            original = self.rows(name)
            for column in ("scope", "in_denominator", "scope_adr") if name in rc.SCOPE_TABLES else ("scope",):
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
            ("insurers.csv", "life-hanwha", "scope", "excluded"),
            ("cooperatives_and_others.csv", "public-epost", "scope", ""),
            ("cooperatives_and_others.csv", "coop-suhyup", "scope", "included"),
            ("excluded_or_historical.csv", "hist-nonlife-mg", "scope", "included"),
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
            (b"source_id,url,retrieved_at,http_status,sha256\na,b\n", ":2: expected 5 cells, got 2"),
            (b'source_id,url,retrieved_at,http_status,sha256\na,"unterminated\n', "invalid CSV"),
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
        mybrown_row = next(row for row in baseline["insurers.csv"].splitlines()
                           if row.startswith(b"nonlife-mybrown,"))
        coop_row = next(row for row in baseline["cooperatives_and_others.csv"].splitlines()
                        if row.startswith(b"coop-suhyup,"))
        probe = next(row for row in baseline["access_log.csv"].splitlines()
                     if b"source:probe_www.kdic.or.kr.html," in row)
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
            ("excluded_or_historical.csv", b"entity_evidence,", b"status,", "deprecated field `status`"),
            ("cooperatives_and_others.csv", b",in_denominator,scope_adr,scope\r\n", b",scope_adr,scope\r\n",
             "missing required columns: in_denominator"),
            ("cooperatives_and_others.csv", coop_row, coop_row.replace(b",excluded", b",included"),
             "scope='included'"),
            ("cooperatives_and_others.csv", coop_row, coop_row.replace(b",kidi_sitelink,", b",kidi_sitelink;kidi_sitelink,"),
             "duplicate listed_in token 'kidi_sitelink'"),
            ("access_log.csv", probe, probe.replace(b"https://", b"http://", 1),
             "url must be a valid HTTPS URL"),
            ("insurers.csv", b"https://www.chubblife.co.kr/front/official/sale/list.do", b"https://%zz/",
             "disclosure_url must be a valid HTTPS URL"),
            ("access_log.csv", probe + b"\r\n", b"", "expected 112 data rows, found 111"),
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


if __name__ == "__main__":
    unittest.main()
