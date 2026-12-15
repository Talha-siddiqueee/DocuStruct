"""Downstream format exporters (Markdown, JSONL RAG chunks, CSV tables, JSON)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict, List

from core.schema import DocumentIR, ExtractedTable


def table_to_markdown(headers: List[str], rows: List[List[Any]]) -> str:
    """Render a structured table into GitHub-Flavored Markdown."""
    if not headers and not rows:
        return ""
    cols = headers or [f"col_{i + 1}" for i in range(max((len(r) for r in rows), default=0))]
    esc_cell = lambda v: str("" if v is None else v).replace("|", "\\|").replace("\n", " ").strip()
    lines = [
        "| " + " | ".join(esc_cell(h) for h in cols) + " |",
        "| " + " | ".join("---" for _ in cols) + " |",
    ]
    for r in rows:
        padded = list(r) + [""] * max(0, len(cols) - len(r))
        lines.append("| " + " | ".join(esc_cell(c) for c in padded[: len(cols)]) + " |")
    return "\n".join(lines)


def table_to_csv(table: ExtractedTable | Dict[str, Any]) -> str:
    """Serialize an ExtractedTable or dict representation to RFC-4180 CSV."""
    data = table.to_dict() if hasattr(table, "to_dict") else table
    buf = io.StringIO()
    writer = csv.writer(buf)
    headers = data.get("headers") or []
    if headers:
        writer.writerow(headers)
    for row in data.get("rows") or []:
        writer.writerow(["" if v is None else v for v in row])
    return buf.getvalue()


def to_markdown(ir: DocumentIR | Dict[str, Any]) -> str:
    """Reconstruct clean, frontmatter-annotated Markdown from a DocumentIR."""
    data = ir.to_dict() if hasattr(ir, "to_dict") else ir
    prov = data.get("provenance", {})
    analytics = data.get("analytics", {})
    clf = analytics.get("classification", {})
    quality = data.get("quality", {})

    lines: List[str] = [
        "---",
        f"file: {prov.get('file_name', 'document')}",
        f"sha256: {prov.get('sha256', '')}",
        f"domain: {clf.get('predicted_domain', 'general_document')}",
        f"fidelity_score: {quality.get('overall_fidelity', 0.0)}",
        f"fidelity_grade: {quality.get('grade', 'C')}",
        "---",
        "",
    ]

    blocks = data.get("blocks") or []
    tables = data.get("tables") or []
    table_idx = 0

    if blocks:
        for blk in blocks:
            btype = blk.get("block_type", "paragraph")
            text = (blk.get("text") or "").strip()
            if not text or btype in {"header", "footer"}:
                continue
            if btype == "title":
                lines.append(f"# {text}")
                lines.append("")
            elif btype == "heading":
                lvl = min(6, max(1, int(blk.get("level") or 2)))
                lines.append(f"{'#' * lvl} {text}")
                lines.append("")
            elif btype == "list_item":
                cleaned_item = text if text.startswith(("-", "*", "+")) else f"- {text}"
                lines.append(cleaned_item)
            elif btype == "code":
                lines.append("```")
                lines.append(text)
                lines.append("```")
                lines.append("")
            elif btype == "table":
                if table_idx < len(tables):
                    tbl = tables[table_idx]
                    lines.append(table_to_markdown(tbl.get("headers", []), tbl.get("rows", [])))
                    table_idx += 1
                else:
                    lines.append(text)
                lines.append("")
            else:
                lines.append(text)
                lines.append("")
    else:
        cleaned_text = (data.get("cleaned_text") or "").strip()
        if cleaned_text:
            lines.append(cleaned_text)
            lines.append("")

    # Append any standalone tables not already rendered inline
    while table_idx < len(tables):
        tbl = tables[table_idx]
        title = tbl.get("title") or tbl.get("sheet_name") or tbl.get("table_id")
        lines.append(f"### Table: {title}")
        lines.append("")
        lines.append(table_to_markdown(tbl.get("headers", []), tbl.get("rows", [])))
        lines.append("")
        table_idx += 1

    return "\n".join(lines).strip() + "\n"


def to_jsonl_chunks(ir: DocumentIR | Dict[str, Any]) -> str:
    """Export semantic RAG chunks as newline-delimited JSON (JSONL)."""
    data = ir.to_dict() if hasattr(ir, "to_dict") else ir
    prov = data.get("provenance", {})
    chunks = data.get("chunks") or []
    lines = []
    for chk in chunks:
        record = {
            **chk,
            "source_file": prov.get("file_name"),
            "source_sha256": prov.get("sha256"),
        }
        lines.append(json.dumps(record, ensure_ascii=False))
    return "\n".join(lines) + ("\n" if lines else "")


def to_json(payload: Any, *, indent: int = 2) -> str:
    """Serialize any DocuStruct output cleanly to JSON."""
    return json.dumps(payload, indent=indent, ensure_ascii=False, default=str)
