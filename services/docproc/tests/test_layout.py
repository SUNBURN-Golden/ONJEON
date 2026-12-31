"""Synthetic page-layout tests. No source documents or fabricated tool versions."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout  # noqa: E402


def line(text, box):
    return {"quote": text, "quote_basis": "fixture", "bbox": box, "words": [{"text": text, "bbox": box}]}


TSV = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
       "5\t1\t1\t1\t1\t1\t30\t60\t60\t12\t99\t10원\n"
       "5\t1\t1\t1\t1\t2\t93\t60\t30\t12\t80\t미만\n")


class Restoration(unittest.TestCase):
    def setUp(self):
        self.segment = dict(page_from=1, page_to=2, doc_role="rider_terms", seg_rule_ver="anchors-1",
                            boundary="confirmed", first_quote_sha256=layout.digest("제1조"),
                            last_quote_sha256=layout.digest("지접목적"))
        self.plan = {"segments": [self.segment], "pages": {"1": {"strategy": "text"},
                                                          "2": {"strategy": "auto", "printed_page": "7"}}}

    def assemble(self):
        def read(n, strategy):
            if strategy == "scan":
                return layout.ocr_lines(TSV), "tesseract-kor-eng", "fixture", None
            return [line({1: "제1조", 2: "지접목적"}[n], [1, 1, 20, 5])], "fixture", "fixture", None

        return layout.assemble(self.plan, layout.digest("fixture"), "fixture", "fixture", read)

    def test_boundary_needs_both_anchors_and_realizes_is_never_approved(self):
        result = self.assemble()
        self.assertEqual(result["segments"][0]["boundary"], "confirmed")
        self.assertEqual(result["realizes_candidates"][0]["review_status"], "pending")
        self.assertEqual(result["clauses"][0]["path_slug"], "article-1-line-1")
        self.assertEqual(result["clauses"][1]["quote"], "지접목적")
        self.assertEqual(result["clauses"][1]["printed_page"], "7")
        self.assertEqual(result["clauses"][1]["page"], 2)
        for field in ("first_quote_sha256", "last_quote_sha256", "boundary"):
            original = self.segment.pop(field)
            with self.subTest(field=field):
                self.assertEqual(self.assemble()["segments"][0]["boundary"], "unconfirmed")
                self.assertEqual(self.assemble()["realizes_candidates"][0]["hold_reason"], "extraction_uncertain")
            self.segment[field] = original

    def test_ocr_holds_even_when_anchors_match_and_preserves_boxes(self):
        old = self.assemble()
        self.plan["pages"]["2"]["strategy"] = "scan"
        self.segment["last_quote_sha256"] = layout.digest("10원 미만")
        result = self.assemble()
        self.assertNotIn("fingerprint", result["segments"][0])
        self.assertEqual(result["pages"][1]["strategy"], "scan")
        self.assertEqual(result["pages"][1]["extractor"]["version"], "fixture")
        self.assertNotEqual(old["clauses"][1]["id"], result["clauses"][1]["id"])
        self.assertEqual(result["clauses"][1]["bbox"], [10, 20, 41, 24])
        self.assertEqual(result["clauses"][1]["quote_basis"], "ocr-transcription")
        self.assertEqual(result["realizes_candidates"][0]["review_status"], "hold")
        self.assertTrue(all(c["hold_reason"] == "extraction_uncertain" and c["review_status"] == "hold"
                            for c in result["clauses"]))
        with self.assertRaises(ValueError):
            layout.ocr_lines(TSV.replace("\t60\t12\t99", "\t0\t12\t99"))

    def test_auto_fallback_does_not_run_ocr_when_text_is_required(self):
        with patch.object(layout.base, "page_lines", return_value=[]), \
                patch.object(layout, "scan", return_value=(layout.ocr_lines(TSV), "fixture")) as scan:
            with self.assertRaises(ValueError):
                layout.read_page(None, 1, "text", "fixture")
            scan.assert_not_called()
            self.assertEqual(layout.read_page(None, 1, "auto", "fixture")[1], "tesseract-kor-eng")

    def test_merged_cells_require_unique_coverage(self):
        table = {"x": [0, 10, 20], "y": [0, 5, 10], "spans": [[1, 1, 1, 2]]}
        lines = [line("공통", [1, 1, 18, 4]), line("하단", [11, 6, 19, 9]), line("?", [5, 6, 19, 9])]
        merged, lower, crossed = layout.restore(lines, {"table": table})
        self.assertEqual(merged[0]["table_cell"], dict(row=1, column=1, row_span=1,
                                                      column_span=2, bbox=[0, 0, 20, 5]))
        self.assertTrue(lower[1]["unresolved_cell"])
        self.assertEqual(crossed[0]["table_cell"]["column"], 2)
        table["spans"].append([1, 2, 2, 1])
        with self.assertRaises(ValueError):
            layout.grid(table)

    def test_two_columns_read_down_each_column_and_reject_crossings(self):
        options = {"order": "two_columns", "gutter_x": 50}
        lines = [line("C", [60, 1, 73, 5]), line("B", [1, 6, 21, 9]), line("A", [1, 1, 21, 5])]
        self.assertEqual([l["quote"] for l, _ in layout.restore(lines, options)], list("ABC"))
        with self.assertRaises(ValueError):
            layout.restore(lines + [line("D", [1, 11, 99, 14])], options)

    def test_hwp_reading_order_does_not_rewrite_cropped_quote(self):
        original = line("나 가\uf000", [5, 1, 25, 7])
        original["words"] = [{"text": "나", "bbox": [15, 1, 25, 7]},
                             {"text": "가\uf000", "bbox": [5, 1, 15, 7]}]
        before = copy.deepcopy(original)
        (restored, hint), = layout.restore([original], {"order": "hwp"})
        self.assertEqual(restored["quote"], before["quote"])
        self.assertEqual(hint["reading_order"], [1, 0])
        self.assertTrue(hint["unresolved_glyph"])
        self.assertEqual(original, before)


class NativeLayout(unittest.TestCase):
    def test_pinned_text_and_scan_round_trip(self):
        import os
        import shutil
        import tempfile
        from test_docproc import synthetic_pdf

        if not layout.base.tool_version().startswith("24.02.") or not shutil.which("tesseract"):
            if os.environ.get("DOCPROC_REQUIRE_PINNED") == "1":
                self.fail("pinned Poppler and Tesseract required")
            self.skipTest("requires the pinned docproc container")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture_only.pdf"
            synthetic_pdf(path)
            plan = {"segments": [dict(page_from=1, page_to=2, doc_role="annex", seg_rule_ver="anchors-1")],
                    "pages": {"1": {"strategy": "text"}, "2": {"strategy": "scan"}}}
            result = layout.extract(path, plan, "fixture")
            self.assertEqual([page["strategy"] for page in result["pages"]], ["text", "scan"])
            self.assertTrue(layout.verify(path, result))
            result["clauses"][-1]["quote"] += "tamper"
            with self.assertRaises(ValueError):
                layout.verify(path, result)
