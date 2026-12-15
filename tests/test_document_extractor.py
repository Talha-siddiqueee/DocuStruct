import json
import tempfile
import unittest
from pathlib import Path

import cli
from extractors.document_extractor import DocumentExtractor
from processing.exporters import table_to_csv


class TestDocumentExtractorAndCLI(unittest.TestCase):
    def test_end_to_end_pipeline_outputs_legacy_and_ir(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "invoice_sample.txt"
            sample.write_text(
                "INVOICE SUMMARY\n\n"
                "   INVOICE NUMBER: INV-101\n\n\n"
                "Name:    John Smith\n"
                "Email: john@northwind.co\n"
                "Date: 14 Nov 2026\n"
                "Total Amount: $2,000.00\n",
                encoding="utf-8",
            )
            res = DocumentExtractor.extract(sample)

            # Backwards-compatible keys
            self.assertEqual(res["file_name"], "invoice_sample.txt")
            self.assertEqual(res["file_extension"], ".txt")
            self.assertIn("data", res)
            self.assertIn("cleaned_data", res)

            # Canonical IR v2 keys
            ir = res["ir"]
            self.assertEqual(ir["schema_version"], "2.0")
            self.assertEqual(len(ir["provenance"]["sha256"]), 64)
            self.assertTrue(ir["provenance"]["signature_match"])
            self.assertEqual(ir["analytics"]["classification"]["predicted_domain"], "invoice_financial")
            self.assertIn("A", ir["quality"]["grade"])
            self.assertIn("# INVOICE SUMMARY", res["markdown"])
            self.assertIn("Name: John Smith", res["markdown"])
            self.assertTrue(res["chunks_jsonl"].strip())

    def test_table_csv_export_and_cli_extract(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            rc = cli.main(["extract", "sample.xlsx", "--out", str(out_dir), "--format", "all"])
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "sample_structured.json").is_file())
            self.assertTrue((out_dir / "sample.md").is_file())
            self.assertTrue((out_dir / "sample_chunks.jsonl").is_file())

            ir_payload = json.loads((out_dir / "sample_structured.json").read_text(encoding="utf-8"))
            csv_str = table_to_csv(ir_payload["tables"][0])
            self.assertIn("Name,Age,Department", csv_str)


if __name__ == "__main__":
    unittest.main()
