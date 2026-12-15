import tempfile
import unittest
from pathlib import Path

import pymupdf

from core.runtime import find_tesseract_executable
from extractors.pdf_extractor import PDFExtractor


class TestPDFExtractor(unittest.TestCase):
    def test_sample_pdf_extraction(self):
        res = PDFExtractor("sample.pdf").extract_text()
        self.assertEqual(res["file_name"], "sample.pdf")
        self.assertEqual(res["total_pages"], 1)
        self.assertIn("DOCUSTRUCT PDF EXTRACTION TEST", res["pages"][0]["text"])
        self.assertGreater(len(res["pages"][0]["blocks"]), 0)

    def test_two_column_reading_order_and_typography(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "two_col.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=595, height=842)
            # Full-width title
            page.insert_text((72, 60), "SCIENTIFIC REPORT TITLE", fontsize=20)
            # Left column (x=50..260)
            page.insert_text((50, 120), "Left column first paragraph.", fontsize=11)
            page.insert_text((50, 150), "Left column second paragraph.", fontsize=11)
            # Right column (x=330..540)
            page.insert_text((330, 120), "Right column first paragraph.", fontsize=11)
            page.insert_text((330, 150), "Right column second paragraph.", fontsize=11)
            doc.save(pdf_path)
            doc.close()

            res = PDFExtractor(pdf_path).extract_text()
            p0 = res["pages"][0]
            self.assertEqual(p0["column_count"], 2)
            text = p0["text"]
            self.assertLess(text.index("Left column second"), text.index("Right column first"))
            types = [b["block_type"] for b in p0["blocks"]]
            self.assertIn("title", types)

    def test_repeated_header_footer_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "multipage.pdf"
            doc = pymupdf.open()
            for i in range(1, 4):
                p = doc.new_page()
                p.insert_text((72, 35), "ACME CONFIDENTIAL HEADER", fontsize=9)
                p.insert_text((72, 160), f"Body content on page {i}.", fontsize=11)
                p.insert_text((72, 800), f"Page {i} of 3", fontsize=9)
            doc.save(pdf_path)
            doc.close()

            res = PDFExtractor(pdf_path).extract_text()
            self.assertEqual(res["total_pages"], 3)
            p1_types = {b["text"]: b["block_type"] for b in res["pages"][0]["blocks"]}
            self.assertEqual(p1_types.get("ACME CONFIDENTIAL HEADER"), "header")

    def test_scanned_pdf_hybrid_ocr_fallback(self):
        if not find_tesseract_executable():
            self.skipTest("Tesseract executable not installed")
        with tempfile.TemporaryDirectory() as tmp:
            # Render text into a raster PNG, then embed it as an image-only PDF page
            src_doc = pymupdf.open()
            sp = src_doc.new_page(width=800, height=300)
            sp.insert_text((50, 120), "SCANNED INVOICE INV-909", fontsize=28)
            pix = sp.get_pixmap(dpi=150)
            src_doc.close()

            scan_pdf = Path(tmp) / "scanned.pdf"
            img_doc = pymupdf.open()
            page = img_doc.new_page(width=800, height=300)
            page.insert_image(page.rect, stream=pix.tobytes("png"))
            img_doc.save(scan_pdf)
            img_doc.close()

            res = PDFExtractor(scan_pdf, enable_ocr_fallback=True).extract_text()
            self.assertTrue(res["pages"][0]["ocr_used"])
            self.assertIn("INVOICE", res["pages"][0]["text"].upper())

    def test_vertical_arxiv_watermark_and_consistent_heading_levels(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "arxiv_style.pdf"
            doc = pymupdf.open()
            p1 = doc.new_page(width=595, height=842)
            # Vertical margin watermark at large font size
            p1.insert_text((24, 500), "arXiv:2601.00001v1 [cs.CL] 1 Jan 2026", fontsize=20, rotate=90)
            p1.insert_text((80, 90), "Multi-Line Research Title", fontsize=17)
            p1.insert_text((80, 112), "Second Line", fontsize=17)
            p1.insert_text((80, 170), "1 Introduction", fontsize=12)
            p1.insert_text((80, 200), "Body text explaining the methodology on page one.", fontsize=10)

            p2 = doc.new_page(width=595, height=842)
            p2.insert_text((80, 90), "2 Experiments", fontsize=12)
            p2.insert_text((80, 120), "Body text describing evaluation results on page two.", fontsize=10)
            doc.save(pdf_path)
            doc.close()

            res = PDFExtractor(pdf_path).extract_text()
            p1_blocks = res["pages"][0]["blocks"]
            p2_blocks = res["pages"][1]["blocks"]
            titles = [b for b in p1_blocks if b["block_type"] == "title"]
            self.assertEqual(len(titles), 1)
            self.assertIn("Multi-Line Research Title", titles[0]["text"])
            self.assertNotIn("arXiv:", titles[0]["text"])

            h1 = next(b for b in p1_blocks if "Introduction" in b["text"])
            h2 = next(b for b in p2_blocks if "Experiments" in b["text"])
            self.assertEqual(h1["level"], h2["level"])


if __name__ == "__main__":
    unittest.main()
