"""Download and evaluate DocuStruct on public open-source document datasets."""

from __future__ import annotations

import json
import re
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

from processing.information_extractor import InformationExtractor
from processing.scientific_analyzer import ScientificAnalyzer


DEFAULT_DATASET_CACHE = Path("output") / "open_source_datasets"

OPEN_SOURCE_DATASETS: Dict[str, Dict[str, str]] = {
    "funsd": {
        "source": "HuggingFace Datasets Server (nielsr/funsd, test split)",
        "url": "https://datasets-server.huggingface.co/rows?dataset=nielsr%2Ffunsd&config=default&split=test&offset=0&length={limit}",
        "task": "scanned_form_ocr",
    },
    "invoices_donut": {
        "source": "HuggingFace Datasets Server (katanaml-org/invoices-donut-data-v1, test split)",
        "url": "https://datasets-server.huggingface.co/rows?dataset=katanaml-org%2Finvoices-donut-data-v1&config=default&split=test&offset=0&length={limit}",
        "task": "invoice_ie_and_classification",
    },
    "ledgar": {
        "source": "HuggingFace Datasets Server (coastalcph/lex_glue, ledgar test split)",
        "url": "https://datasets-server.huggingface.co/rows?dataset=coastalcph%2Flex_glue&config=ledgar&split=test&offset=0&length={limit}",
        "task": "legal_classification",
    },
    "arxiv_classification": {
        "source": "HuggingFace Datasets Server (ccdv/arxiv-classification, test split)",
        "url": "https://datasets-server.huggingface.co/rows?dataset=ccdv%2Farxiv-classification&config=default&split=test&offset=0&length={limit}",
        "task": "scientific_classification",
    },
    "arxiv_pdf": {
        "source": "arXiv Open Access PDF (1301.3781)",
        "url": "https://arxiv.org/pdf/1301.3781",
        "task": "pdf_layout_and_kg",
    },
    "seaborn_penguins": {
        "source": "Seaborn Open Data (penguins.csv)",
        "url": "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/penguins.csv",
        "task": "tabular_profiling_and_chunking",
    },
    "pep8_html": {
        "source": "Python Enhancement Proposals (PEP 8 HTML)",
        "url": "https://peps.python.org/pep-0008/",
        "task": "html_structure_and_classification",
    },
    "fastapi_readme": {
        "source": "FastAPI GitHub README.md",
        "url": "https://raw.githubusercontent.com/fastapi/fastapi/master/README.md",
        "task": "markdown_structure_and_classification",
    },
    "tesseract_test": {
        "source": "Tesseract Official OCR Test Images (phototest.tif, eurotext.tif)",
        "url": "https://raw.githubusercontent.com/tesseract-ocr/test/master/testing/",
        "task": "ocr_sanity",
    },
}


