"""Negative controls only. These tests produce no user-study evidence."""
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


GATE = runpy.run_path(str(Path(__file__).with_name("coverage.py")))


class GateControls(unittest.TestCase):
    def test_every_id_rejects_absent_results(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "confirmation-round.json"
            with patch.dict(GATE["Study"].validated.__globals__, RESULT=missing):
                for test_id, target in GATE["TEST_IDS"]:
                    method = target.split(".")[1]
                    case = GATE["Study"](method)
                    with self.subTest(test_id=test_id), self.assertRaisesRegex(
                            AssertionError, "actual confirmation-round"):
                        getattr(case, method)()

    def test_duplicate_key_is_a_failure_before_scoring(self):
        with tempfile.TemporaryDirectory() as directory:
            result = Path(directory) / "confirmation-round.json"
            result.write_text('{"round":null,"round":null}', encoding="utf-8")
            with patch.dict(GATE["Study"].validated.__globals__, RESULT=result):
                with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                    GATE["Study"]("test_confirmation").test_confirmation()
