import unittest

from processing.text_cleaner import TextCleaner


class TestTextCleaner(unittest.TestCase):
    def test_ligatures_smart_quotes_and_hyphenation_repair(self):
        raw = "The \ufb01nal algo-\nrithm uses \u201csmart\u201d\u200b quotes."
        res = TextCleaner(raw).clean()
        cleaned = res["cleaned_text"]
        self.assertIn("final", cleaned)
        self.assertIn("algorithm", cleaned)
        self.assertIn('"smart"', cleaned)
        self.assertEqual(res["cleaning_report"]["ligatures_expanded"], 1)
        self.assertEqual(res["cleaning_report"]["hyphenations_repaired"], 1)
        self.assertEqual(res["cleaning_report"]["zero_width_removed"], 1)

    def test_preserves_key_value_lines_when_unwrapping(self):
        raw = "Name: John Smith\nAge: 25\nEmail: john@example.com\n\nThis sentence wraps\nacross two lines."
        res = TextCleaner(raw).clean()
        self.assertIn("Name: John Smith\nAge: 25", res["cleaned_text"])
        self.assertIn("This sentence wraps across two lines.", res["cleaned_text"])


if __name__ == "__main__":
    unittest.main()
