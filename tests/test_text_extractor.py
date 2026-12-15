import tempfile
import unittest
from pathlib import Path

from extractors.text_extractor import TXTExtractor


class TestTXTExtractor(unittest.TestCase):
    def test_sample_txt_extraction(self):
        res = TXTExtractor("sample.txt").extract_text()
        self.assertEqual(res["file_name"], "sample.txt")
        self.assertGreater(res["total_words"], 5)
        self.assertTrue(any(kv["key"] == "Name" and kv["value"] == "John Smith" for kv in res["key_values"]))

    def test_markdown_and_html_and_cp1252(self):
        with tempfile.TemporaryDirectory() as tmp:
            md_path = Path(tmp) / "notes.md"
            md_path.write_text("# Architecture\n\n- Step one\n- Step two\n\n```python\nx = 1\n```\n", encoding="utf-8")
            md_res = TXTExtractor(md_path).extract_text()
            btypes = [b["block_type"] for b in md_res["blocks"]]
            self.assertEqual(btypes, ["heading", "list_item", "list_item", "code"])

            html_path = Path(tmp) / "page.html"
            html_path.write_text("<html><body><h1>Report</h1><p>Alpha beta.</p></body></html>", encoding="utf-8")
            html_res = TXTExtractor(html_path).extract_text()
            self.assertIn("Report", html_res["content"])
            self.assertEqual(html_res["blocks"][0]["block_type"], "heading")

            cp_path = Path(tmp) / "legacy.txt"
            cp_path.write_bytes("Café — résumé".encode("cp1252"))
            cp_res = TXTExtractor(cp_path).extract_text()
            self.assertEqual(cp_res["detected_encoding"], "cp1252")
            self.assertIn("Café", cp_res["content"])

    def test_html_and_markdown_table_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            md_path = Path(tmp) / "metrics.md"
            md_path.write_text(
                "# Results\n\n| Model | F1 |\n| --- | --- |\n| Alpha | 0.91 |\n| Beta | 0.95 |\n",
                encoding="utf-8",
            )
            md_res = TXTExtractor(md_path).extract_text()
            self.assertEqual(md_res["total_tables"], 1)
            self.assertEqual(md_res["profiled_tables"][0]["headers"], ["Model", "F1"])
            self.assertEqual(md_res["profiled_tables"][0]["row_count"], 2)

            html_path = Path(tmp) / "report.html"
            html_path.write_text(
                "<html><body><h1>Summary</h1><table><tr><th>Item</th><th>Qty</th></tr><tr><td>Pen</td><td>4</td></tr></table></body></html>",
                encoding="utf-8",
            )
            html_res = TXTExtractor(html_path).extract_text()
            self.assertEqual(html_res["total_tables"], 1)
            self.assertEqual(html_res["profiled_tables"][0]["headers"], ["Item", "Qty"])


if __name__ == "__main__":
    unittest.main()
