"""Canonical Document Intermediate Representation (IR) for DocuStruct.

Every document format is normalized into a unified, provenance-tracked
intermediate representation (`DocumentIR`) composed of ordered semantic blocks,
reconstructed section hierarchies, typed tables, and pipeline telemetry.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


ENGINE_VERSION = "2.0.0"


@dataclass
class BoundingBox:
    """Normalized page coordinates in points or pixels."""

    x0: float
    y0: float
    x1: float
    y1: float

    def to_list(self) -> List[float]:
        return [round(self.x0, 2), round(self.y0, 2), round(self.x1, 2), round(self.y1, 2)]

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)


@dataclass
class ProvenanceInfo:
    """Cryptographic and format provenance for an ingested file."""

    file_name: str
    file_extension: str
    byte_size: int
    sha256: str
    detected_mime: str
    signature_match: bool
    encoding: Optional[str] = None
    ingested_at_utc: str = ""
    source_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DocumentBlock:
    """Atomic semantic unit within a document in reading order."""

    block_id: str
    block_type: str  # title, heading, paragraph, list_item, table, key_value, code, caption, header, footer, ocr_line
    text: str
    reading_order: int
    page: Optional[int] = None
    level: Optional[int] = None
    bbox: Optional[List[float]] = None
    font_size: Optional[float] = None
    font_family: Optional[str] = None
    is_bold: Optional[bool] = None
    is_italic: Optional[bool] = None
    confidence: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        return {k: v for k, v in payload.items() if v is not None and v != {}}


@dataclass
class ExtractedTable:
    """Structured table representation with inferred column schema and stats."""

    table_id: str
    title: Optional[str]
    headers: List[str]
    rows: List[List[Any]]
    page: Optional[int] = None
    sheet_name: Optional[str] = None
    column_types: Dict[str, str] = field(default_factory=dict)
    column_profiles: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    row_count: int = 0
    column_count: int = 0
    has_inferred_header: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SectionNode:
    """Hierarchical document outline node."""

    section_id: str
    title: str
    level: int
    page: Optional[int] = None
    block_ids: List[str] = field(default_factory=list)
    children: List["SectionNode"] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "section_id": self.section_id,
            "title": self.title,
            "level": self.level,
            "page": self.page,
            "block_ids": list(self.block_ids),
            "children": [child.to_dict() for child in self.children],
        }


def build_section_tree(blocks: List[DocumentBlock]) -> List[SectionNode]:
    """Reconstruct a nested section outline tree from ordered DocumentBlocks."""
    roots: List[SectionNode] = []
    stack: List[SectionNode] = []
    sec_counter = 0

    for block in blocks:
        if block.block_type in {"title", "heading"}:
            sec_counter += 1
            level = 0 if block.block_type == "title" else max(1, int(block.level or 1))
            node = SectionNode(
                section_id=f"sec-{sec_counter:03d}",
                title=block.text.strip(),
                level=level,
                page=block.page,
                block_ids=[block.block_id],
            )
            while stack and stack[-1].level >= level:
                stack.pop()
            if stack:
                stack[-1].children.append(node)
            else:
                roots.append(node)
            stack.append(node)
        elif stack:
            stack[-1].block_ids.append(block.block_id)

    return roots


@dataclass
class DocumentIR:
    """Complete canonical representation produced by the DocuStruct pipeline."""

    schema_version: str
    engine_version: str
    document_type: str
    provenance: ProvenanceInfo
    full_text: str
    cleaned_text: str
    blocks: List[DocumentBlock] = field(default_factory=list)
    sections: List[SectionNode] = field(default_factory=list)
    tables: List[ExtractedTable] = field(default_factory=list)
    cleaning_report: Dict[str, Any] = field(default_factory=dict)
    entities: Dict[str, Any] = field(default_factory=dict)
    analytics: Dict[str, Any] = field(default_factory=dict)
    knowledge_graph: Dict[str, Any] = field(default_factory=dict)
    chunks: List[Dict[str, Any]] = field(default_factory=list)
    quality: Dict[str, Any] = field(default_factory=dict)
    telemetry: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "engine_version": self.engine_version,
            "document_type": self.document_type,
            "provenance": self.provenance.to_dict(),
            "full_text": self.full_text,
            "cleaned_text": self.cleaned_text,
            "blocks": [b.to_dict() for b in self.blocks],
            "sections": [s.to_dict() for s in self.sections],
            "tables": [t.to_dict() for t in self.tables],
            "cleaning_report": self.cleaning_report,
            "entities": self.entities,
            "analytics": self.analytics,
            "knowledge_graph": self.knowledge_graph,
            "chunks": self.chunks,
            "quality": self.quality,
            "telemetry": self.telemetry,
        }
