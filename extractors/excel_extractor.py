"""Spreadsheet & delimited tabular extractor with statistical column profiling."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List

from openpyxl import load_workbook

from extractors.file_handler import FileHandler
from processing.table_profiler import profile_table


class ExcelExtractor:
    """Extracts and profiles sheets from XLSX, XLSM, CSV, and TSV files."""

    SUPPORTED_EXTENSIONS = {".xlsx", ".xlsm", ".csv", ".tsv"}

    def __init__(self, file_path):
        self.file_path = Path(file_path)
        self.file_handler = FileHandler(file_path)

    @staticmethod
    def _coerce_csv_cell(val: str) -> Any:
        s = val.strip()
        if s == "":
            return None
        try:
            if "." not in s and "e" not in s.lower():
                return int(s)
            return float(s)
        except ValueError:
            return val

    def _extract_delimited(self, ext: str) -> Dict[str, Any]:
        raw = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                raw = self.file_path.read_text(encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        if raw is None:
            raise ValueError("Unable to decode delimited text file.")

        delimiter = "\t" if ext == ".tsv" else ","
        if ext == ".csv":
            try:
                dialect = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t|")
                delimiter = dialect.delimiter
            except csv.Error:
                delimiter = ","

        reader = csv.reader(raw.splitlines(), delimiter=delimiter)
        sheet_data: List[List[Any]] = []
        for row in reader:
            coerced = [self._coerce_csv_cell(c) for c in row]
            if any(v is not None for v in coerced):
                sheet_data.append(coerced)

        profiled = profile_table(
            sheet_data,
            table_id="sheet-001",
            title=self.file_path.stem,
            sheet_name=self.file_path.stem,
        )

        return {
            "file_name": self.file_handler.get_file_name(),
            "total_sheets": 1,
            "sheets": [
                {
                    "sheet_name": self.file_path.stem,
                    "total_rows": len(sheet_data),
                    "hidden": False,
                    "data": sheet_data,
                    "table_profile": profiled.to_dict(),
                }
            ],
        }

    def extract_data(self) -> Dict[str, Any]:
        """Extract all worksheets and compute statistical column profiles."""
        self.file_handler.validate_files()
        ext = self.file_handler.get_file_extension()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise ValueError("Only XLSX, XLSM, CSV, and TSV files are supported.")

        if ext in {".csv", ".tsv"}:
            try:
                return self._extract_delimited(ext)
            except Exception as error:
                raise RuntimeError(f"Tabular extraction failed: {error}") from error

        workbook = None
        try:
            workbook = load_workbook(filename=self.file_path, read_only=True, data_only=True)
            extracted_sheets: List[Dict[str, Any]] = []

            for idx, sheet in enumerate(workbook.worksheets, start=1):
                sheet_data: List[List[Any]] = []
                for row in sheet.iter_rows(values_only=True):
                    row_data = list(row)
                    # Trim trailing None cells for cleaner tables
                    while row_data and row_data[-1] is None:
                        row_data.pop()
                    if any(value is not None for value in row_data):
                        sheet_data.append(row_data)

                profiled = profile_table(
                    sheet_data,
                    table_id=f"sheet-{idx:03d}",
                    title=sheet.title,
                    sheet_name=sheet.title,
                )
                extracted_sheets.append(
                    {
                        "sheet_name": sheet.title,
                        "total_rows": len(sheet_data),
                        "hidden": getattr(sheet, "sheet_state", "visible") != "visible",
                        "data": sheet_data,
                        "table_profile": profiled.to_dict(),
                    }
                )

            return {
                "file_name": self.file_handler.get_file_name(),
                "total_sheets": len(extracted_sheets),
                "sheets": extracted_sheets,
            }

        except Exception as error:
            raise RuntimeError(f"Excel extraction failed: {error}") from error
        finally:
            if workbook is not None:
                workbook.close()
