"""Quantitative benchmark suite measuring OCR CER/WER, classifier F1, and pipeline latency."""

from __future__ import annotations

import json
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Sequence

from core.runtime import find_tesseract_executable
from extractors.document_extractor import DocumentExtractor
from extractors.image_extractor import ImageExtractor
from processing.information_extractor import InformationExtractor
from processing.scientific_analyzer import ScientificAnalyzer


def _levenshtein(seq_a: Sequence[Any], seq_b: Sequence[Any]) -> int:
    n, m = len(seq_a), len(seq_b)
    if n == 0:
        return m
    if m == 0:
        return n
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        curr = [i] + [0] * m
        ai = seq_a[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ai == seq_b[j - 1] else 1
            curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[m]


def compute_cer_wer(reference: str, hypothesis: str) -> Dict[str, float]:
    """Compute normalized Character Error Rate (CER) and Word Error Rate (WER)."""
    ref_norm = " ".join((reference or "").split())
    hyp_norm = " ".join((hypothesis or "").split())
    cer = _levenshtein(list(ref_norm), list(hyp_norm)) / max(1, len(ref_norm))
    ref_words = ref_norm.split()
    hyp_words = hyp_norm.split()
    wer = _levenshtein(ref_words, hyp_words) / max(1, len(ref_words))
    return {"cer": round(cer, 4), "wer": round(wer, 4)}


_CLASSIFIER_BENCHMARK_SAMPLES: List[tuple[str, str, str]] = [
    ("invoice_financial", ".pdf", "INVOICE INV-501 Subtotal $400.00 Tax $40.00 Total Amount $440.00 Due Date 15 Nov 2026 Payment Remittance"),
    ("invoice_financial", ".txt", "Billing Receipt REF-9902 Amount Due: 1200 INR GST 18% Discount 5% Invoice Date: 2026-10-01"),
    ("scientific_paper", ".pdf", "Abstract. Hypothesis and methodology for theorem verification. DOI 10.1145/123456 arXiv:2502.01000 Experiment Results Discussion References."),
    ("scientific_paper", ".txt", "Abstract: We evaluate the algorithm on benchmark datasets. Methods, results, conclusion, and references et al."),
    ("resume_cv", ".docx", "Curriculum Vitae. Education: Bachelor of Engineering. Experience: 2 years internship. Skills: Python, SQL. GitHub, LinkedIn, Achievements."),
    ("resume_cv", ".txt", "Resume Summary. University Computer Science. Projects, Certifications, Skills, Experience, Email: dev@example.com Phone: +91 9876543210"),
    ("legal_contract", ".pdf", "AGREEMENT. Whereas the parties hereinafter agree to confidentiality, indemnification, warranty, governing jurisdiction, arbitration, and termination clause."),
    ("legal_contract", ".docx", "Contract Agreement. Liability obligations, indemnify party, confidential termination, governing law and signature."),
    ("tabular_dataset", ".xlsx", "Sheet Employees row column Salary Department records metrics mean csv dataset"),
    ("tabular_dataset", ".csv", "Dataset records column row mean metrics sheet Employee Department Salary"),
    ("technical_specification", ".md", "System Architecture Specification. API endpoint schema, authentication protocol, pipeline configuration, latency throughput requirements, deployment."),
    ("technical_specification", ".txt", "Technical Specification: REST API endpoint parameters, JSON schema validation, module pipeline architecture, deployment latency."),
]


def run_classifier_benchmark() -> Dict[str, Any]:
    """Evaluate zero-shot domain classifier Precision, Recall, and Macro-F1."""
    labels = sorted({lbl for lbl, _, _ in _CLASSIFIER_BENCHMARK_SAMPLES})
    tp: Counter = Counter()
    fp: Counter = Counter()
    fn: Counter = Counter()
    correct = 0

    for gold, ext, text in _CLASSIFIER_BENCHMARK_SAMPLES:
        ents = InformationExtractor(text).extract_all()
        pred = ScientificAnalyzer.classify_document(text, file_extension=ext, entities=ents)["predicted_domain"]
        if pred == gold:
            correct += 1
            tp[gold] += 1
        else:
            fp[pred] += 1
            fn[gold] += 1

    per_class: Dict[str, Dict[str, float]] = {}
    f1s: List[float] = []
    for lbl in labels:
        p = tp[lbl] / (tp[lbl] + fp[lbl]) if (tp[lbl] + fp[lbl]) > 0 else 0.0
        r = tp[lbl] / (tp[lbl] + fn[lbl]) if (tp[lbl] + fn[lbl]) > 0 else 0.0
        f1 = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
        per_class[lbl] = {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4)}
        f1s.append(f1)

    total = len(_CLASSIFIER_BENCHMARK_SAMPLES)
    return {
        "samples": total,
        "accuracy": round(correct / max(1, total), 4),
        "macro_f1": round(sum(f1s) / max(1, len(f1s)), 4),
        "per_class": per_class,
    }


