import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from extractors.excel_extractor import ExcelExtractor


class TestExcelExtractor(unittest.TestCase):
    def test_xlsx_sheets_and_statistical_profiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "metrics.xlsx"
            wb = Workbook()
            ws = wb.active
            ws.title = "Benchmarks"
            ws.append(["Model", "Latency_ms", "Accuracy"])
            ws.append(["Alpha", 10, 0.91])
            ws.append(["Beta", 20, 0.95])
            ws.append(["Gamma", 30, 0.94])
            wb.save(xlsx)

            res = ExcelExtractor(xlsx).extract_data()
            self.assertEqual(res["total_sheets"], 1)
            sheet = res["sheets"][0]
            self.assertEqual(sheet["sheet_name"], "Benchmarks")
            prof = sheet["table_profile"]
            self.assertEqual(prof["column_types"]["Latency_ms"], "integer")
            self.assertEqual(prof["column_types"]["Accuracy"], "float")
            self.assertEqual(prof["column_profiles"]["Latency_ms"]["mean"], 20.0)
            self.assertEqual(prof["column_profiles"]["Latency_ms"]["min"], 10.0)
            self.assertEqual(prof["column_profiles"]["Latency_ms"]["max"], 30.0)

    def test_csv_extraction_and_profiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "data.csv"
            csv_path.write_text("Item,Price,Count\nWidget,$10.50,2\nGadget,$20.00,4\n", encoding="utf-8")
            res = ExcelExtractor(csv_path).extract_data()
            self.assertEqual(res["total_sheets"], 1)
            prof = res["sheets"][0]["table_profile"]
            self.assertEqual(prof["column_types"]["Price"], "currency")
            self.assertEqual(prof["column_profiles"]["Count"]["sum"], 6.0)


if __name__ == "__main__":
    unittest.main()