def _fetch_bytes(url: str, dest: Path, *, force: bool = False, timeout: int = 25) -> bytes:
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return dest.read_bytes()
    req = urllib.request.Request(url, headers={"User-Agent": "DocuStruct-Benchmark/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = resp.read()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(payload)
    return payload


def _parse_money_float(raw: str) -> Optional[float]:
    cleaned = re.sub(r"[^\d.,-]", "", raw or "")
    if not cleaned:
        return None
    return InformationExtractor._parse_currency_number(cleaned)


def download_open_source_datasets(
    cache_dir: str | Path = DEFAULT_DATASET_CACHE,
    *,
    limit_per_dataset: int = 5,
    force: bool = False,
) -> Dict[str, Any]:
    """Download and cache curated subsets of online open-source datasets."""
    root = Path(cache_dir)
    root.mkdir(parents=True, exist_ok=True)
    downloaded: Dict[str, Any] = {}

    # 1. HuggingFace JSON row datasets
    for key in ("funsd", "invoices_donut", "ledgar", "arxiv_classification"):
        count = max(1, limit_per_dataset * (2 if key == "ledgar" else 1))
        url = OPEN_SOURCE_DATASETS[key]["url"].format(limit=count)
        meta_path = root / f"{key}.json"
        raw = json.loads(_fetch_bytes(url, meta_path, force=force).decode("utf-8"))
        rows = [item["row"] for item in raw.get("rows", [])]
        saved_images = 0
        if key in {"funsd", "invoices_donut"}:
            ext = ".png" if key == "funsd" else ".jpg"
            for idx, row in enumerate(rows):
                src_url = (row.get("image") or {}).get("src")
                if src_url:
                    _fetch_bytes(src_url, root / f"{key}_{idx}{ext}", force=force)
                    saved_images += 1
        downloaded[key] = {"rows": len(rows), "images": saved_images}

    # 2. Direct single-file public datasets
    direct_files = {
        "arxiv_pdf": "arxiv_1301_3781.pdf",
        "seaborn_penguins": "penguins.csv",
        "pep8_html": "pep8.html",
        "fastapi_readme": "fastapi_readme.md",
    }
    for key, fname in direct_files.items():
        data = _fetch_bytes(OPEN_SOURCE_DATASETS[key]["url"], root / fname, force=force)
        downloaded[key] = {"file": fname, "bytes": len(data)}

    # 3. Tesseract test images
    tess_base = OPEN_SOURCE_DATASETS["tesseract_test"]["url"]
    for img_name in ("phototest.tif", "eurotext.tif"):
        data = _fetch_bytes(f"{tess_base}{img_name}", root / img_name, force=force)
        downloaded[img_name] = {"bytes": len(data)}

    return {"cache_dir": str(root), "datasets": downloaded}


def _compute_cer_wer(reference: str, hypothesis: str) -> Dict[str, float]:
    from benchmarks.run_benchmarks import compute_cer_wer

    return compute_cer_wer(reference, hypothesis)


def evaluate_open_source_datasets(
    cache_dir: str | Path = DEFAULT_DATASET_CACHE,
    *,
    run_ocr: bool = True,
    run_pdf: bool = True,
) -> Dict[str, Any]:
    """Evaluate DocuStruct extractors, entity mining, classification, and chunking on cached datasets."""
    root = Path(cache_dir)
    if not root.exists():
        raise FileNotFoundError(f"Dataset cache directory not found: {root}")

    report: Dict[str, Any] = {"cache_dir": str(root), "evaluations": {}}
    clf_records: List[tuple[str, str]] = []  # (gold, pred)

    # 1. Legal clause classification (LEDGAR)
    ledgar_path = root / "ledgar.json"
    if ledgar_path.exists():
        rows = [r["row"] for r in json.loads(ledgar_path.read_text(encoding="utf-8")).get("rows", [])]
        correct = 0
        for row in rows:
            txt = row.get("text", "")
            ents = InformationExtractor(txt).extract_all()
            pred = ScientificAnalyzer.classify_document(txt, file_extension=".txt", entities=ents)["predicted_domain"]
            clf_records.append(("legal_contract", pred))
            if pred == "legal_contract":
                correct += 1
        report["evaluations"]["ledgar_legal"] = {
            "samples": len(rows),
            "accuracy": round(correct / max(1, len(rows)), 4),
        }

    # 2. Scientific paper classification (arXiv-classification)
    arxiv_cls_path = root / "arxiv_classification.json"
    if arxiv_cls_path.exists():
        rows = [r["row"] for r in json.loads(arxiv_cls_path.read_text(encoding="utf-8")).get("rows", [])]
        correct = 0
        for row in rows:
            txt = (row.get("text") or "")[:8000]
            ents = InformationExtractor(txt).extract_all()
            pred = ScientificAnalyzer.classify_document(txt, file_extension=".pdf", entities=ents)["predicted_domain"]
            clf_records.append(("scientific_paper", pred))
            if pred == "scientific_paper":
                correct += 1
        report["evaluations"]["arxiv_classification"] = {
            "samples": len(rows),
            "accuracy": round(correct / max(1, len(rows)), 4),
        }

    # 3. HTML & Markdown technical docs
    from extractors.text_extractor import TXTExtractor

    for key, fname, ext in (
        ("pep8_html", "pep8.html", ".html"),
        ("fastapi_readme", "fastapi_readme.md", ".md"),
    ):
        fpath = root / fname
        if fpath.exists():
            res = TXTExtractor(fpath).extract_text()
            ents = InformationExtractor(res["content"]).extract_all()
            clf = ScientificAnalyzer.classify_document(res["content"], file_extension=ext, entities=ents)
            clf_records.append(("technical_specification", clf["predicted_domain"]))
            report["evaluations"][key] = {
                "predicted_domain": clf["predicted_domain"],
                "confidence": clf["confidence"],
                "blocks": len(res["blocks"]),
                "tables": res.get("total_tables", 0),
            }

    # 4. Tabular CSV profiling & RAG chunking (Seaborn Penguins)
    penguins_path = root / "penguins.csv"
    if penguins_path.exists():
        from core.schema import DocumentBlock
        from extractors.excel_extractor import ExcelExtractor
        from processing.exporters import table_to_markdown

        ex_res = ExcelExtractor(penguins_path).extract_data()
        prof = ex_res["sheets"][0]["table_profile"]
        md_tbl = table_to_markdown(prof["headers"], prof["rows"])
        chunks = ScientificAnalyzer.build_semantic_chunks(
            [DocumentBlock(block_id="blk-0001", block_type="table", text=md_tbl, reading_order=1)],
            target_tokens=220,
        )
        ents = InformationExtractor(md_tbl).extract_all()
        clf = ScientificAnalyzer.classify_document(md_tbl, file_extension=".csv", entities=ents)
        clf_records.append(("tabular_dataset", clf["predicted_domain"]))
        report["evaluations"]["seaborn_penguins"] = {
            "rows": prof["row_count"],
            "columns": prof["column_count"],
            "column_types": prof["column_types"],
            "predicted_domain": clf["predicted_domain"],
            "rag_chunks": len(chunks),
            "max_chunk_tokens": max((c["estimated_tokens"] for c in chunks), default=0),
        }

    # 5. OCR & Structured IE on FUNSD + Invoices Donut
    if run_ocr:
        from core.runtime import find_tesseract_executable

        if find_tesseract_executable():
            from extractors.image_extractor import ImageExtractor

            funsd_path = root / "funsd.json"
            if funsd_path.exists():
                rows = [r["row"] for r in json.loads(funsd_path.read_text(encoding="utf-8")).get("rows", [])]
                funsd_cases = []
                for idx, row in enumerate(rows):
                    img_p = root / f"funsd_{idx}.png"
                    if not img_p.exists():
                        continue
                    ocr = ImageExtractor(img_p, enable_preprocessing=True).extract_text()
                    gt = " ".join(row.get("words", []))
                    m = _compute_cer_wer(gt, ocr["extracted_text"])
                    kvs = InformationExtractor(ocr["extracted_text"]).extract_key_value_pairs()
                    funsd_cases.append(
                        {
                            "sample": img_p.name,
                            "cer": m["cer"],
                            "wer": m["wer"],
                            "confidence": ocr["average_confidence"],
                            "kv_pairs": len(kvs),
                        }
                    )
                if funsd_cases:
                    report["evaluations"]["funsd_ocr"] = {
                        "samples": len(funsd_cases),
                        "mean_cer": round(sum(c["cer"] for c in funsd_cases) / len(funsd_cases), 4),
                        "mean_wer": round(sum(c["wer"] for c in funsd_cases) / len(funsd_cases), 4),
                        "cases": funsd_cases,
                    }

            inv_path = root / "invoices_donut.json"
            if inv_path.exists():
                rows = [r["row"] for r in json.loads(inv_path.read_text(encoding="utf-8")).get("rows", [])]
                inv_cases = []
                inv_hits = Counter()
                inv_total = 0
                for idx, row in enumerate(rows):
                    img_p = root / f"invoices_donut_{idx}.jpg"
                    if not img_p.exists():
                        continue
                    inv_total += 1
                    ocr = ImageExtractor(img_p, enable_preprocessing=True).extract_text()
                    ents = InformationExtractor(ocr["extracted_text"]).extract_all()
                    clf = ScientificAnalyzer.classify_document(ocr["extracted_text"], file_extension=".jpg", entities=ents)
                    clf_records.append(("invoice_financial", clf["predicted_domain"]))

                    gt_parse = json.loads(row.get("ground_truth", "{}")).get("gt_parse", {})
                    gt_hdr = gt_parse.get("header", {})
                    gt_sum = gt_parse.get("summary", {})

                    no_hit = gt_hdr.get("invoice_no") in ents["identifiers"]["reference_ids"]
                    gross_gt = _parse_money_float(gt_sum.get("total_gross_worth", ""))
                    money_vals = {round(m["value"], 2) for m in ents["monetary_amounts"]}
                    gross_hit = gross_gt is not None and round(gross_gt, 2) in money_vals
                    iban_hit = bool(ents["identifiers"].get("ibans"))
                    date_hit = bool(ents["dates"])

                    inv_hits["invoice_no"] += int(no_hit)
                    inv_hits["gross_total"] += int(gross_hit)
                    inv_hits["iban"] += int(iban_hit)
                    inv_hits["date"] += int(date_hit)
                    inv_cases.append(
                        {
                            "sample": img_p.name,
                            "domain": clf["predicted_domain"],
                            "invoice_no_hit": no_hit,
                            "gross_total_hit": gross_hit,
                            "iban_hit": iban_hit,
                            "date_hit": date_hit,
                        }
                    )
                if inv_total:
                    report["evaluations"]["invoices_donut"] = {
                        "samples": inv_total,
                        "invoice_no_recall": round(inv_hits["invoice_no"] / inv_total, 4),
                        "gross_total_recall": round(inv_hits["gross_total"] / inv_total, 4),
                        "iban_recall": round(inv_hits["iban"] / inv_total, 4),
                        "date_recall": round(inv_hits["date"] / inv_total, 4),
                        "cases": inv_cases,
                    }

    # 6. Real arXiv PDF pipeline evaluation
    pdf_path = root / "arxiv_1301_3781.pdf"
    if run_pdf and pdf_path.exists():
        from extractors.document_extractor import DocumentExtractor

        pdf_res = DocumentExtractor.extract(pdf_path)
        ir = pdf_res["ir"]
        titles = [b["text"] for b in ir["blocks"] if b["block_type"] == "title"]
        report["evaluations"]["arxiv_pdf"] = {
            "domain": pdf_res["summary"]["domain"],
            "fidelity_score": pdf_res["summary"]["fidelity_score"],
            "titles": titles,
            "sections": len(ir["sections"]),
            "tables": len(ir["tables"]),
            "chunks": len(ir["chunks"]),
            "kg_nodes": ir["knowledge_graph"]["metrics"]["node_count"],
            "kg_edges": ir["knowledge_graph"]["metrics"]["edge_count"],
            "processing_time_ms": pdf_res["summary"]["processing_time_ms"],
        }

    # Overall classification macro-F1 across all evaluated datasets
    if clf_records:
        labels = sorted({g for g, _ in clf_records} | {p for _, p in clf_records})
        tp: Counter = Counter()
        fp: Counter = Counter()
        fn: Counter = Counter()
        correct = 0
        for gold, pred in clf_records:
            if gold == pred:
                correct += 1
                tp[gold] += 1
            else:
                fp[pred] += 1
                fn[gold] += 1
        gold_labels = sorted({g for g, _ in clf_records})
        f1s = []
        for lbl in gold_labels:
            p = tp[lbl] / (tp[lbl] + fp[lbl]) if (tp[lbl] + fp[lbl]) > 0 else 0.0
            r = tp[lbl] / (tp[lbl] + fn[lbl]) if (tp[lbl] + fn[lbl]) > 0 else 0.0
            f1s.append((2 * p * r / (p + r)) if (p + r) > 0 else 0.0)
        report["overall_classification"] = {
            "samples": len(clf_records),
            "accuracy": round(correct / len(clf_records), 4),
            "macro_f1": round(sum(f1s) / max(1, len(f1s)), 4),
        }

    return report
