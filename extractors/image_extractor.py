"""Computer-vision enhanced OCR extractor for images.

Pipeline (when OpenCV + NumPy are available):
  1. Image quality telemetry (Laplacian sharpness, RMS/Michelson contrast, SNR)
  2. Illumination normalization (morphological background division) + CLAHE
  3. Horizontal projection-profile variance skew estimation & affine deskew
  4. Adaptive resolution upscaling for low-DPI scans
  5. Local Sauvola adaptive binarization (with Otsu fallback)
  6. Tesseract OCR with TSV word/line/block bounding boxes & confidence stats

Gracefully falls back to direct Tesseract CLI (+ PyMuPDF rasterization if
needed) when OpenCV/PIL C-extensions are unavailable.
"""

from __future__ import annotations

import csv
import io
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.runtime import find_tesseract_executable
from extractors.file_handler import FileHandler


class ImageExtractor:
    """Extracts text, bounding-box layout, and quality telemetry from images."""

    SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".bmp", ".webp"}

    def __init__(self, file_path, *, enable_preprocessing: bool = True, lang: str = "eng"):
        self.file_path = Path(file_path)
        self.file_handler = FileHandler(file_path)
        self.enable_preprocessing = enable_preprocessing
        self.lang = lang

    @staticmethod
    def _try_import_cv():
        try:
            import numpy as np  # type: ignore
            import cv2  # type: ignore
            return cv2, np
        except Exception:  # noqa: BLE001
            return None, None

    @staticmethod
    def _compute_image_quality(gray, cv2, np) -> Dict[str, float]:
        gray_f = gray.astype(np.float64)
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        mean_val = float(gray_f.mean())
        rms_contrast = float(gray_f.std())
        g_min, g_max = float(gray_f.min()), float(gray_f.max())
        michelson = (g_max - g_min) / (g_max + g_min) if (g_max + g_min) > 0 else 0.0

        # Estimate high-frequency noise using median-filtered residual
        denoised = cv2.medianBlur(gray, 3).astype(np.float64)
        noise_std = float((gray_f - denoised).std())
        snr_db = 20.0 * math.log10(max(rms_contrast, 1e-6) / max(noise_std, 1e-3))

        return {
            "width": int(gray.shape[1]),
            "height": int(gray.shape[0]),
            "mean_luminance": round(mean_val, 2),
            "rms_contrast": round(rms_contrast, 2),
            "michelson_contrast": round(michelson, 4),
            "laplacian_sharpness": round(lap_var, 2),
            "estimated_snr_db": round(snr_db, 2),
        }

    @staticmethod
    def _estimate_skew_angle(binary_inv, cv2, np) -> float:
        """Maximize horizontal projection profile variance across [-12, +12] degrees."""
        h, w = binary_inv.shape
        # Downscale for fast angle search
        scale = min(1.0, 600.0 / max(h, w, 1))
        if scale < 1.0:
            small = cv2.resize(binary_inv, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_NEAREST)
        else:
            small = binary_inv

        if int(np.count_nonzero(small)) < 25:
            return 0.0

        sh, sw = small.shape
        center = (sw / 2.0, sh / 2.0)

        def score_angle(angle_deg: float) -> float:
            mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
            rot = cv2.warpAffine(small, mat, (sw, sh), flags=cv2.INTER_NEAREST, borderValue=0)
            proj = rot.sum(axis=1, dtype=np.float64)
            return float(np.var(proj))

        best_angle = 0.0
        best_score = score_angle(0.0)
        for angle in range(-12, 13):
            s = score_angle(float(angle))
            if s > best_score:
                best_score = s
                best_angle = float(angle)

        # Fine refinement around best_angle in 0.25 degree increments
        base = best_angle
        for step in (-0.75, -0.5, -0.25, 0.25, 0.5, 0.75):
            cand = base + step
            s = score_angle(cand)
            if s > best_score:
                best_score = s
                best_angle = cand

        return round(best_angle, 2)

    @staticmethod
    def _sauvola_threshold(gray, cv2, np, window_size: int = 31, k: float = 0.18, r: float = 128.0):
        """Local adaptive Sauvola binarization via fast box filters."""
        gray_f = gray.astype(np.float64)
        mean = cv2.boxFilter(gray_f, cv2.CV_64F, (window_size, window_size), borderType=cv2.BORDER_REPLICATE)
        sq_mean = cv2.boxFilter(gray_f * gray_f, cv2.CV_64F, (window_size, window_size), borderType=cv2.BORDER_REPLICATE)
        var = np.maximum(sq_mean - mean * mean, 0.0)
        std = np.sqrt(var)
        thresh = mean * (1.0 + k * ((std / r) - 1.0))
        binary = np.where(gray_f > thresh, 255, 0).astype(np.uint8)
        return binary

    def _preprocess_cv(self, image_path: Path, cv2, np) -> Tuple[Any, Dict[str, Any]]:
        image = cv2.imread(str(image_path))
        if image is None:
            raise ValueError(f"Unable to read image: {image_path}")

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        quality_before = self._compute_image_quality(gray, cv2, np)
        applied: List[str] = ["grayscale"]

        if not self.enable_preprocessing:
            _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            return otsu, {
                "quality_before": quality_before,
                "skew_angle_deg": 0.0,
                "steps": applied + ["otsu_threshold"],
            }

        # 1. Upscale low-resolution documents for stronger OCR glyph definition
        h, w = gray.shape
        work = gray
        if w < 1200 and h < 1200:
            scale = 2.0 if max(w, h) < 800 else 1.5
            work = cv2.resize(work, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
            applied.append(f"bicubic_upscale_{scale}x")

        # 2. Adaptive illumination normalization + CLAHE only for uneven/low-contrast scans
        needs_illumination_norm = (
            quality_before["rms_contrast"] < 46.0
            or quality_before["mean_luminance"] < 195.0
            or quality_before["michelson_contrast"] < 0.85
        )
        if needs_illumination_norm:
            kernel_sz = max(15, (min(work.shape) // 25) | 1)
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_sz, kernel_sz))
            bg = cv2.morphologyEx(work, cv2.MORPH_CLOSE, kernel)
            norm = cv2.divide(work, np.maximum(bg, 1), scale=255)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(norm)
            applied.extend(["illumination_normalization", "clahe"])
        else:
            enhanced = work
            if quality_before["estimated_snr_db"] < 6.0:
                enhanced = cv2.GaussianBlur(enhanced, (3, 3), 0)
                applied.append("gentle_denoise")

        # 3. Estimate skew on inverted Otsu mask and deskew if warranted
        _, otsu_inv = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        skew_angle = self._estimate_skew_angle(otsu_inv, cv2, np)
        if abs(skew_angle) >= 0.5:
            eh, ew = enhanced.shape
            mat = cv2.getRotationMatrix2D((ew / 2.0, eh / 2.0), skew_angle, 1.0)
            enhanced = cv2.warpAffine(
                enhanced,
                mat,
                (ew, eh),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_REPLICATE,
            )
            applied.append(f"deskew_{skew_angle}deg")

        # 4. Choose between Sauvola (great for uneven lighting) and Otsu
        if quality_before["rms_contrast"] < 42.0 or needs_illumination_norm and quality_before["rms_contrast"] < 46.0:
            binary = self._sauvola_threshold(enhanced, cv2, np)
            applied.append("sauvola_adaptive_threshold")
        else:
            _, binary = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            applied.append("otsu_threshold")

        return binary, {
            "quality_before": quality_before,
            "skew_angle_deg": skew_angle,
            "steps": applied,
        }

    def _run_tesseract_tsv(self, image_input_path: Path) -> str:
        tess_cmd = find_tesseract_executable()
        if not tess_cmd:
            raise RuntimeError(
                "Tesseract OCR executable not found. Install Tesseract or set TESSERACT_CMD."
            )
        proc = subprocess.run(
            [tess_cmd, str(image_input_path), "stdout", "-l", self.lang, "--oem", "3", "--psm", "3", "tsv"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            check=False,
        )
        if proc.returncode != 0 and not proc.stdout.strip():
            raise RuntimeError(f"Tesseract failed ({proc.returncode}): {proc.stderr.strip()}")
        return proc.stdout

    @staticmethod
    def _parse_tsv_output(tsv_text: str) -> Dict[str, Any]:
        # Disable quote parsing so literal OCR quote characters never swallow subsequent TSV rows
        reader = csv.DictReader(io.StringIO(tsv_text), delimiter="\t", quoting=csv.QUOTE_NONE)
        recognized_words: List[Dict[str, Any]] = []
        lines_map: Dict[Tuple[int, int, int], List[Dict[str, Any]]] = {}
        confidences: List[float] = []

        for row in reader:
            word = (row.get("text") or "").strip()
            try:
                conf = float(row.get("conf", -1))
            except (TypeError, ValueError):
                conf = -1.0

            if not word or conf < 0:
                continue

            left = int(float(row.get("left") or 0))
            top = int(float(row.get("top") or 0))
            width = int(float(row.get("width") or 0))
            height = int(float(row.get("height") or 0))
            block_num = int(float(row.get("block_num") or 0))
            par_num = int(float(row.get("par_num") or 0))
            line_num = int(float(row.get("line_num") or 0))

            item = {
                "word": word,
                "confidence": round(conf, 2),
                "bbox": [left, top, left + width, top + height],
            }
            recognized_words.append(item)
            confidences.append(conf)
            lines_map.setdefault((block_num, par_num, line_num), []).append(item)

        lines: List[Dict[str, Any]] = []
        blocks_text: Dict[int, List[str]] = {}
        for (b_num, _p_num, _l_num), items in sorted(lines_map.items()):
            line_text = " ".join(w["word"] for w in items)
            x0 = min(w["bbox"][0] for w in items)
            y0 = min(w["bbox"][1] for w in items)
            x1 = max(w["bbox"][2] for w in items)
            y1 = max(w["bbox"][3] for w in items)
            line_conf = sum(w["confidence"] for w in items) / len(items)
            lines.append(
                {
                    "text": line_text,
                    "bbox": [x0, y0, x1, y1],
                    "confidence": round(line_conf, 2),
                    "block_num": b_num,
                }
            )
            blocks_text.setdefault(b_num, []).append(line_text)

        full_text = "\n\n".join("\n".join(b_lines) for _, b_lines in sorted(blocks_text.items()))
        if not full_text:
            full_text = "\n".join(ln["text"] for ln in lines)

        if confidences:
            sorted_c = sorted(confidences)
            n = len(sorted_c)
            conf_stats = {
                "mean": round(sum(sorted_c) / n, 2),
                "median": round(sorted_c[n // 2], 2),
                "min": round(sorted_c[0], 2),
                "max": round(sorted_c[-1], 2),
                "low_confidence_words": sum(1 for c in sorted_c if c < 60.0),
                "total_words": n,
            }
        else:
            conf_stats = {
                "mean": 0.0,
                "median": 0.0,
                "min": 0.0,
                "max": 0.0,
                "low_confidence_words": 0,
                "total_words": 0,
            }

        return {
            "extracted_text": full_text.strip(),
            "recognized_words": recognized_words,
            "lines": lines,
            "confidence_stats": conf_stats,
            "average_confidence": conf_stats["mean"],
        }

    def extract_text(self) -> Dict[str, Any]:
        """Run CV preprocessing (when available) and OCR with spatial bounding boxes."""
        self.file_handler.validate_files()
        ext = self.file_handler.get_file_extension()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported image format: {ext}")

        try:
            cv2, np = self._try_import_cv()
            preprocessing_info: Dict[str, Any] = {
                "quality_before": {},
                "skew_angle_deg": 0.0,
                "steps": ["direct_tesseract_cli"],
            }

            if cv2 is not None and np is not None:
                processed_img, preprocessing_info = self._preprocess_cv(self.file_path, cv2, np)
                with tempfile.TemporaryDirectory() as tmp_dir:
                    tmp_png = Path(tmp_dir) / "preprocessed.png"
                    cv2.imwrite(str(tmp_png), processed_img)
                    tsv = self._run_tesseract_tsv(tmp_png)
            else:
                # Fallback: if PyMuPDF is available and image is small, upscale cleanly via Pixmap
                target_path = self.file_path
                tmp_dir_obj = None
                try:
                    import pymupdf  # type: ignore

                    doc = pymupdf.open(str(self.file_path))
                    page = doc[0]
                    rect = page.rect
                    preprocessing_info["quality_before"] = {
                        "width": int(rect.width),
                        "height": int(rect.height),
                    }
                    if self.enable_preprocessing and max(rect.width, rect.height) < 1200:
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0), colorspace=pymupdf.csGRAY)
                        tmp_dir_obj = tempfile.TemporaryDirectory()
                        upscaled = Path(tmp_dir_obj.name) / "upscaled.png"
                        pix.save(str(upscaled))
                        target_path = upscaled
                        preprocessing_info["steps"] = ["pymupdf_grayscale_upscale_2x", "tesseract_cli"]
                    doc.close()
                    tsv = self._run_tesseract_tsv(target_path)
                except Exception:
                    tsv = self._run_tesseract_tsv(self.file_path)
                finally:
                    if tmp_dir_obj is not None:
                        tmp_dir_obj.cleanup()

            parsed = self._parse_tsv_output(tsv)
            extracted_text = parsed["extracted_text"]

            return {
                "file_name": self.file_handler.get_file_name(),
                "extracted_text": extracted_text,
                "total_characters": len(extracted_text),
                "average_confidence": parsed["average_confidence"],
                "recognized_words": parsed["recognized_words"],
                "lines": parsed["lines"],
                "confidence_stats": parsed["confidence_stats"],
                "preprocessing": preprocessing_info,
            }

        except Exception as error:
            raise RuntimeError(f"Image extraction failed: {error}") from error
