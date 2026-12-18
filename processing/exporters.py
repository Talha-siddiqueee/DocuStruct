"""Downstream format exporters (Markdown, JSONL RAG chunks, CSV tables, SQL, JSON)."""

from __future__ import annotations

import csv
import io
import json
import math
import re
from typing import Any, Dict, List, Optional

from core.schema import DocumentIR, ExtractedTable


_SQL_RESERVED = frozenset(
    {
        "select", "from", "where", "insert", "update", "delete", "create", "table",
        "drop", "alter", "index", "group", "order", "by", "having", "join", "on",
        "as", "and", "or", "not", "null", "true", "false", "primary", "key",
        "values", "into", "set", "default", "check", "unique", "user", "date", "time",
    }
)
_SUPPORTED_DIALECTS = ("sqlite", "postgresql", "mysql")


def _sanitize_sql_identifier(raw: str, fallback: str = "col", seen: Optional[set[str]] = None) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", (raw or "").strip().lower()).strip("_")
    if not cleaned:
        cleaned = fallback
    if cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    if cleaned in _SQL_RESERVED:
        cleaned = f"{cleaned}_col"
    if seen is not None:
        base = cleaned
        idx = 2
        while cleaned in seen:
            cleaned = f"{base}_{idx}"
            idx += 1
        seen.add(cleaned)
    return cleaned


def _quote_sql_ident(name: str, dialect: str) -> str:
    if dialect == "mysql":
        return f"`{name.replace('`', '``')}`"
    return f'"{name.replace(chr(34), chr(34) * 2)}"'


def _map_sql_type(semantic_type: str, dialect: str) -> str:
    st = (semantic_type or "text").lower()
    if st == "integer":
        return "BIGINT" if dialect in {"postgresql", "mysql"} else "INTEGER"
    if st in {"float", "currency", "percentage"}:
        if dialect == "postgresql":
            return "DOUBLE PRECISION"
        if dialect == "mysql":
            return "DOUBLE"
        return "REAL"
    if st == "boolean":
        return "BOOLEAN" if dialect in {"postgresql", "mysql"} else "INTEGER"
    if st == "date":
        return "DATE" if dialect in {"postgresql", "mysql"} else "TEXT"
    return "TEXT"


def _sql_literal(val: Any, semantic_type: str, dialect: str) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return "NULL"

    st = (semantic_type or "text").lower()
    if isinstance(val, str):
        s = val.strip()
        if s == "":
            return "NULL"
    else:
        s = str(val)

    if st == "boolean":
        low = s.lower()
        if isinstance(val, bool):
            truthy = val
        elif low in {"true", "yes", "y", "1"}:
            truthy = True
        elif low in {"false", "no", "n", "0"}:
            truthy = False
        else:
            truthy = None
        if truthy is not None:
            if dialect == "sqlite":
                return "1" if truthy else "0"
            return "TRUE" if truthy else "FALSE"

    if st in {"integer", "float", "currency", "percentage"}:
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if st == "integer" and float(val).is_integer():
                return str(int(val))
            return str(val)
        num_s = s.replace(",", "")
        num_s = re.sub(r"^[\$\€\£\₹\¥]\s*", "", num_s)
        num_s = re.sub(r"\s*(?:USD|EUR|GBP|INR|JPY|CAD|AUD|%)$", "", num_s, flags=re.I)
        try:
            fval = float(num_s)
            if st == "integer" and fval.is_integer():
                return str(int(fval))
            return str(fval)
        except ValueError:
            pass

    escaped = s.replace("\x00", "").replace("'", "''")
    return f"'{escaped}'"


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


