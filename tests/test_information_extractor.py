import unittest

from processing.information_extractor import InformationExtractor


class TestInformationExtractor(unittest.TestCase):
    def test_normalized_dates_currencies_identifiers_and_kv(self):
        text = """
        Invoice Number: INV-2048
        Contact: billing@acme.org
        Phone: +91 9876543210
        Issue Date: 18/11/2026
        Due Date: 2026-12-01
        Launch Date: 5 Jan 2026
        Total Amount: $1,250.50
        Tax Rate: 18.5%
        Paper: 10.1145/3442188.3445922
        Website: https://example.org/spec
        """
        ext = InformationExtractor(text)
        self.assertEqual(ext.extract_emails(), ["billing@acme.org"])
        self.assertEqual(len(ext.extract_phone_numbers()), 1)
        self.assertEqual(len(ext.extract_dates()), 3)

        full = ext.extract_all()
        iso_dates = {d["iso_8601"] for d in full["dates"]}
        self.assertEqual(iso_dates, {"2026-11-18", "2026-12-01", "2026-01-05"})
        self.assertEqual(full["monetary_amounts"][0]["value"], 1250.5)
        self.assertEqual(full["monetary_amounts"][0]["currency"], "USD")
        self.assertEqual(full["percentages"][0]["value"], 18.5)
        self.assertIn("10.1145/3442188.3445922", full["identifiers"]["dois"])
        self.assertIn("INV-2048", full["identifiers"]["reference_ids"])
        self.assertTrue(any(kv["key"] == "Invoice Number" and kv["value"] == "INV-2048" for kv in full["key_value_pairs"]))

    def test_european_currencies_mdy_dates_ibans_and_multi_kv_lines(self):
        text = (
            "Invoice no: 97159829\n"
            "Date of issue: 09/18/2015\n"
            "Due Date: 06/02/2015\n"
            "Tax Id: 985-73-8194 Tax Id: 994-72-1270\n"
            "IBAN: GB81LZWO32519172531418\n"
            "Subtotal: $ 889,20  Gross: 1.250,50 EUR\n"
        )
        full = InformationExtractor(text).extract_all()
        iso_dates = {d["raw"]: d["iso_8601"] for d in full["dates"]}
        self.assertEqual(iso_dates["09/18/2015"], "2015-09-18")
        # Document-level MDY inference from 09/18/2015 disambiguates 06/02/2015 -> June 2
        self.assertEqual(iso_dates["06/02/2015"], "2015-06-02")

        amounts = {m["currency"]: m["value"] for m in full["monetary_amounts"]}
        self.assertEqual(amounts["USD"], 889.2)
        self.assertEqual(amounts["EUR"], 1250.5)

        self.assertIn("97159829", full["identifiers"]["reference_ids"])
        self.assertIn("GB81LZWO32519172531418", full["identifiers"]["ibans"])

        tax_ids = [kv["value"] for kv in full["key_value_pairs"] if kv["key"] == "Tax Id"]
        self.assertEqual(tax_ids, ["985-73-8194", "994-72-1270"])


if __name__ == "__main__":
    unittest.main()
