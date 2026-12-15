import json
import tempfile
import unittest
from pathlib import Path

from benchmarks.open_source_datasets import OPEN_SOURCE_DATASETS, evaluate_open_source_datasets
from benchmarks.run_benchmarks import compute_cer_wer, run_all_benchmarks, run_classifier_benchmark


class TestBenchmarks(unittest.TestCase):
    def test_cer_wer_computation(self):
        exact = compute_cer_wer("hello world", "hello world")
        self.assertEqual(exact["cer"], 0.0)
        self.assertEqual(exact["wer"], 0.0)

        err = compute_cer_wer("hello world", "hello word")
        self.assertGreater(err["cer"], 0.0)
        self.assertEqual(err["wer"], 0.5)

    def test_classifier_and_full_benchmark_runner(self):
        clf = run_classifier_benchmark()
        self.assertGreaterEqual(clf["accuracy"], 0.8)
        self.assertGreaterEqual(clf["macro_f1"], 0.8)

        report = run_all_benchmarks(include_ocr=True)
        self.assertIn("classifier", report)
        self.assertIn("pipeline", report)
        self.assertIn("ocr", report)
        if not report["ocr"]["skipped"]:
            self.assertLess(report["ocr"]["mean_cer"], 0.25)

    def test_open_source_dataset_evaluator_offline_cache(self):
        self.assertIn("funsd", OPEN_SOURCE_DATASETS)
        self.assertIn("invoices_donut", OPEN_SOURCE_DATASETS)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ledgar.json").write_text(
                json.dumps({"rows": [{"row": {"text": "Notwithstanding any covenant herein, the Borrower shall indemnify the Lender."}}]}),
                encoding="utf-8",
            )
            (root / "arxiv_classification.json").write_text(
                json.dumps({"rows": [{"row": {"text": "Abstract. Hypothesis and theorem for empirical dataset evaluation. arXiv:2501.01000."}}]}),
                encoding="utf-8",
            )
            (root / "penguins.csv").write_text(
                "species,bill_length_mm\nAdelie,39.1\nGentoo,46.1\n",
                encoding="utf-8",
            )
            report = evaluate_open_source_datasets(root, run_ocr=False, run_pdf=False)
            self.assertEqual(report["evaluations"]["ledgar_legal"]["accuracy"], 1.0)
            self.assertEqual(report["evaluations"]["arxiv_classification"]["accuracy"], 1.0)
            self.assertEqual(report["evaluations"]["seaborn_penguins"]["predicted_domain"], "tabular_dataset")
            self.assertEqual(report["overall_classification"]["accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
