"""Command-line interface for DocuStruct batch extraction, benchmarking, and diagnostics."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List

from core.runtime import detect_runtime_capabilities
from extractors.document_extractor import DocumentExtractor
from extractors.file_handler import FileHandler
from processing.exporters import to_json, to_sql


def _collect_files(target: Path, recursive: bool) -> List[Path]:
    if target.is_file():
        return [target]
    if not target.is_dir():
        raise FileNotFoundError(f"Path not found: {target}")
    pattern = "**/*" if recursive else "*"
    return sorted(
        p
        for p in target.glob(pattern)
        if p.is_file() and p.suffix.lower() in FileHandler.SUPPORTED_EXTENSIONS
    )


def cmd_doctor(_args: argparse.Namespace) -> int:
    caps = detect_runtime_capabilities()
    print(json.dumps(caps.to_dict(), indent=2))
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    target = Path(args.path)
    files = _collect_files(target, args.recursive)
    if not files:
        print(f"No supported documents found at: {target}", file=sys.stderr)
        return 1

    out_dir = Path(args.out) if args.out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    corpus_summary = []
    for fpath in files:
        res = DocumentExtractor.extract(fpath, chunk_tokens=args.chunk_tokens)
        corpus_summary.append({"file": str(fpath), **res["summary"]})

        if out_dir:
            stem = fpath.stem
            if args.format in {"json", "all"}:
                (out_dir / f"{stem}_structured.json").write_text(to_json(res["ir"]), encoding="utf-8")
            if args.format in {"markdown", "all"}:
                (out_dir / f"{stem}.md").write_text(res["markdown"], encoding="utf-8")
            if args.format in {"jsonl", "all"}:
                (out_dir / f"{stem}_chunks.jsonl").write_text(res["chunks_jsonl"], encoding="utf-8")
            if args.format in {"sql", "all"}:
                sql_str = to_sql(
                    res["ir"],
                    dialect=args.sql_dialect,
                    include_metadata_tables=not args.tables_only,
                )
                (out_dir / f"{stem}.sql").write_text(sql_str, encoding="utf-8")
        elif len(files) == 1:
            if args.format == "markdown":
                print(res["markdown"])
            elif args.format == "jsonl":
                print(res["chunks_jsonl"])
            elif args.format == "sql":
                print(
                    to_sql(
                        res["ir"],
                        dialect=args.sql_dialect,
                        include_metadata_tables=not args.tables_only,
                    )
                )
            else:
                print(to_json(res["ir"]))

    if out_dir or len(files) > 1:
        print(json.dumps({"processed": len(corpus_summary), "documents": corpus_summary}, indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("api:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    from benchmarks.run_benchmarks import run_all_benchmarks

    report = run_all_benchmarks(include_ocr=not args.no_ocr_synth, out_json=args.out)
    if args.open_source:
        from benchmarks.open_source_datasets import (
            download_open_source_datasets,
            evaluate_open_source_datasets,
        )

        if not args.offline:
            download_open_source_datasets(args.datasets_dir, limit_per_dataset=args.limit)
        report["open_source"] = evaluate_open_source_datasets(args.datasets_dir, run_ocr=not args.no_ocr_synth)
        if args.out:
            Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    from storage.repository import CorpusRepository

    repo = CorpusRepository(args.db)
    ans = repo.answer_question(args.question, top_k=args.top_k)
    print(json.dumps(ans, indent=2, ensure_ascii=False))
    return 0


def cmd_cluster(args: argparse.Namespace) -> int:
    from storage.repository import CorpusRepository

    repo = CorpusRepository(args.db)
    payload = {
        "clustering": repo.cluster_corpus(n_clusters=args.k),
        "anomalies": repo.detect_corpus_anomalies(),
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def cmd_train(args: argparse.Namespace) -> int:
    from ml.classifier import DEFAULT_MODEL_PATH, TrainableDocumentClassifier, _SEED_CORPUS

    samples = list(_SEED_CORPUS)
    if args.datasets_dir:
        root = Path(args.datasets_dir)
        ledgar_p = root / "ledgar.json"
        if ledgar_p.is_file():
            rows = json.loads(ledgar_p.read_text(encoding="utf-8")).get("rows", [])
            samples.extend(("legal_contract", r["row"].get("text", "")) for r in rows if r.get("row", {}).get("text"))
        arxiv_p = root / "arxiv_classification.json"
        if arxiv_p.is_file():
            rows = json.loads(arxiv_p.read_text(encoding="utf-8")).get("rows", [])
            samples.extend(("scientific_paper", r["row"].get("text", "")[:8000]) for r in rows if r.get("row", {}).get("text"))
        for fname, lbl in (("pep8.html", "technical_specification"), ("fastapi_readme.md", "technical_specification"), ("penguins.csv", "tabular_dataset")):
            fp = root / fname
            if fp.is_file():
                samples.append((lbl, fp.read_text(encoding="utf-8", errors="ignore")[:8000]))

    clf = TrainableDocumentClassifier(alpha=0.5).fit(samples)
    out_path = clf.save(args.out or DEFAULT_MODEL_PATH)
    metrics = clf.evaluate(samples)
    print(json.dumps({"model_path": str(out_path), "training_samples": len(samples), "evaluation": metrics}, indent=2))
    return 0


def cmd_to_sql(args: argparse.Namespace) -> int:
    target = Path(args.path)
    files = _collect_files(target, args.recursive)
    if not files:
        print(f"No supported documents found at: {target}", file=sys.stderr)
        return 1

    scripts: List[str] = []
    for fpath in files:
        res = DocumentExtractor.extract(fpath)
        scripts.append(
            to_sql(
                res["ir"],
                dialect=args.dialect,
                table_prefix=args.prefix or (fpath.stem if len(files) > 1 else ""),
                include_metadata_tables=not args.tables_only,
                include_drop=args.drop,
            )
        )

    combined = "\n".join(scripts)
    if args.out:
        out_path = Path(args.out)
        if out_path.suffix.lower() == ".sql":
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(combined, encoding="utf-8")
            print(json.dumps({"converted": len(files), "sql_file": str(out_path), "dialect": args.dialect}, indent=2))
        else:
            out_path.mkdir(parents=True, exist_ok=True)
            written = []
            for fpath, sql_txt in zip(files, scripts):
                dest = out_path / f"{fpath.stem}.sql"
                dest.write_text(sql_txt, encoding="utf-8")
                written.append(str(dest))
            print(json.dumps({"converted": len(written), "sql_files": written, "dialect": args.dialect}, indent=2))
    else:
        print(combined)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docustruct",
        description="DocuStruct Intelligent Document Engineering CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Inspect Python and OCR/CV backend capabilities")
    p_doc.set_defaults(func=cmd_doctor)

    p_srv = sub.add_parser("serve", help="Start the DocuStruct ASGI REST API server")
    p_srv.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    p_srv.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    p_srv.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    p_srv.set_defaults(func=cmd_serve)

    p_bmk = sub.add_parser("benchmark", help="Run OCR CER/WER, classifier F1, and pipeline latency benchmarks")
    p_bmk.add_argument("--no-ocr-synth", action="store_true", help="Skip synthetic OCR accuracy benchmark")
    p_bmk.add_argument("--open-source", action="store_true", help="Download and evaluate real online open-source datasets")
    p_bmk.add_argument("--offline", action="store_true", help="Evaluate previously cached open-source datasets without network access")
    p_bmk.add_argument("--datasets-dir", default="output/open_source_datasets", help="Cache directory for open-source datasets")
    p_bmk.add_argument("--limit", type=int, default=5, help="Sample rows per HuggingFace dataset (default: 5)")
    p_bmk.add_argument("-o", "--out", help="Optional path to save benchmark JSON report")
    p_bmk.set_defaults(func=cmd_benchmark)

    p_ext = sub.add_parser("extract", help="Extract, analyze, and export one file or directory")
    p_ext.add_argument("path", help="File or directory path to process")
    p_ext.add_argument("-o", "--out", help="Output directory for exported artifacts")
    p_ext.add_argument(
        "-f",
        "--format",
        choices=["json", "markdown", "jsonl", "sql", "all"],
        default="json",
        help="Export format (default: json)",
    )
    p_ext.add_argument("--sql-dialect", choices=["sqlite", "postgresql", "mysql"], default="sqlite", help="SQL dialect for sql/all export")
    p_ext.add_argument("--tables-only", action="store_true", help="Export only extracted tables when generating SQL")
    p_ext.add_argument("-r", "--recursive", action="store_true", help="Recurse into subdirectories")
    p_ext.add_argument("--chunk-tokens", type=int, default=220, help="Target tokens per RAG chunk")
    p_ext.set_defaults(func=cmd_extract)

    p_sql = sub.add_parser("to-sql", help="Directly convert any supported file or directory into executable SQL")
    p_sql.add_argument("path", help="File or directory path to convert")
    p_sql.add_argument("-o", "--out", help="Output .sql file or directory (prints to stdout if omitted)")
    p_sql.add_argument("--dialect", choices=["sqlite", "postgresql", "mysql"], default="sqlite", help="Target SQL dialect (default: sqlite)")
    p_sql.add_argument("--prefix", default="", help="Optional SQL table name prefix")
    p_sql.add_argument("--tables-only", action="store_true", help="Emit only extracted relational tables without DocuStruct metadata tables")
    p_sql.add_argument("--drop", action="store_true", help="Include DROP TABLE IF EXISTS statements")
    p_sql.add_argument("-r", "--recursive", action="store_true", help="Recurse into subdirectories")
    p_sql.set_defaults(func=cmd_to_sql)

    p_ask = sub.add_parser("ask", help="Run Hybrid RAG Q&A over the persisted SQLite corpus")
    p_ask.add_argument("question", help="Natural-language question to answer")
    p_ask.add_argument("--db", default="output/docustruct_corpus.db", help="Path to SQLite corpus DB")
    p_ask.add_argument("--top-k", type=int, default=5, help="Number of RAG passages to retrieve")
    p_ask.set_defaults(func=cmd_ask)

    p_clu = sub.add_parser("cluster", help="Run Spherical K-Means++ clustering and anomaly detection on the corpus")
    p_clu.add_argument("--db", default="output/docustruct_corpus.db", help="Path to SQLite corpus DB")
    p_clu.add_argument("-k", type=int, default=None, help="Optional fixed cluster count (auto-tuned if omitted)")
    p_clu.set_defaults(func=cmd_cluster)

    p_trn = sub.add_parser("train", help="Train and persist the Multinomial Naive Bayes TF-IDF document classifier")
    p_trn.add_argument("--datasets-dir", help="Optional cached open-source datasets directory to include in training")
    p_trn.add_argument("-o", "--out", default="output/docustruct_classifier.json", help="Output path for trained model JSON")
    p_trn.set_defaults(func=cmd_train)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
