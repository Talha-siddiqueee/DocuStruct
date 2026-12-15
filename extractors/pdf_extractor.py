"""Layout-aware PDF extractor with XY-cut reading order, table extraction, and hybrid OCR."""

from __future__ import annotations

import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pymupdf

from core.runtime import find_tesseract_executable
from extractors.file_handler import FileHandler
from extractors.image_extractor import ImageExtractor
from processing.table_profiler import profile_table


_LIST_PREFIX_RE = re.compile(r"^(?:[•\-\*\u2022\u25e6]|\d+[.)]|\([a-zA-Z0-9]+\))\s+")


class PDFExtractor:
    """Extracts text, typographic hierarchy, reading order, tables, and hybrid OCR from PDFs."""

    def __init__(self, file_path, *, enable_ocr_fallback: bool = True, ocr_dpi: int = 220):
        self.file_path = Path(file_path)
        self.file_handler = FileHandler(file_path)
        self.enable_ocr_fallback = enable_ocr_fallback
        self.ocr_dpi = ocr_dpi

    @staticmethod
    def _sort_blocks_reading_order(blocks: List[Dict[str, Any]], page_width: float) -> Tuple[List[Dict[str, Any]], int]:
        """Reconstruct single- or multi-column reading order using vertical gutter analysis."""
        if len(blocks) <= 1 or page_width <= 0:
            return sorted(blocks, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1))), 1

        mid_x = page_width * 0.5
        gutter_tol = page_width * 0.06
        spanning: List[Dict[str, Any]] = []
        left_col: List[Dict[str, Any]] = []
        right_col: List[Dict[str, Any]] = []

        for blk in blocks:
            x0, _, x1, _ = blk["bbox"]
            width = x1 - x0
            if width > page_width * 0.58 or (x0 < mid_x - gutter_tol and x1 > mid_x + gutter_tol):
                spanning.append(blk)
            elif x1 <= mid_x + gutter_tol:
                left_col.append(blk)
            else:
                right_col.append(blk)

        is_two_column = len(left_col) >= 2 and len(right_col) >= 2
        if not is_two_column:
            return sorted(blocks, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1))), 1

        # Partition spanning blocks into above-columns (e.g. title/abstract) and below-columns
        min_col_y = min(b["bbox"][1] for b in left_col + right_col)
        max_col_y = max(b["bbox"][3] for b in left_col + right_col)
        top_span = sorted([b for b in spanning if b["bbox"][1] <= min_col_y + 10], key=lambda b: (b["bbox"][1], b["bbox"][0]))
        mid_span = sorted([b for b in spanning if min_col_y + 10 < b["bbox"][1] < max_col_y - 10], key=lambda b: (b["bbox"][1], b["bbox"][0]))
        bot_span = sorted([b for b in spanning if b["bbox"][1] >= max_col_y - 10], key=lambda b: (b["bbox"][1], b["bbox"][0]))

        left_sorted = sorted(left_col, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))
        right_sorted = sorted(right_col, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))

        ordered = top_span + left_sorted + right_sorted + mid_span + bot_span
        return ordered, 2

    @staticmethod
    def _extract_raw_page_blocks(page) -> List[Dict[str, Any]]:
        page_dict = page.get_text("dict")
        raw_blocks: List[Dict[str, Any]] = []

        for block in page_dict.get("blocks", []):
            if block.get("type", 0) != 0:
                continue
            lines_out: List[str] = []
            font_sizes: Counter = Counter()
            font_names: Counter = Counter()
            bold_chars = 0
            italic_chars = 0
            mono_chars = 0
            vertical_chars = 0
            total_chars = 0

            for line in block.get("lines", []):
                dx, dy = line.get("dir", (1.0, 0.0))
                line_is_vertical = abs(float(dy)) > abs(float(dx))
                span_parts: List[str] = []
                for span in line.get("spans", []):
                    stext = span.get("text", "")
                    if not stext:
                        continue
                    span_parts.append(stext)
                    n = len(stext.strip())
                    if n == 0:
                        continue
                    total_chars += n
                    if line_is_vertical:
                        vertical_chars += n
                    sz = round(float(span.get("size", 11.0)), 1)
                    fname = str(span.get("font", ""))
                    flags = int(span.get("flags", 0))
                    font_sizes[sz] += n
                    font_names[fname] += n
                    if (flags & 16) or "bold" in fname.lower():
                        bold_chars += n
                    if (flags & 2) or "italic" in fname.lower() or "oblique" in fname.lower():
                        italic_chars += n
                    if (flags & 8) or any(m in fname.lower() for m in ("mono", "courier", "consolas", "menlo")):
                        mono_chars += n

                joined = "".join(span_parts).strip()
                if joined:
                    lines_out.append(joined)

            text = "\n".join(lines_out).strip()
            if not text:
                continue

            dom_size = font_sizes.most_common(1)[0][0] if font_sizes else 11.0
            dom_font = font_names.most_common(1)[0][0] if font_names else ""
            raw_blocks.append(
                {
                    "text": text,
                    "bbox": [round(float(v), 2) for v in block.get("bbox", (0, 0, 0, 0))],
                    "font_size": dom_size,
                    "font_family": dom_font,
                    "is_bold": bold_chars > total_chars * 0.6 if total_chars else False,
                    "is_italic": italic_chars > total_chars * 0.6 if total_chars else False,
                    "is_mono": mono_chars > total_chars * 0.6 if total_chars else False,
                    "is_vertical": vertical_chars > total_chars * 0.5 if total_chars else False,
                    "char_count": total_chars,
                }
            )
        return raw_blocks

    @staticmethod
    def _classify_blocks_across_document(pages_blocks: List[Tuple[float, List[Dict[str, Any]]]]) -> None:
        """Infer typographic roles (title/heading/list/code/header/footer/paragraph) across all pages."""
        size_hist: Counter = Counter()
        for _, blks in pages_blocks:
            for b in blks:
                if not b.get("is_vertical"):
                    size_hist[b["font_size"]] += max(1, b["char_count"])

        body_size = size_hist.most_common(1)[0][0] if size_hist else 11.0

        # Merge consecutive multi-line title blocks on page 0 sharing the largest title font size
        if pages_blocks:
            _, p0_blks = pages_blocks[0]
            title_candidates = [
                b["font_size"]
                for b in p0_blks
                if not b.get("is_vertical")
                and b["font_size"] >= body_size * 1.35
                and len(b["text"].strip()) <= 160
                and not re.match(r"^arXiv:\s*\d{4}\.\d{4,5}", b["text"].strip(), re.I)
            ]
            p0_title_size = max(title_candidates) if title_candidates else None
            if p0_title_size is not None:
                merged_p0: List[Dict[str, Any]] = []
                for blk in p0_blks:
                    if (
                        merged_p0
                        and not blk.get("is_vertical")
                        and not merged_p0[-1].get("is_vertical")
                        and blk["font_size"] == p0_title_size
                        and merged_p0[-1]["font_size"] == p0_title_size
                        and len(blk["text"].strip()) <= 140
                        and (blk["bbox"][1] - merged_p0[-1]["bbox"][3]) <= p0_title_size * 2.2
                    ):
                        prev = merged_p0[-1]
                        prev["text"] = f"{prev['text'].strip()} {blk['text'].strip()}"
                        prev["bbox"] = [
                            min(prev["bbox"][0], blk["bbox"][0]),
                            min(prev["bbox"][1], blk["bbox"][1]),
                            max(prev["bbox"][2], blk["bbox"][2]),
                            max(prev["bbox"][3], blk["bbox"][3]),
                        ]
                        prev["char_count"] += blk.get("char_count", 0)
                    else:
                        merged_p0.append(blk)
                p0_blks[:] = merged_p0
        else:
            p0_title_size = None

        # Detect repeated headers/footers on multi-page PDFs
        total_pages = len(pages_blocks)
        repeated_hf: set[str] = set()
        if total_pages >= 3:
            band_counts: Counter = Counter()
            for page_h, blks in pages_blocks:
                seen_on_page: set[str] = set()
                for b in blks:
                    y0, y1 = b["bbox"][1], b["bbox"][3]
                    in_band = (y0 <= page_h * 0.11) or (y1 >= page_h * 0.89)
                    if in_band and len(b["text"]) <= 120:
                        norm = re.sub(r"\d+", "#", b["text"].strip().lower())
                        seen_on_page.add(norm)
                for norm in seen_on_page:
                    band_counts[norm] += 1
            threshold = max(2, int(total_pages * 0.5))
            repeated_hf = {txt for txt, cnt in band_counts.items() if cnt >= threshold}

        # Collect candidate section heading font sizes consistently across all pages
        section_heading_sizes = sorted(
            {
                b["font_size"]
                for _, blks in pages_blocks
                for b in blks
                if not b.get("is_vertical")
                and b["font_size"] >= body_size * 1.12
                and (p0_title_size is None or b["font_size"] < p0_title_size)
                and len(b["text"]) <= 140
            },
            reverse=True,
        )

        for page_idx, (page_h, blks) in enumerate(pages_blocks):
            for b in blks:
                text = b["text"].strip()
                norm = re.sub(r"\d+", "#", text.lower())
                y0, y1 = b["bbox"][1], b["bbox"][3]

                # Rotated/vertical margin watermarks (e.g., arXiv stamps) should not become titles/headings
                if b.get("is_vertical"):
                    b["block_type"] = "header"
                    b["level"] = None
                    continue

                if repeated_hf and norm in repeated_hf and ((y0 <= page_h * 0.11) or (y1 >= page_h * 0.89)):
                    b["block_type"] = "header" if y0 <= page_h * 0.11 else "footer"
                    b["level"] = None
                    continue

                is_short = len(text) <= 140 and text.count("\n") <= 2
                if b["is_mono"] and len(text.splitlines()) >= 2:
                    b["block_type"] = "code"
                    b["level"] = None
                elif _LIST_PREFIX_RE.match(text):
                    b["block_type"] = "list_item"
                    b["level"] = None
                elif page_idx == 0 and p0_title_size is not None and b["font_size"] == p0_title_size and is_short:
                    b["text"] = re.sub(r"\s*\n+\s*", " ", text)
                    b["block_type"] = "title"
                    b["level"] = 0
                elif (
                    is_short
                    and b["font_size"] >= body_size * 1.12
                    and (
                        b["font_size"] >= body_size * 1.18
                        or b["is_bold"]
                        or re.match(r"^(?:\d+(?:\.\d+)*\b|abstract\b|introduction\b|conclusion\b|references\b|appendix\b)", text, re.I)
                    )
                ):
                    b["text"] = re.sub(r"\s*\n+\s*", " ", text)
                    rank = section_heading_sizes.index(b["font_size"]) if b["font_size"] in section_heading_sizes else 0
                    b["block_type"] = "heading"
                    b["level"] = min(4, rank + 1)
                elif is_short and b["is_bold"] and len(text) <= 85 and not text.endswith("."):
                    b["text"] = re.sub(r"\s*\n+\s*", " ", text)
                    b["block_type"] = "heading"
                    b["level"] = min(4, len(section_heading_sizes) + 1)
                elif b["font_size"] <= body_size * 0.84 and re.match(r"^(?:fig(?:ure)?|table)\s+\d+", text, re.I):
                    b["block_type"] = "caption"
                    b["level"] = None
                else:
                    b["block_type"] = "paragraph"
                    b["level"] = None

    def _ocr_page_fallback(self, page, page_number: int) -> Tuple[str, float, List[Dict[str, Any]]]:
        """Render a scanned PDF page to PNG and extract text via ImageExtractor."""
        if not self.enable_ocr_fallback or not find_tesseract_executable():
            return "", 0.0, []
        pix = page.get_pixmap(dpi=self.ocr_dpi)
        with tempfile.TemporaryDirectory() as tmp_dir:
            img_path = Path(tmp_dir) / f"page_{page_number}.png"
            pix.save(str(img_path))
            ocr_res = ImageExtractor(img_path).extract_text()
        lines = [
            {
                "text": ln["text"],
                "bbox": ln["bbox"],
                "font_size": 11.0,
                "font_family": "OCR",
                "is_bold": False,
                "is_italic": False,
                "is_mono": False,
                "char_count": len(ln["text"]),
                "block_type": "ocr_line",
                "level": None,
                "confidence": ln["confidence"],
            }
            for ln in ocr_res.get("lines", [])
        ]
        return ocr_res.get("extracted_text", ""), float(ocr_res.get("average_confidence", 0.0)), lines

    def extract_text(self) -> Dict[str, Any]:
        """Extract structured pages, layout blocks, tables, TOC, and OCR fallback from PDF."""
        self.file_handler.validate_files()
        if self.file_handler.get_file_extension() != ".pdf":
            raise ValueError("Only PDF files are supported.")

        document = None
        try:
            document = pymupdf.open(self.file_path)
            raw_meta = dict(document.metadata or {})
            toc = [
                {"level": item[0], "title": item[1], "page": item[2]}
                for item in (document.get_toc() or [])
            ]

            pages_raw_blocks: List[Tuple[float, List[Dict[str, Any]]]] = []
            page_records: List[Dict[str, Any]] = []
            all_tables: List[Dict[str, Any]] = []
            table_counter = 0

            for page_number, page in enumerate(document, start=1):
                rect = page.rect
                raw_blocks = self._extract_raw_page_blocks(page)
                ordered_blocks, col_count = self._sort_blocks_reading_order(raw_blocks, float(rect.width))
                page_text = "\n\n".join(b["text"] for b in ordered_blocks).strip()

                ocr_used = False
                ocr_confidence = None
                if len(page_text) < 25 and page.get_images(full=True):
                    ocr_text, ocr_conf, ocr_blocks = self._ocr_page_fallback(page, page_number)
                    if ocr_text:
                        page_text = ocr_text
                        ordered_blocks = ocr_blocks
                        ocr_used = True
                        ocr_confidence = ocr_conf

                # Extract tables on this page via PyMuPDF's table finder (requires numpy)
                page_tables: List[Dict[str, Any]] = []
                if hasattr(page, "find_tables"):
                    try:
                        import numpy as _np  # noqa: F401
                        finder = page.find_tables()
                        for tbl in getattr(finder, "tables", []):
                            rows = tbl.extract()
                            if rows and len(rows) >= 2:
                                table_counter += 1
                                profiled = profile_table(
                                    rows,
                                    table_id=f"pdf-tbl-{table_counter:03d}",
                                    page=page_number,
                                )
                                t_dict = profiled.to_dict()
                                page_tables.append(t_dict)
                                all_tables.append(t_dict)
                    except Exception:  # noqa: BLE001
                        pass

                pages_raw_blocks.append((float(rect.height), ordered_blocks))
                page_records.append(
                    {
                        "page_number": page_number,
                        "width": round(float(rect.width), 2),
                        "height": round(float(rect.height), 2),
                        "column_count": col_count,
                        "text": page_text,
                        "character_count": len(page_text),
                        "ocr_used": ocr_used,
                        "ocr_confidence": ocr_confidence,
                        "tables": page_tables,
                        "blocks": ordered_blocks,
                    }
                )

            # Annotate typographic roles across the full document
            self._classify_blocks_across_document(pages_raw_blocks)

            return {
                "file_name": self.file_handler.get_file_name(),
                "total_pages": len(page_records),
                "metadata": {k: v for k, v in raw_meta.items() if v},
                "toc": toc,
                "total_tables": len(all_tables),
                "tables": all_tables,
                "pages": page_records,
            }

        except Exception as error:
            raise RuntimeError(f"PDF extraction failed: {error}") from error
        finally:
            if document is not None:
                document.close()
