import sqlite3
import tempfile
import unittest
from pathlib import Path

import cli
from extractors.document_extractor import DocumentExtractor
from processing.exporters import table_to_sql, to_sql


class TestSQLExport(unittest.TestCase):
    def test_csv_to_executable_sqlite_script_and_roundtrip_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "employees.csv"
            csv_path.write_text(
                "Name,Age,Salary,Active,Order\n"
                "Alice Smith,30,$85000.50,true,1\n"
                "Bob O'Connor,25,$62000.00,false,2\n"
                "Cara,,$71500,yes,\n",
                encoding="utf-8",
            )
            res = DocumentExtractor.extract(csv_path)
            sql_script = res["sql"]
            self.assertIn("CREATE TABLE IF NOT EXISTS", sql_script)
            self.assertIn('"order_col"', sql_script)

            # Execute directly in an in-memory SQLite database to verify 100% validity
            conn = sqlite3.connect(":memory:")
            conn.executescript(sql_script)
            rows = conn.execute('SELECT "name", "age", "salary", "active", "order_col" FROM "employees" ORDER BY "name"').fetchall()
            conn.close()

            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0][0], "Alice Smith")
            self.assertEqual(rows[0][1], 30)
            self.assertAlmostEqual(rows[0][2], 85000.5)
            self.assertEqual(rows[0][3], 1)
            self.assertEqual(rows[1][0], "Bob O'Connor")
            self.assertEqual(rows[1][3], 0)
            self.assertIsNone(rows[2][1])
            self.assertIsNone(rows[2][4])

    def test_postgresql_and_mysql_dialects_and_metadata_tables(self):
        tbl = {
            "table_id": "t1",
            "title": "2026 Sales",
            "headers": ["Item", "Item", "Total", "Date"],
            "column_types": {"Item": "text", "Total": "currency", "Date": "date"},
            "rows": [["Widget's", "A", "$19.99", "2026-12-01"]],
        }
        pg_sql = table_to_sql(tbl, dialect="postgresql", include_drop=True)
        self.assertIn('DROP TABLE IF EXISTS "_2026_sales";', pg_sql)
        self.assertIn('"item_2"', pg_sql)
        self.assertIn("DOUBLE PRECISION", pg_sql)

        my_sql = table_to_sql(tbl, dialect="mysql")
        self.assertIn("CREATE TABLE IF NOT EXISTS `_2026_sales`", my_sql)
        self.assertIn("DOUBLE", my_sql)

        with self.assertRaises(ValueError):
            table_to_sql(tbl, dialect="oracle")

    def test_cli_to_sql_and_extract_format_sql(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            out_sql = tmp_dir / "sample.sql"
            rc = cli.main(["to-sql", "sample.xlsx", "-o", str(out_sql), "--dialect", "sqlite"])
            self.assertEqual(rc, 0)
            self.assertTrue(out_sql.is_file())

            conn = sqlite3.connect(":memory:")
            conn.executescript(out_sql.read_text(encoding="utf-8"))
            doc_cnt = conn.execute('SELECT COUNT(*) FROM "docustruct_documents"').fetchone()[0]
            self.assertEqual(doc_cnt, 1)
            conn.close()

            ext_dir = tmp_dir / "ext_out"
            rc2 = cli.main(["extract", "sample.txt", "-o", str(ext_dir), "-f", "sql"])
            self.assertEqual(rc2, 0)
            self.assertTrue((ext_dir / "sample.sql").is_file())

            sql_tables_only = to_sql(DocumentExtractor.extract("sample.xlsx")["ir"], include_metadata_tables=False)
            self.assertNotIn("docustruct_documents", sql_tables_only)


if __name__ == "__main__":
    unittest.main()
