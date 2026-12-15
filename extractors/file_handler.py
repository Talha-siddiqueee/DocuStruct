"""File validation, magic-byte inspection, and cryptographic provenance."""

from __future__ import annotations

import hashlib
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Tuple

from core.schema import ProvenanceInfo


_IMAGE_MAGIC: Tuple[Tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"BM", "image/bmp"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
)

_EXT_TO_MIME: Dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".json": "application/json",
    ".html": "text/html",
    ".htm": "text/html",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".tiff": "image/tiff",
    ".tif": "image/tiff",
    ".bmp": "image/bmp",
    ".webp": "image/webp",
}


class FileHandler:
    """Validates document paths, verifies magic signatures, and computes provenance."""

    SUPPORTED_EXTENSIONS = set(_EXT_TO_MIME.keys())

    def __init__(self, file_path):
        self.file_path = Path(file_path)

    def validate_files(self) -> bool:
        if not self.file_path.exists():
            raise FileNotFoundError(f"File not found: {self.file_path}")
        if not self.file_path.is_file():
            raise ValueError("The provided path is not a file.")
        if self.file_path.suffix.lower() not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported file format: {self.file_path.suffix}")
        return True

    def get_file_extension(self) -> str:
        return self.file_path.suffix.lower()

    def get_file_name(self) -> str:
        return self.file_path.name

    def get_file_size(self) -> int:
        return self.file_path.stat().st_size

    def compute_sha256(self) -> str:
        self.validate_files()
        digest = hashlib.sha256()
        with open(self.file_path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def detect_mime_signature(self) -> Tuple[str, bool]:
        """Inspect file header bytes and verify consistency with file extension."""
        self.validate_files()
        ext = self.get_file_extension()
        expected = _EXT_TO_MIME.get(ext, "application/octet-stream")

        with open(self.file_path, "rb") as fh:
            header = fh.read(32)

        if header.startswith(b"%PDF"):
            return "application/pdf", ext == ".pdf"

        for magic, mime in _IMAGE_MAGIC:
            if header.startswith(magic):
                return mime, expected == mime

        if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
            return "image/webp", ext == ".webp"

        if header.startswith(b"PK\x03\x04"):
            try:
                with zipfile.ZipFile(self.file_path, "r") as zf:
                    names = set(zf.namelist())
                if any(n.startswith("word/") for n in names):
                    return _EXT_TO_MIME[".docx"], ext == ".docx"
                if any(n.startswith("xl/") for n in names):
                    mime = _EXT_TO_MIME[".xlsm"] if ext == ".xlsm" else _EXT_TO_MIME[".xlsx"]
                    return mime, ext in {".xlsx", ".xlsm"}
            except zipfile.BadZipFile:
                return "application/zip", False
            return "application/zip", ext in {".docx", ".xlsx", ".xlsm"}

        # Text-based formats: verify low non-printable binary ratio
        if ext in {".txt", ".md", ".csv", ".tsv", ".json", ".html", ".htm"}:
            is_text = b"\x00" not in header
            return expected, is_text

        return "application/octet-stream", False

    def build_provenance(
        self,
        *,
        encoding: str | None = None,
        source_metadata: dict | None = None,
    ) -> ProvenanceInfo:
        """Build a complete ProvenanceInfo record for the validated file."""
        self.validate_files()
        detected_mime, sig_match = self.detect_mime_signature()
        return ProvenanceInfo(
            file_name=self.get_file_name(),
            file_extension=self.get_file_extension(),
            byte_size=self.get_file_size(),
            sha256=self.compute_sha256(),
            detected_mime=detected_mime,
            signature_match=sig_match,
            encoding=encoding,
            ingested_at_utc=datetime.now(timezone.utc).isoformat(),
            source_metadata=source_metadata or {},
        )