def run_ocr_benchmark() -> Dict[str, Any]:
    """Generate synthetic ground-truth images and measure OCR CER, WER, and latency."""
    if not find_tesseract_executable():
        return {"skipped": True, "reason": "Tesseract executable not found"}

    import pymupdf

    cases = [
        ("clean_invoice", 180, "INVOICE INV-404\nTotal Amount: $1,250.00\nDate: 2026-11-18"),
        ("low_res_scan", 96, "DOCUSTRUCT BENCHMARK\nName: Alice Johnson\nEmail: alice@example.org"),
    ]
    results = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        for name, dpi, ground_truth in cases:
            doc = pymupdf.open()
            page = doc.new_page(width=760, height=260)
            y = 70
            for line in ground_truth.splitlines():
                page.insert_text((45, y), line, fontsize=20)
                y += 44
            img_path = Path(tmp_dir) / f"{name}.png"
            page.get_pixmap(dpi=dpi).save(str(img_path))
            doc.close()

            t0 = time.perf_counter()
            ocr_out = ImageExtractor(img_path, enable_preprocessing=True).extract_text()
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            metrics = compute_cer_wer(ground_truth, ocr_out["extracted_text"])
            results.append(
                {
                    "case": name,
                    "dpi": dpi,
                    "cer": metrics["cer"],
                    "wer": metrics["wer"],
                    "average_confidence": ocr_out["average_confidence"],
                    "latency_ms": ms,
                }
            )

    mean_cer = round(sum(r["cer"] for r in results) / len(results), 4)
    mean_wer = round(sum(r["wer"] for r in results) / len(results), 4)
    return {"skipped": False, "mean_cer": mean_cer, "mean_wer": mean_wer, "cases": results}


def run_pipeline_benchmark(sample_dir: str | Path = ".") -> Dict[str, Any]:
    """Measure end-to-end extraction latency & fidelity across built-in sample documents."""
    root = Path(sample_dir)
    candidates = [root / f for f in ("sample.pdf", "sample.docx", "sample.xlsx", "sample.png", "sample.txt") if (root / f).is_file()]
    rows = []
    for path in candidates:
        res = DocumentExtractor.extract(path)
        rows.append({"file": path.name, **res["summary"]})
    latencies = [r["processing_time_ms"] for r in rows]
    return {
        "files_tested": len(rows),
        "mean_latency_ms": round(sum(latencies) / max(1, len(latencies)), 2) if latencies else 0.0,
        "results": rows,
    }


def run_all_benchmarks(*, include_ocr: bool = True, out_json: str | Path | None = None) -> Dict[str, Any]:
    report = {
        "classifier": run_classifier_benchmark(),
        "pipeline": run_pipeline_benchmark(),
        "ocr": run_ocr_benchmark() if include_ocr else {"skipped": True, "reason": "Disabled via flag"},
    }
    if out_json:
        out_path = Path(out_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
