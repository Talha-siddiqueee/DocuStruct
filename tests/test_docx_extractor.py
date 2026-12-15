import unittest

from extractors.docx_extractor import DOCXExtractor


class TestDOCXExtractor(unittest.TestCase):
    def test_sample_docx_extraction_and_tables(self):
        res = DOCXExtractor("sample.docx").extract_text()
        self.assertEqual(res["file_name"], "sample.docx")
        self.assertGreaterEqual(res["total_paragraphs"], 3)
        self.assertEqual(res["total_tables"], 1)
        self.assertEqual(res["tables"][0]["rows"][0], ["Name", "Age", "Department"])
        self.assertGreater(len(res["ordered_blocks"]), 0)
        self.assertEqual(len(res["profiled_tables"]), 1)
        self.assertEqual(res["profiled_tables"][0]["column_types"]["Age"], "integer")


if __name__ == "__main__":
    unittest.main()
