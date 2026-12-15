"""Multi-encoding text, Markdown, JSON, and HTML structural extractor."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Tuple

from extractors.file_handler import FileHandler
from processing.table_profiler import profile_table


_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_LIST_ITEM_RE = re.compile(r"^(?:[-*+]\s+|\d+[.)]\s+)(.+)$")
_KV_LINE_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 _/\-]{1,40}):\s+(.+)$")
_MD_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?$")


def _split_md_row(line: str) -> List[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


class _SimpleHTMLStructureParser(HTMLParser):
    """Lightweight stdlib HTML-to-blocks parser preserving headings, paragraphs, lists, and tables."""

    def __init__(self) -> None:
        super().__init__()
        self.blocks: List[Dict[str, Any]] = []
        self._stack: List[str] = []
        self._buf: List[str] = []
        self._skip = False
        self._table_depth = 0
        self._table_rows: List[List[str]] = []
        self._current_row: List[str] = []
        self._in_cell = False
        self._cell_buf: List[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript"}:
            self._skip = True
            return
        if tag == "table":
            if self._table_depth == 0:
                self._flush()
                self._table_rows = []
            self._table_depth += 1
            return
        if self._table_depth > 0:
            if self._table_depth == 1:
                if tag == "tr":
                    self._current_row = []
                elif tag in {"th", "td"}:
                    self._in_cell = True
                    self._cell_buf = []
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "blockquote"}:
            self._flush()
            self._stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript"}:
            self._skip = False
            return
        if self._table_depth > 0:
            if tag in {"th", "td"} and self._table_depth == 1 and self._in_cell:
                cell_txt = " ".join("".join(self._cell_buf).split()).strip()
                self._current_row.append(cell_txt)
                self._cell_buf.clear()
                self._in_cell = False
            elif tag == "tr" and self._table_depth == 1 and self._current_row:
                self._table_rows.append(self._current_row)
                self._current_row = []
            elif tag == "table":
                self._table_depth -= 1
                if self._table_depth == 0:
                    if self._in_cell:
                        cell_txt = " ".join("".join(self._cell_buf).split()).strip()
                        self._current_row.append(cell_txt)
                        self._cell_buf.clear()
                        self._in_cell = False
                    if self._current_row:
                        self._table_rows.append(self._current_row)
                        self._current_row = []
                    if self._table_rows:
                        self.blocks.append(
                            {
                                "block_type": "table",
                                "level": None,
                                "rows": self._table_rows,
                                "text": "\n".join(" | ".join(r) for r in self._table_rows),
                            }
                        )
                    self._table_rows = []
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "blockquote"}:
            self._flush()
            if self._stack and self._stack[-1] == tag:
                self._stack.pop()

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._table_depth > 0 and self._in_cell:
            self._cell_buf.append(data)
        elif self._table_depth == 0:
            self._buf.append(data)

    def _flush(self) -> None:
        text = " ".join("".join(self._buf).split()).strip()
        self._buf.clear()
        if not text:
            return
        tag = self._stack[-1] if self._stack else "p"
        if tag.startswith("h") and len(tag) == 2 and tag[1].isdigit():
            self.blocks.append({"block_type": "heading", "level": int(tag[1]), "text": text})
        elif tag == "li":
            self.blocks.append({"block_type": "list_item", "level": None, "text": text})
        elif tag == "pre":
            self.blocks.append({"block_type": "code", "level": None, "text": text})
        else:
            self.blocks.append({"block_type": "paragraph", "level": None, "text": text})


class TXTExtractor:
    """Extracts text and semantic blocks from TXT, Markdown, JSON, and HTML documents."""

    SUPPORTED_EXTENSIONS = {".txt", ".md", ".json", ".html", ".htm"}

    def __init__(self, file_path):
        self.file_path = Path(file_path)
        self.file_handler = FileHandler(file_path)

    @staticmethod
    def _decode_with_fallback(raw_bytes: bytes) -> Tuple[str, str]:
        if raw_bytes.startswith(b"\xef\xbb\xbf"):
            return raw_bytes.decode("utf-8-sig"), "utf-8-sig"
        if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
            return raw_bytes.decode("utf-16"), "utf-16"
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                return raw_bytes.decode(enc), enc
            except UnicodeDecodeError:
                continue
        raise ValueError("Unable to decode text file with supported encodings.")

    @staticmethod
    def _parse_text_blocks(content: str, ext: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
        if ext in {".html", ".htm"}:
            parser = _SimpleHTMLStructureParser()
            parser.feed(content)
            parser._flush()
            return parser.blocks, []

        if ext == ".json":
            try:
                parsed = json.loads(content)
                pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
                return [{"block_type": "code", "level": None, "text": pretty}], []
            except json.JSONDecodeError:
                pass

        blocks: List[Dict[str, Any]] = []
        key_values: List[Dict[str, str]] = []
        in_code = False
        code_buf: List[str] = []
        para_buf: List[str] = []

        def flush_para() -> None:
            if para_buf:
                text = "\n".join(para_buf).strip()
                if text:
                    blocks.append({"block_type": "paragraph", "level": None, "text": text})
                para_buf.clear()

        raw_lines = content.splitlines()
        i = 0
        while i < len(raw_lines):
            line = raw_lines[i]
            stripped = line.strip()

            if stripped.startswith("```"):
                flush_para()
                if in_code:
                    blocks.append({"block_type": "code", "level": None, "text": "\n".join(code_buf)})
                    code_buf.clear()
                    in_code = False
                else:
                    in_code = True
                i += 1
                continue

            if in_code:
                code_buf.append(line)
                i += 1
                continue

            if not stripped:
                flush_para()
                i += 1
                continue

            # Markdown / pipe table
            if (
                "|" in stripped
                and i + 1 < len(raw_lines)
                and _MD_TABLE_SEP_RE.match(raw_lines[i + 1].strip())
            ):
                flush_para()
                table_rows: List[List[str]] = [_split_md_row(stripped)]
                j = i + 2
                while j < len(raw_lines):
                    row_s = raw_lines[j].strip()
                    if not row_s or "|" not in row_s:
                        break
                    table_rows.append(_split_md_row(row_s))
                    j += 1
                blocks.append(
                    {
                        "block_type": "table",
                        "level": None,
                        "rows": table_rows,
                        "text": "\n".join(" | ".join(r) for r in table_rows),
                    }
                )
                i = j
                continue

            # Markdown heading
            m_head = _MD_HEADING_RE.match(stripped)
            if m_head:
                flush_para()
                blocks.append(
                    {"block_type": "heading", "level": len(m_head.group(1)), "text": m_head.group(2).strip()}
                )
                i += 1
                continue

            # Setext underline heading
            if i + 1 < len(raw_lines) and re.match(r"^(?:={3,}|-{3,})$", raw_lines[i + 1].strip()):
                flush_para()
                lvl = 1 if raw_lines[i + 1].strip().startswith("=") else 2
                blocks.append({"block_type": "heading", "level": lvl, "text": stripped})
                i += 2
                continue

            # List item
            if _LIST_ITEM_RE.match(stripped):
                flush_para()
                blocks.append({"block_type": "list_item", "level": None, "text": stripped})
                i += 1
                continue

            # Key-value line
            m_kv = _KV_LINE_RE.match(stripped)
            if m_kv:
                key_values.append({"key": m_kv.group(1).strip(), "value": m_kv.group(2).strip()})

            # All-caps short standalone line looks like a section header in plain text
            if (
                ext == ".txt"
                and stripped.isupper()
                and 3 <= len(stripped) <= 64
                and any(c.isalpha() for c in stripped)
                and ":" not in stripped
            ):
                flush_para()
                blocks.append({"block_type": "heading", "level": 1, "text": stripped})
                i += 1
                continue

            para_buf.append(stripped)
            i += 1

        flush_para()
        if code_buf:
            blocks.append({"block_type": "code", "level": None, "text": "\n".join(code_buf)})
        return blocks, key_values

    def extract_text(self) -> Dict[str, Any]:
        """Read and structurally parse text-based document formats."""
        self.file_handler.validate_files()
        ext = self.file_handler.get_file_extension()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported text format: {ext}")

        try:
            raw_bytes = self.file_path.read_bytes()
            content, encoding = self._decode_with_fallback(raw_bytes)
            blocks, key_values = self._parse_text_blocks(content, ext)

            profiled_tables: List[Dict[str, Any]] = []
            tbl_idx = 0
            for blk in blocks:
                if blk.get("block_type") == "table" and blk.get("rows"):
                    tbl_idx += 1
                    blk["table_number"] = tbl_idx
                    prof = profile_table(blk["rows"], table_id=f"txt-tbl-{tbl_idx:03d}")
                    profiled_tables.append(prof.to_dict())

            if ext in {".html", ".htm"}:
                plain_content = "\n\n".join(b["text"] for b in blocks)
            else:
                plain_content = content

            lines = [line.strip() for line in plain_content.splitlines() if line.strip()]
            paragraphs = [p.strip() for p in re.split(r"\n\s*\n", plain_content) if p.strip()]
            words = plain_content.split()

            return {
                "file_name": self.file_handler.get_file_name(),
                "detected_encoding": encoding,
                "total_characters": len(plain_content),
                "total_words": len(words),
                "total_lines": len(lines),
                "total_paragraphs": len(paragraphs),
                "total_tables": len(profiled_tables),
                "content": plain_content,
                "lines": lines,
                "paragraphs": paragraphs,
                "blocks": blocks,
                "profiled_tables": profiled_tables,
                "key_values": key_values,
            }

        except ValueError:
            raise
        except OSError as error:
            raise RuntimeError(f"TXT extraction failed: {error}") from error
