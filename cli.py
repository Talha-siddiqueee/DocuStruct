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
from processing.exporters import to_json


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
        elif len(files) == 1:
            if args.format == "markdown":
                print(res["markdown"])
            elif args.format == "jsonl":
                print(res["chunks_jsonl"])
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
        choices=["json", "markdown", "jsonl", "all"],
        default="json",
        help="Export format (default: json)",
    )
    p_ext.add_argument("-r", "--recursive", action="store_true", help="Recurse into subdirectories")
    p_ext.add_argument("--chunk-tokens", type=int, default=220, help="Target tokens per RAG chunk")
    p_ext.set_defaults(func=cmd_extract)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