def table_to_sql(
    table: ExtractedTable | Dict[str, Any],
    *,
    table_name: Optional[str] = None,
    dialect: str = "sqlite",
    include_drop: bool = False,
) -> str:
    """Convert an ExtractedTable into executable CREATE TABLE and INSERT SQL statements."""
    d = dialect.lower().strip()
    if d not in _SUPPORTED_DIALECTS:
        raise ValueError(f"Unsupported SQL dialect '{dialect}'. Choose from: {', '.join(_SUPPORTED_DIALECTS)}.")

    data = table.to_dict() if hasattr(table, "to_dict") else table
    raw_name = table_name or data.get("sheet_name") or data.get("title") or data.get("table_id") or "extracted_table"
    tbl_ident = _sanitize_sql_identifier(str(raw_name), fallback="extracted_table")
    q_tbl = _quote_sql_ident(tbl_ident, d)

    headers = list(data.get("headers") or [])
    rows = list(data.get("rows") or [])
    col_types_raw = data.get("column_types") or {}

    width = max(len(headers), max((len(r) for r in rows), default=0))
    if width == 0:
        return f"-- Table {tbl_ident} contains no columns.\n"

    seen_cols: set[str] = set()
    col_defs: List[str] = []
    col_idents: List[str] = []
    col_sem_types: List[str] = []

    for idx in range(width):
        raw_h = headers[idx] if idx < len(headers) else f"col_{idx + 1}"
        c_ident = _sanitize_sql_identifier(str(raw_h), fallback=f"col_{idx + 1}", seen=seen_cols)
        sem_type = str(col_types_raw.get(str(raw_h), "text"))
        sql_type = _map_sql_type(sem_type, d)
        col_idents.append(_quote_sql_ident(c_ident, d))
        col_sem_types.append(sem_type)
        col_defs.append(f"  {_quote_sql_ident(c_ident, d)} {sql_type}")

    lines: List[str] = []
    if include_drop:
        lines.append(f"DROP TABLE IF EXISTS {q_tbl};")
    lines.append(f"CREATE TABLE IF NOT EXISTS {q_tbl} (")
    lines.append(",\n".join(col_defs))
    lines.append(");")

    if rows:
        cols_csv = ", ".join(col_idents)
        # Emit batched INSERTs (100 rows per statement) for compact, fast SQL files
        batch_size = 100
        for start in range(0, len(rows), batch_size):
            batch = rows[start : start + batch_size]
            tuples_sql: List[str] = []
            for row in batch:
                vals = [
                    _sql_literal(row[i] if i < len(row) else None, col_sem_types[i], d)
                    for i in range(width)
                ]
                tuples_sql.append(f"  ({', '.join(vals)})")
            lines.append(f"INSERT INTO {q_tbl} ({cols_csv}) VALUES")
            lines.append(",\n".join(tuples_sql) + ";")

    return "\n".join(lines) + "\n"


