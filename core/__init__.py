"""Core canonical schema and runtime diagnostics for DocuStruct."""

from core.runtime import RuntimeCapabilities, detect_runtime_capabilities
from core.schema import (
    ENGINE_VERSION,
    BoundingBox,
    DocumentBlock,
    DocumentIR,
    ExtractedTable,
    ProvenanceInfo,
    SectionNode,
    build_section_tree,
)

__all__ = [
    "ENGINE_VERSION",
    "BoundingBox",
    "DocumentBlock",
    "DocumentIR",
    "ExtractedTable",
    "ProvenanceInfo",
    "RuntimeCapabilities",
    "SectionNode",
    "build_section_tree",
    "detect_runtime_capabilities",
]
