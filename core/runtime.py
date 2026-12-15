"""Runtime backend capability probing for DocuStruct.

Detects optional binary dependencies (PyMuPDF, OpenCV, NumPy, Tesseract CLI,
python-docx, openpyxl, pandas, NetworkX) so extractors and diagnostics can
report active capabilities accurately and engage fallback paths cleanly.
"""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Optional


DEFAULT_TESSERACT_PATHS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    "/usr/bin/tesseract",
    "/usr/local/bin/tesseract",
    "/opt/homebrew/bin/tesseract",
)


def find_tesseract_executable() -> Optional[str]:
    """Locate the Tesseract OCR binary on PATH or standard install paths."""
    env_cmd = os.environ.get("TESSERACT_CMD")
    if env_cmd and Path(env_cmd).is_file():
        return env_cmd

    on_path = shutil.which("tesseract")
    if on_path:
        return on_path

    for candidate in DEFAULT_TESSERACT_PATHS:
        if Path(candidate).is_file():
            return candidate
    return None


def _probe_module(module_name: str) -> tuple[bool, Optional[str]]:
    try:
        mod = importlib.import_module(module_name)
        version = getattr(mod, "__version__", None)
        return True, str(version) if version is not None else "available"
    except Exception:  # noqa: BLE001
        return False, None


@dataclass
class RuntimeCapabilities:
    """Snapshot of available Python and native extraction backends."""

    python_version: str
    tesseract_path: Optional[str]
    tesseract_version: Optional[str]
    modules: Dict[str, bool]
    versions: Dict[str, Optional[str]]

    @property
    def ocr_ready(self) -> bool:
        return bool(self.tesseract_path)

    @property
    def cv_pipeline_ready(self) -> bool:
        return self.modules.get("cv2", False) and self.modules.get("numpy", False)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["ocr_ready"] = self.ocr_ready
        data["cv_pipeline_ready"] = self.cv_pipeline_ready
        return data


def detect_runtime_capabilities() -> RuntimeCapabilities:
    """Probe runtime environment without raising on missing optional backends."""
    probe_targets = (
        "numpy",
        "pymupdf",
        "docx",
        "openpyxl",
        "pandas",
        "cv2",
        "PIL",
        "pytesseract",
        "networkx",
        "streamlit",
    )
    modules: Dict[str, bool] = {}
    versions: Dict[str, Optional[str]] = {}

    for name in probe_targets:
        if name in {"cv2", "pandas"} and not modules.get("numpy", False):
            modules[name] = False
            versions[name] = None
            continue
        ok, ver = _probe_module(name)
        modules[name] = ok
        versions[name] = ver

    # Verify PIL C extension actually loads if PIL imported
    if modules.get("PIL"):
        try:
            from PIL import Image  # noqa: F401
            _ = Image.new("RGB", (2, 2))
        except Exception:  # noqa: BLE001
            modules["PIL"] = False
            versions["PIL"] = None

    tess_path = find_tesseract_executable()
    tess_version: Optional[str] = None
    if tess_path:
        try:
            proc = subprocess.run(
                [tess_path, "--version"],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            first_line = (proc.stdout or proc.stderr or "").splitlines()
            if first_line:
                tess_version = first_line[0].strip()
        except Exception:  # noqa: BLE001
            tess_version = "detected"

    return RuntimeCapabilities(
        python_version=sys.version.split()[0],
        tesseract_path=tess_path,
        tesseract_version=tess_version,
        modules=modules,
        versions=versions,
    )
