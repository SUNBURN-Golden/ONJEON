"""Check docproc's clause IDs independently of the native PDF extraction suite."""
import unittest

from services.docproc.docproc import clause_id, segment_id


TEST_IDS = [
    ("clause-id-reextract-new", "ClauseOccurrenceIds.test_reextract_new"),
]


class ClauseOccurrenceIds(unittest.TestCase):
    def test_reextract_new(self):
        segment = segment_id("ab" * 32, 1, 2, "terms", "explicit-0.1")
        first = clause_id(segment, "article-2-line-1", 2, "docproc-text@1.1")
        second = clause_id(segment, "article-2-line-1", 2, "docproc-text@1.2")

        self.assertEqual(first, f"clause:{segment}/article-2-line-1#p2:docproc-text@1.1")
        self.assertEqual(second, f"clause:{segment}/article-2-line-1#p2:docproc-text@1.2")
        self.assertNotEqual(first, second)
