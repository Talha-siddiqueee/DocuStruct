"""Structure-preserving DOCX extractor with OOXML fallback and table profiling."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List

from extractors.file_handler import FileHandler
from processing.table_profiler import profile_table


_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_CP_NS = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
_DC_NS = "http://purl.org/dc/elements/1.1/"
_DCTERMS_NS = "http://purl.org/dc/terms/"


class DOCXExtractor:
    """Extracts paragraphs, heading hierarchy, reading-order blocks, headers/footers, and profiled tables."""

    def __init__(self, file_path):
        self.file_path = Path(file_path)
        self.file_handler = FileHandler(file_path)

    @staticmethod
    def _infer_heading_level(style_name: str) -> tuple[str, int | None]:
        low = (style_name or "").strip().lower()
        if low == "title":
            return "title", 0
        if low == "subtitle":
            return "heading", 1
        match = re.search(r"heading\s*(\d+)", low)
        if match:
            return "heading", min(6, max(1, int(match.group(1))))
        if "list" in low or "bullet" in low:
            return "list_item", None
        return "paragraph", None

    def _extract_via_python_docx(self) -> Dict[str, Any]:
        from docx import Document  # type: ignore
        from docx.oxml.table import CT_Tbl  # type: ignore
        from docx.oxml.text.paragraph import CT_P  # type: ignore
        from docx.table import Table  # type: ignore
        from docx.text.paragraph import Paragraph  # type: ignore

        document = Document(self.file_path)
        props = document.core_properties
        metadata = {
            "title": getattr(props, "title", None) or None,
            "author": getattr(props, "author", None) or None,
            "subject": getattr(props, "subject", None) or None,
            "created": props.created.isoformat() if getattr(props, "created", None) else None,
            "modified": props.modified.isoformat() if getattr(props, "modified", None) else None,
        }
        metadata = {k: v for k, v in metadata.items() if v}

        paragraphs: List[Dict[str, Any]] = []
        tables: List[Dict[str, Any]] = []
        profiled_tables: List[Dict[str, Any]] = []
        ordered_blocks: List[Dict[str, Any]] = []

        table_index = 0
        for child in document.element.body.iterchildren():
            if isinstance(child, CT_P):
                para = Paragraph(child, document)
                text = para.text.strip()
                if not text:
                    continue
                style_name = para.style.name if para.style else "Normal"
                btype, level = self._infer_heading_level(style_name)
                paragraphs.append({"text": text, "style": style_name})
                ordered_blocks.append(
                    {
                        "block_type": btype,
                        "level": level,
                        "style": style_name,
                        "text": text,
                    }
                )
            elif isinstance(child, CT_Tbl):
                table_index += 1
                tbl = Table(child, document)
                table_data = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
                tables.append({"table_number": table_index, "rows": table_data})
                prof = profile_table(table_data, table_id=f"docx-tbl-{table_index:03d}")
                profiled_tables.append(prof.to_dict())
                ordered_blocks.append(
                    {
                        "block_type": "table",
                        "table_number": table_index,
                        "text": "\n".join(" | ".join(r) for r in table_data),
                        "rows": table_data,
                    }
                )

        headers_footers: List[Dict[str, str]] = []
        for idx, section in enumerate(document.sections, start=1):
            for kind, hf in (("header", section.header), ("footer", section.footer)):
                txt = "\n".join(p.text.strip() for p in hf.paragraphs if p.text.strip())
                if txt:
                    headers_footers.append({"section": str(idx), "kind": kind, "text": txt})

        return {
            "file_name": self.file_handler.get_file_name(),
            "total_paragraphs": len(paragraphs),
            "total_tables": len(tables),
            "paragraphs": paragraphs,
            "tables": tables,
            "profiled_tables": profiled_tables,
            "ordered_blocks": ordered_blocks,
            "headers_footers": headers_footers,
            "metadata": metadata,
        }

    def _extract_via_ooxml_fallback(self) -> Dict[str, Any]:
        """Pure-stdlib OOXML ZIP+XML reader when lxml/python-docx C-extensions are unavailable."""
        with zipfile.ZipFile(self.file_path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
            styles_map: Dict[str, str] = {}
            if "word/styles.xml" in zf.namelist():
                styles_root = ET.fromstring(zf.read("word/styles.xml"))
                for st in styles_root.findall(f"{{{_W_NS}}}style"):
                    sid = st.attrib.get(f"{{{_W_NS}}}styleId")
                    nm_el = st.find(f"{{{_W_NS}}}name")
                    if sid and nm_el is not None:
                        styles_map[sid] = nm_el.attrib.get(f"{{{_W_NS}}}val", sid)

            metadata: Dict[str, Any] = {}
            if "docProps/core.xml" in zf.namelist():
                core_root = ET.fromstring(zf.read("docProps/core.xml"))
                for tag, key in (
                    (f"{{{_DC_NS}}}title", "title"),
                    (f"{{{_DC_NS}}}creator", "author"),
                    (f"{{{_DC_NS}}}subject", "subject"),
                    (f"{{{_DCTERMS_NS}}}created", "created"),
                    (f"{{{_DCTERMS_NS}}}modified", "modified"),
                ):
                    el = core_root.find(tag)
                    if el is not None and el.text:
                        metadata[key] = el.text.strip()

        root = ET.fromstring(xml_bytes)
        body = root.find(f"{{{_W_NS}}}body")
        paragraphs: List[Dict[str, Any]] = []
        tables: List[Dict[str, Any]] = []
        profiled_tables: List[Dict[str, Any]] = []
        ordered_blocks: List[Dict[str, Any]] = []

        if body is not None:
            table_index = 0
            for child in list(body):
                tag = child.tag.split("}")[-1]
                if tag == "p":
                    texts = [t.text for t in child.iter(f"{{{_W_NS}}}t") if t.text]
                    text = "".join(texts).strip()
                    if not text:
                        continue
                    pstyle_el = child.find(f".//{{{_W_NS}}}pStyle")
                    sid = pstyle_el.attrib.get(f"{{{_W_NS}}}val", "Normal") if pstyle_el is not None else "Normal"
                    style_name = styles_map.get(sid, sid)
                    btype, level = self._infer_heading_level(style_name)
                    paragraphs.append({"text": text, "style": style_name})
                    ordered_blocks.append(
                        {"block_type": btype, "level": level, "style": style_name, "text": text}
                    )
                elif tag == "tbl":
                    table_index += 1
                    table_data: List[List[str]] = []
                    for tr in child.findall(f"{{{_W_NS}}}tr"):
                        row_cells: List[str] = []
                        for tc in tr.findall(f"{{{_W_NS}}}tc"):
                            cell_parts = []
                            for p in tc.findall(f"{{{_W_NS}}}p"):
                                pt = "".join(t.text for t in p.iter(f"{{{_W_NS}}}t") if t.text).strip()
                                if pt:
                                    cell_parts.append(pt)
                            row_cells.append("\n".join(cell_parts).strip())
                        table_data.append(row_cells)
                    tables.append({"table_number": table_index, "rows": table_data})
                    prof = profile_table(table_data, table_id=f"docx-tbl-{table_index:03d}")
                    profiled_tables.append(prof.to_dict())
                    ordered_blocks.append(
                        {
                            "block_type": "table",
                            "table_number": table_index,
                            "text": "\n".join(" | ".join(r) for r in table_data),
                            "rows": table_data,
                        }
                    )

        return {
            "file_name": self.file_handler.get_file_name(),
            "total_paragraphs": len(paragraphs),
            "total_tables": len(tables),
            "paragraphs": paragraphs,
            "tables": tables,
            "profiled_tables": profiled_tables,
            "ordered_blocks": ordered_blocks,
            "headers_footers": [],
            "metadata": metadata,
        }

    def extract_text(self) -> Dict[str, Any]:
        """Extract structured content from a DOCX document."""
        self.file_handler.validate_files()
        if self.file_handler.get_file_extension() != ".docx":
            raise ValueError("Only DOCX files are supported.")

        try:
            try:
                return self._extract_via_python_docx()
            except ImportError:
                return self._extract_via_ooxml_fallback()
        except Exception as error:
            raise RuntimeError(f"DOCX extraction failed: {error}") from error
