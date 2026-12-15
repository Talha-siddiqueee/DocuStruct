"""Linguistic text normalization, OCR artifact repair, and cleaning telemetry."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List


_LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "ft",
    "\ufb06": "st",
}

_QUOTE_MAP = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u00a0": " ",
        "\u2013": "-",
        "\u2014": " - ",
    }
)

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad]")
_HYPHEN_BREAK_RE = re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})")
_LIST_OR_KV_RE = re.compile(r"^(?:[-*+•]|\d+[.)]|[A-Za-z][A-Za-z0-9 _/\-]{1,35}:)")


class TextCleaner:
    """Multi-stage Unicode, OCR ligature, hyphenation, and whitespace normalizer."""

    def __init__(self, text: str, *, repair_hyphenation: bool = True, unwrap_wrapped_lines: bool = True):
        self.raw_text = text if text is not None else ""
        self.repair_hyphenation = repair_hyphenation
        self.unwrap_wrapped_lines = unwrap_wrapped_lines

    def normalize_unicode(self, text: str | None = None) -> str:
        """Normalize Unicode characters via NFKC and expand typographic ligatures."""
        src = self.raw_text if text is None else text
        for lig, repl in _LIGATURE_MAP.items():
            src = src.replace(lig, repl)
        src = unicodedata.normalize("NFKC", src)
        src = src.translate(_QUOTE_MAP)
        return _ZERO_WIDTH_RE.sub("", src)

    def normalize_line_endings(self, text: str) -> str:
        """Convert CRLF and CR line endings into LF."""
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def repair_line_hyphenations(self, text: str) -> tuple[str, int]:
        """Rejoin words split across lines by soft/hard hyphenation."""
        count = 0

        def _repl(match: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return f"{match.group(1)}{match.group(2)}"

        fixed = _HYPHEN_BREAK_RE.sub(_repl, text)
        return fixed, count

    def unwrap_prose_continuations(self, text: str) -> tuple[str, int]:
        """Join hard-wrapped sentence continuations while preserving lists, headings, and key-values."""
        lines = text.split("\n")
        out: List[str] = []
        unwrapped = 0
        for line in lines:
            stripped = line.strip()
            if not out or not stripped or not out[-1]:
                out.append(stripped)
                continue
            prev = out[-1]
            # Join only if previous line ends mid-sentence and current line starts lowercase
            if (
                prev[-1] not in ".!?:;\"')]"
                and stripped[0].islower()
                and not _LIST_OR_KV_RE.match(prev)
                and not _LIST_OR_KV_RE.match(stripped)
            ):
                out[-1] = f"{prev} {stripped}"
                unwrapped += 1
            else:
                out.append(stripped)
        return "\n".join(out), unwrapped

    def remove_extra_spaces(self, text: str) -> str:
        """Remove unnecessary inline spaces and tabs."""
        lines = text.split("\n")
        cleaned_lines = [re.sub(r"[ \t]+", " ", line).strip() for line in lines]
        return "\n".join(cleaned_lines)

    def remove_extra_blank_lines(self, text: str) -> str:
        """Keep at most one blank line between paragraphs."""
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def clean(self) -> Dict[str, Any]:
        """Run the full scientific normalization pipeline and emit cleaning telemetry."""
        raw = self.raw_text
        ligatures_found = sum(raw.count(ch) for ch in _LIGATURE_MAP)
        zero_width_found = len(_ZERO_WIDTH_RE.findall(raw))
        smart_quotes_found = sum(raw.count(ch) for ch in "\u2018\u2019\u201c\u201d\u2013\u2014")

        text = self.normalize_unicode(raw)
        text = self.normalize_line_endings(text)

        hyphenations_repaired = 0
        if self.repair_hyphenation:
            text, hyphenations_repaired = self.repair_line_hyphenations(text)

        text = self.remove_extra_spaces(text)

        lines_unwrapped = 0
        if self.unwrap_wrapped_lines:
            text, lines_unwrapped = self.unwrap_prose_continuations(text)

        text = self.remove_extra_blank_lines(text)

        orig_len = len(raw)
        clean_len = len(text)
        ratio = round(clean_len / orig_len, 4) if orig_len > 0 else 1.0

        return {
            "raw_text": raw,
            "cleaned_text": text,
            "original_characters": orig_len,
            "cleaned_characters": clean_len,
            "cleaning_report": {
                "ligatures_expanded": ligatures_found,
                "zero_width_removed": zero_width_found,
                "punctuation_normalized": smart_quotes_found,
                "hyphenations_repaired": hyphenations_repaired,
                "lines_unwrapped": lines_unwrapped,
                "compression_ratio": ratio,
            },
        }
