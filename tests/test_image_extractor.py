import tempfile
import unittest
from pathlib import Path

import pymupdf

from core.runtime import find_tesseract_executable
from extractors.image_extractor import ImageExtractor


class TestImageExtractor(unittest.TestCase):
    def test_sample_png_ocr_and_tsv_stats(self):
        if not find_tesseract_executable():
            self.skipTest("Tesseract executable not installed")
        res = ImageExtractor("sample.png").extract_text()
        self.assertEqual(res["file_name"], "sample.png")
        self.assertGreater(res["total_characters"], 10)
        self.assertGreater(res["average_confidence"], 50.0)
        self.assertGreater(len(res["recognized_words"]), 3)
        self.assertGreater(len(res["lines"]), 1)
        self.assertIn("INV-101", res["extracted_text"])

    def test_rendered_synthetic_png_ocr(self):
        if not find_tesseract_executable():
            self.skipTest("Tesseract executable not installed")
        with tempfile.TemporaryDirectory() as tmp:
            doc = pymupdf.open()
            page = doc.new_page(width=900, height=280)
            page.insert_text((40, 100), "EXPERIMENT REPORT 2026", fontsize=26)
            page.insert_text((40, 160), "DOI: 10.1000/xyz123", fontsize=22)
            png_path = Path(tmp) / "synthetic.png"
            page.get_pixmap(dpi=150).save(str(png_path))
            doc.close()

            res = ImageExtractor(png_path).extract_text()
            self.assertIn("EXPERIMENT", res["extracted_text"].upper())
            self.assertIn("mean", res["confidence_stats"])

    def test_tsv_parser_handles_unclosed_quote_characters(self):
        tsv = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            "5\t1\t1\t1\t1\t1\t10\t10\t20\t12\t92.5\t\"Hello\n"
            "5\t1\t1\t1\t1\t2\t35\t10\t25\t12\t94.0\tWorld\n"
        )
        parsed = ImageExtractor._parse_tsv_output(tsv)
        self.assertEqual(parsed["extracted_text"], "\"Hello World")
        self.assertEqual(len(parsed["recognized_words"]), 2)


if __name__ == "__main__":
    unittest.main()
