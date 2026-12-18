"""Unified DocuStruct extraction, structural reconstruction, and scientific analytics pipeline."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from core.schema import (
    ENGINE_VERSION,
    DocumentBlock,
    DocumentIR,
    ExtractedTable,
    build_section_tree,
)
from extractors.docx_extractor import DOCXExtractor
from extractors.excel_extractor import ExcelExtractor
from extractors.file_handler import FileHandler
from extractors.image_extractor import ImageExtractor
from extractors.pdf_extractor import PDFExtractor
from extractors.text_extractor import TXTExtractor
from ml.classifier import classify_hybrid
from ml.nlp_enrichment import analyze_tone_and_modality, extract_named_entities
from processing.exporters import table_to_markdown, to_jsonl_chunks, to_markdown, to_sql
from processing.information_extractor import InformationExtractor
from processing.scientific_analyzer import ScientificAnalyzer
from processing.table_profiler import profile_table
from processing.text_cleaner import TextCleaner


class DocumentExtractor:
    """Orchestrates multi-format extraction, linguistic cleaning, IR construction, and scientific analysis."""

    EXTRACTOR_MAP = {
        ".pdf": PDFExtractor,
        ".docx": DOCXExtractor,
        ".xlsx": ExcelExtractor,
        ".xlsm": ExcelExtractor,
        ".csv": ExcelExtractor,
        ".tsv": ExcelExtractor,
        ".txt": TXTExtractor,
        ".md": TXTExtractor,
        ".json": TXTExtractor,
        ".html": TXTExtractor,
        ".htm": TXTExtractor,
        ".jpg": ImageExtractor,
        ".jpeg": ImageExtractor,
        ".png": ImageExtractor,
        ".tiff": ImageExtractor,
        ".tif": ImageExtractor,
        ".bmp": ImageExtractor,
        ".webp": ImageExtractor,
    }

    @staticmethod
    def clean_nested_data(value: Any) -> Any:
        """Recursively clean strings in extracted payloads without mutating raw data."""
        if isinstance(value, str):
            return TextCleaner(value, unwrap_wrapped_lines=False).clean()["cleaned_text"]
        if isinstance(value, list):
            return [DocumentExtractor.clean_nested_data(item) for item in value]
        if isinstance(value, dict):
            return {key: DocumentExtractor.clean_nested_data(item) for key, item in value.items()}
        return value

    @staticmethod
    def _assemble_ir_inputs(
        extension: str,
        raw_data: Dict[str, Any],
    ) -> tuple[str, List[DocumentBlock], List[ExtractedTable], Optional[float], Optional[str], Dict[str, Any]]:
        """Normalize heterogeneous extractor outputs into unified blocks, tables, and full text."""
        blocks: List[DocumentBlock] = []
        tables: List[ExtractedTable] = []
        ocr_conf: Optional[float] = None
        encoding: Optional[str] = None
        source_meta: Dict[str, Any] = {}
        order = 0

        if extension == ".pdf":
            source_meta = raw_data.get("metadata", {})
            ocr_confs: List[float] = []
            page_texts: List[str] = []

            for page in raw_data.get("pages", []):
                pno = page.get("page_number")
                if page.get("text"):
                    page_texts.append(page["text"])
                if page.get("ocr_confidence") is not None:
                    ocr_confs.append(float(page["ocr_confidence"]))
                for blk in page.get("blocks", []):
                    order += 1
                    blocks.append(
                        DocumentBlock(
                            block_id=f"blk-{order:04d}",
                            block_type=blk.get("block_type", "paragraph"),
                            text=blk.get("text", ""),
                            reading_order=order,
                            page=pno,
                            level=blk.get("level"),
                            bbox=blk.get("bbox"),
                            font_size=blk.get("font_size"),
                            font_family=blk.get("font_family"),
                            is_bold=blk.get("is_bold"),
                            is_italic=blk.get("is_italic"),
                            confidence=blk.get("confidence"),
                        )
                    )
                for tbl in page.get("tables", []):
                    tables.append(ExtractedTable(**tbl))
                    order += 1
                    blocks.append(
                        DocumentBlock(
                            block_id=f"blk-{order:04d}",
                            block_type="table",
                            text=table_to_markdown(tbl.get("headers", []), tbl.get("rows", [])),
                            reading_order=order,
                            page=pno,
                            metadata={"table_id": tbl.get("table_id")},
                        )
                    )
            if ocr_confs:
                ocr_conf = round(sum(ocr_confs) / len(ocr_confs), 2)
            full_text = "\n\n".join(page_texts)

        elif extension == ".docx":
            source_meta = raw_data.get("metadata", {})
            prof_tables = raw_data.get("profiled_tables", [])
            for pt in prof_tables:
                tables.append(ExtractedTable(**pt))
            tbl_lookup = {idx + 1: pt for idx, pt in enumerate(prof_tables)}

            for blk in raw_data.get("ordered_blocks", []):
                order += 1
                btype = blk.get("block_type", "paragraph")
                text = blk.get("text", "")
                if btype == "table":
                    tnum = blk.get("table_number")
                    if tnum in tbl_lookup:
                        pt = tbl_lookup[tnum]
                        text = table_to_markdown(pt.get("headers", []), pt.get("rows", []))
                blocks.append(
                    DocumentBlock(
                        block_id=f"blk-{order:04d}",
                        block_type=btype,
                        text=text,
                        reading_order=order,
                        level=blk.get("level"),
                        metadata={"style": blk.get("style")} if blk.get("style") else {},
                    )
                )
            full_text = "\n\n".join(b.text for b in blocks if b.block_type != "table")

        elif extension in {".xlsx", ".xlsm", ".csv", ".tsv"}:
            text_parts: List[str] = []
            for idx, sheet in enumerate(raw_data.get("sheets", []), start=1):
                sname = sheet.get("sheet_name", f"Sheet{idx}")
                prof_dict = sheet.get("table_profile")
                if prof_dict:
                    tables.append(ExtractedTable(**prof_dict))
                else:
                    prof = profile_table(sheet.get("data", []), table_id=f"sheet-{idx:03d}", sheet_name=sname)
                    prof_dict = prof.to_dict()
                    tables.append(prof)

                order += 1
                blocks.append(
                    DocumentBlock(
                        block_id=f"blk-{order:04d}",
                        block_type="heading",
                        level=1,
                        text=sname,
                        reading_order=order,
                    )
                )
                md_tbl = table_to_markdown(prof_dict.get("headers", []), prof_dict.get("rows", []))
                order += 1
                blocks.append(
                    DocumentBlock(
                        block_id=f"blk-{order:04d}",
                        block_type="table",
                        text=md_tbl,
                        reading_order=order,
                        metadata={"sheet_name": sname, "table_id": prof_dict.get("table_id")},
                    )
                )
                text_parts.append(f"{sname}\n" + "\n".join(" ".join(str(c) for c in row if c is not None) for row in sheet.get("data", [])))
            full_text = "\n\n".join(text_parts)

        elif extension in {".txt", ".md", ".json", ".html", ".htm"}:
            encoding = raw_data.get("detected_encoding")
            full_text = raw_data.get("content", "")
            prof_tables = raw_data.get("profiled_tables", [])
            for pt in prof_tables:
                tables.append(ExtractedTable(**pt))
            tbl_lookup = {idx + 1: pt for idx, pt in enumerate(prof_tables)}

            for blk in raw_data.get("blocks", []):
                order += 1
                btype = blk.get("block_type", "paragraph")
                text = blk.get("text", "")
                meta: Dict[str, Any] = {}
                if btype == "table":
                    tnum = blk.get("table_number")
                    if tnum in tbl_lookup:
                        pt = tbl_lookup[tnum]
                        text = table_to_markdown(pt.get("headers", []), pt.get("rows", []))
                        meta = {"table_id": pt.get("table_id")}
                blocks.append(
                    DocumentBlock(
                        block_id=f"blk-{order:04d}",
                        block_type=btype,
                        text=text,
                        reading_order=order,
                        level=blk.get("level"),
                        metadata=meta,
                    )
                )

        else:
            # Images
            full_text = raw_data.get("extracted_text", "")
            ocr_conf = float(raw_data.get("average_confidence", 0.0))
            source_meta = raw_data.get("preprocessing", {})
            for ln in raw_data.get("lines", []):
                order += 1
                blocks.append(
                    DocumentBlock(
                        block_id=f"blk-{order:04d}",
                        block_type="ocr_line",
                        text=ln.get("text", ""),
                        reading_order=order,
                        page=1,
                        bbox=ln.get("bbox"),
                        confidence=ln.get("confidence"),
                    )
                )

        return full_text, blocks, tables, ocr_conf, encoding, source_meta

    @staticmethod
    def extract(
        file_path,
        *,
        chunk_tokens: int = 220,
        enable_ocr_fallback: bool = True,
        enable_image_preprocessing: bool = True,
    ) -> Dict[str, Any]:
        """Run end-to-end extraction, cleaning, scientific analysis, and IR export."""
        t0 = time.perf_counter()

        file_handler = FileHandler(file_path)
        file_handler.validate_files()
        extension = file_handler.get_file_extension()

        extractor_class = DocumentExtractor.EXTRACTOR_MAP.get(extension)
        if extractor_class is None:
            raise ValueError(f"No extractor available for {extension}")

        if extractor_class is PDFExtractor:
            extractor = PDFExtractor(file_path, enable_ocr_fallback=enable_ocr_fallback)
        elif extractor_class is ImageExtractor:
            extractor = ImageExtractor(file_path, enable_preprocessing=enable_image_preprocessing)
        else:
            extractor = extractor_class(file_path)

        t_extract_start = time.perf_counter()
        if extension in {".xlsx", ".xlsm", ".csv", ".tsv"}:
            data = extractor.extract_data()
        else:
            data = extractor.extract_text()
        extract_ms = round((time.perf_counter() - t_extract_start) * 1000.0, 2)

        t_clean_start = time.perf_counter()
        cleaned_data = DocumentExtractor.clean_nested_data(data)
        full_text, blocks, tables, ocr_conf, encoding, source_meta = DocumentExtractor._assemble_ir_inputs(
            extension, data
        )
        cleaner_res = TextCleaner(full_text, unwrap_wrapped_lines=(extension == ".pdf")).clean()
        cleaned_text = cleaner_res["cleaned_text"]
        for blk in blocks:
            if blk.block_type not in {"table", "code"}:
                blk.text = TextCleaner(
                    blk.text,
                    unwrap_wrapped_lines=(extension == ".pdf"),
                ).clean()["cleaned_text"]
        clean_ms = round((time.perf_counter() - t_clean_start) * 1000.0, 2)

        provenance = file_handler.build_provenance(encoding=encoding, source_metadata=source_meta)
        sections = build_section_tree(blocks)

        t_nlp_start = time.perf_counter()
        entities = InformationExtractor(cleaned_text).extract_all()
        lexical = ScientificAnalyzer.compute_lexical_metrics(cleaned_text)
        classification = ScientificAnalyzer.classify_document(
            cleaned_text,
            file_extension=extension,
            entities=entities,
            tables=tables,
        )
        textrank = ScientificAnalyzer.extract_keyphrases_and_summary(cleaned_text)
        knowledge_graph = ScientificAnalyzer.build_knowledge_graph(
            cleaned_text,
            entities,
            textrank.get("keyphrases", []),
            blocks=blocks,
        )
        chunks = ScientificAnalyzer.build_semantic_chunks(
            blocks,
            fallback_text=cleaned_text,
            target_tokens=chunk_tokens,
        )
        quality = ScientificAnalyzer.compute_quality_score(
            cleaned_text=cleaned_text,
            signature_match=provenance.signature_match,
            blocks=blocks,
            tables=tables,
            entities=entities,
            ocr_confidence=ocr_conf,
        )
        ml_classification = classify_hybrid(
            cleaned_text,
            file_extension=extension,
            heuristic_probs=classification.get("probabilities"),
        )
        named_entities = extract_named_entities(cleaned_text)
        tone_modality = analyze_tone_and_modality(cleaned_text)
        nlp_ms = round((time.perf_counter() - t_nlp_start) * 1000.0, 2)
        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        analytics = {
            "classification": classification,
            "lexical": lexical,
            "keyphrases": textrank.get("keyphrases", []),
            "extractive_summary": textrank.get("extractive_summary", []),
            "ml_insights": {
                "hybrid_classification": ml_classification,
                "named_entities": named_entities,
                "tone_modality": tone_modality,
            },
        }
        telemetry = {
            "timings_ms": {
                "extraction": extract_ms,
                "cleaning": clean_ms,
                "scientific_nlp": nlp_ms,
                "total": total_ms,
            },
            "counts": {
                "blocks": len(blocks),
                "sections": len(sections),
                "tables": len(tables),
                "chunks": len(chunks),
                "entities": entities.get("total_entities", 0),
                "graph_nodes": knowledge_graph.get("metrics", {}).get("node_count", 0),
                "graph_edges": knowledge_graph.get("metrics", {}).get("edge_count", 0),
            },
        }

        ir = DocumentIR(
            schema_version="2.0",
            engine_version=ENGINE_VERSION,
            document_type=extractor_class.__name__,
            provenance=provenance,
            full_text=full_text,
            cleaned_text=cleaned_text,
            blocks=blocks,
            sections=sections,
            tables=tables,
            cleaning_report=cleaner_res.get("cleaning_report", {}),
            entities=entities,
            analytics=analytics,
            knowledge_graph=knowledge_graph,
            chunks=chunks,
            quality=quality,
            telemetry=telemetry,
        )
        ir_dict = ir.to_dict()

        return {
            "file_name": file_handler.get_file_name(),
            "file_extension": extension,
            "document_type": extractor_class.__name__,
            "data": data,
            "cleaned_data": cleaned_data,
            "ir": ir_dict,
            "markdown": to_markdown(ir_dict),
            "chunks_jsonl": to_jsonl_chunks(ir_dict),
            "sql": to_sql(ir_dict),
            "summary": {
                "domain": classification["predicted_domain"],
                "domain_confidence": classification["confidence"],
                "fidelity_score": quality["overall_fidelity"],
                "fidelity_grade": quality["grade"],
                "total_entities": entities["total_entities"],
                "total_tables": len(tables),
                "total_chunks": len(chunks),
                "processing_time_ms": total_ms,
            },
        }