def to_sql(
    ir: DocumentIR | Dict[str, Any],
    *,
    dialect: str = "sqlite",
    table_prefix: str = "",
    include_metadata_tables: bool = True,
    include_drop: bool = False,
) -> str:
    """Convert a complete DocumentIR into an executable SQL script (tables, blocks, entities, chunks)."""
    d = dialect.lower().strip()
    if d not in _SUPPORTED_DIALECTS:
        raise ValueError(f"Unsupported SQL dialect '{dialect}'. Choose from: {', '.join(_SUPPORTED_DIALECTS)}.")

    data = ir.to_dict() if hasattr(ir, "to_dict") else ir
    prov = data.get("provenance", {})
    clf = data.get("analytics", {}).get("classification", {})
    quality = data.get("quality", {})
    tables = data.get("tables") or []
    blocks = data.get("blocks") or []
    entities = data.get("entities") or {}
    chunks = data.get("chunks") or []

    file_name = prov.get("file_name", "document")
    sha256 = prov.get("sha256", "")
    prefix_clean = _sanitize_sql_identifier(table_prefix, fallback="") if table_prefix else ""

    out: List[str] = [
        f"-- DocuStruct SQL Export ({d})",
        f"-- Source file: {file_name}",
        f"-- SHA-256: {sha256}",
        "",
        "START TRANSACTION;" if d == "mysql" else "BEGIN TRANSACTION;",
        "",
    ]

    if include_metadata_tables:
        q_docs = _quote_sql_ident(f"{prefix_clean + '_' if prefix_clean else ''}docustruct_documents", d)
        if include_drop:
            out.append(f"DROP TABLE IF EXISTS {q_docs};")
        out.extend(
            [
                f"CREATE TABLE IF NOT EXISTS {q_docs} (",
                f"  {_quote_sql_ident('sha256', d)} TEXT,",
                f"  {_quote_sql_ident('file_name', d)} TEXT,",
                f"  {_quote_sql_ident('file_extension', d)} TEXT,",
                f"  {_quote_sql_ident('document_type', d)} TEXT,",
                f"  {_quote_sql_ident('domain', d)} TEXT,",
                f"  {_quote_sql_ident('fidelity_score', d)} {_map_sql_type('float', d)},",
                f"  {_quote_sql_ident('fidelity_grade', d)} TEXT,",
                f"  {_quote_sql_ident('total_entities', d)} {_map_sql_type('integer', d)},",
                f"  {_quote_sql_ident('total_tables', d)} {_map_sql_type('integer', d)},",
                f"  {_quote_sql_ident('total_chunks', d)} {_map_sql_type('integer', d)},",
                f"  {_quote_sql_ident('ingested_at_utc', d)} TEXT",
                ");",
                f"INSERT INTO {q_docs} ({', '.join(_quote_sql_ident(c, d) for c in ('sha256', 'file_name', 'file_extension', 'document_type', 'domain', 'fidelity_score', 'fidelity_grade', 'total_entities', 'total_tables', 'total_chunks', 'ingested_at_utc'))}) VALUES (",
                f"  {_sql_literal(sha256, 'text', d)}, {_sql_literal(file_name, 'text', d)}, {_sql_literal(prov.get('file_extension'), 'text', d)}, "
                f"{_sql_literal(data.get('document_type'), 'text', d)}, {_sql_literal(clf.get('predicted_domain'), 'text', d)}, "
                f"{_sql_literal(quality.get('overall_fidelity', 0.0), 'float', d)}, {_sql_literal(quality.get('grade'), 'text', d)}, "
                f"{_sql_literal(entities.get('total_entities', 0), 'integer', d)}, {_sql_literal(len(tables), 'integer', d)}, "
                f"{_sql_literal(len(chunks), 'integer', d)}, {_sql_literal(prov.get('ingested_at_utc'), 'text', d)}",
                ");",
                "",
            ]
        )

    # Convert every extracted table into a typed SQL table
    seen_tbl_names: set[str] = set()
    for idx, tbl in enumerate(tables, start=1):
        base = tbl.get("sheet_name") or tbl.get("title") or tbl.get("table_id") or f"table_{idx}"
        if prefix_clean:
            base = f"{prefix_clean}_{base}"
        tname = _sanitize_sql_identifier(str(base), fallback=f"table_{idx}", seen=seen_tbl_names)
        out.append(table_to_sql(tbl, table_name=tname, dialect=d, include_drop=include_drop))

    if include_metadata_tables:
        # Blocks table
        q_blks = _quote_sql_ident(f"{prefix_clean + '_' if prefix_clean else ''}docustruct_blocks", d)
        if include_drop:
            out.append(f"DROP TABLE IF EXISTS {q_blks};")
        out.extend(
            [
                f"CREATE TABLE IF NOT EXISTS {q_blks} (",
                f"  {_quote_sql_ident('doc_sha256', d)} TEXT,",
                f"  {_quote_sql_ident('block_id', d)} TEXT,",
                f"  {_quote_sql_ident('reading_order', d)} {_map_sql_type('integer', d)},",
                f"  {_quote_sql_ident('block_type', d)} TEXT,",
                f"  {_quote_sql_ident('page', d)} {_map_sql_type('integer', d)},",
                f"  {_quote_sql_ident('level', d)} {_map_sql_type('integer', d)},",
                f"  {_quote_sql_ident('text', d)} TEXT",
                ");",
            ]
        )
        if blocks:
            b_cols = ", ".join(_quote_sql_ident(c, d) for c in ("doc_sha256", "block_id", "reading_order", "block_type", "page", "level", "text"))
            b_vals = [
                f"  ({_sql_literal(sha256, 'text', d)}, {_sql_literal(b.get('block_id'), 'text', d)}, "
                f"{_sql_literal(b.get('reading_order'), 'integer', d)}, {_sql_literal(b.get('block_type'), 'text', d)}, "
                f"{_sql_literal(b.get('page'), 'integer', d)}, {_sql_literal(b.get('level'), 'integer', d)}, "
                f"{_sql_literal(b.get('text'), 'text', d)})"
                for b in blocks
            ]
            out.append(f"INSERT INTO {q_blks} ({b_cols}) VALUES\n" + ",\n".join(b_vals) + ";")
        out.append("")

        # Entities table
        ent_rows: List[tuple[str, str, str]] = []
        for em in entities.get("emails", []):
            ent_rows.append(("email", em, em.lower()))
        for ph in entities.get("phone_numbers", []):
            ent_rows.append(("phone", ph, re.sub(r"\D", "", ph)))
        for dt in entities.get("dates", []):
            ent_rows.append(("date", dt.get("raw", ""), dt.get("iso_8601") or dt.get("raw", "")))
        for m in entities.get("monetary_amounts", []):
            ent_rows.append(("money", m.get("raw", ""), f"{m.get('currency', '')}:{m.get('value', '')}"))
        for pct in entities.get("percentages", []):
            ent_rows.append(("percentage", pct.get("raw", ""), str(pct.get("value", ""))))
        for u in entities.get("urls", []):
            ent_rows.append(("url", u, u))
        ids = entities.get("identifiers", {})
        for k, etype in (("dois", "doi"), ("arxiv_ids", "arxiv"), ("reference_ids", "reference_id"), ("ibans", "iban")):
            for val in ids.get(k, []):
                ent_rows.append((etype, val, val))
        for kv in entities.get("key_value_pairs", []):
            ent_rows.append((f"kv:{kv.get('key', '')}", kv.get("value", ""), kv.get("value", "")))

        q_ents = _quote_sql_ident(f"{prefix_clean + '_' if prefix_clean else ''}docustruct_entities", d)
        if include_drop:
            out.append(f"DROP TABLE IF EXISTS {q_ents};")
        out.extend(
            [
                f"CREATE TABLE IF NOT EXISTS {q_ents} (",
                f"  {_quote_sql_ident('doc_sha256', d)} TEXT,",
                f"  {_quote_sql_ident('entity_type', d)} TEXT,",
                f"  {_quote_sql_ident('raw_value', d)} TEXT,",
                f"  {_quote_sql_ident('normalized_value', d)} TEXT",
                ");",
            ]
        )
        if ent_rows:
            e_cols = ", ".join(_quote_sql_ident(c, d) for c in ("doc_sha256", "entity_type", "raw_value", "normalized_value"))
            e_vals = [
                f"  ({_sql_literal(sha256, 'text', d)}, {_sql_literal(et, 'text', d)}, {_sql_literal(rv, 'text', d)}, {_sql_literal(nv, 'text', d)})"
                for et, rv, nv in ent_rows
            ]
            out.append(f"INSERT INTO {q_ents} ({e_cols}) VALUES\n" + ",\n".join(e_vals) + ";")
        out.append("")

        # Chunks table
        q_chks = _quote_sql_ident(f"{prefix_clean + '_' if prefix_clean else ''}docustruct_chunks", d)
        if include_drop:
            out.append(f"DROP TABLE IF EXISTS {q_chks};")
        out.extend(
            [
                f"CREATE TABLE IF NOT EXISTS {q_chks} (",
                f"  {_quote_sql_ident('doc_sha256', d)} TEXT,",
                f"  {_quote_sql_ident('chunk_id', d)} TEXT,",
                f"  {_quote_sql_ident('chunk_type', d)} TEXT,",
                f"  {_quote_sql_ident('section_path', d)} TEXT,",
                f"  {_quote_sql_ident('estimated_tokens', d)} {_map_sql_type('integer', d)},",
                f"  {_quote_sql_ident('text', d)} TEXT",
                ");",
            ]
        )
        if chunks:
            c_cols = ", ".join(_quote_sql_ident(c, d) for c in ("doc_sha256", "chunk_id", "chunk_type", "section_path", "estimated_tokens", "text"))
            c_vals = [
                f"  ({_sql_literal(sha256, 'text', d)}, {_sql_literal(c.get('chunk_id'), 'text', d)}, "
                f"{_sql_literal(c.get('chunk_type'), 'text', d)}, {_sql_literal(' > '.join(c.get('section_path') or []), 'text', d)}, "
                f"{_sql_literal(c.get('estimated_tokens', 0), 'integer', d)}, {_sql_literal(c.get('text'), 'text', d)})"
                for c in chunks
            ]
            out.append(f"INSERT INTO {q_chks} ({c_cols}) VALUES\n" + ",\n".join(c_vals) + ";")
        out.append("")

    out.append("COMMIT;")
    return "\n".join(out) + "\n"
