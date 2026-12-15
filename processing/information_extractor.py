"""Deterministic entity extraction, canonical normalization, and key-value mining."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[-\s]?)?(?:\(\d{2,4}\)[-\s]?)?(?:[6-9]\d{9}|\d{3}[-\s]\d{3}[-\s]\d{4}|\d{4,5}[-\s]\d{5,6})(?!\d)"
)
_URL_RE = re.compile(r"\bhttps?://[^\s<>\"'\)\]]+", re.IGNORECASE)
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
_ARXIV_RE = re.compile(r"\barXiv:\s*\d{4}\.\d{4,5}(?:v\d+)?\b", re.IGNORECASE)
_CURRENCY_RE = re.compile(
    r"(?:(?P<sym>[\$\€\£\₹\¥])\s*(?P<amt1>\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d{1,3}(?:\.\d{3})+,\d{1,2}|\d+(?:[.,]\d{1,2})?))"
    r"|(?:(?P<amt2>\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d{1,3}(?:\.\d{3})+,\d{1,2}|\d+(?:[.,]\d{1,2})?)\s*(?P<code>USD|EUR|GBP|INR|JPY|CAD|AUD)\b)",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(?<!\w)(\d{1,3}(?:\.\d+)?)\s*%")
_REF_ID_RE = re.compile(r"\b(?:INV|PO|REF|ORD|DOC|TXN|CASE|ID)[-#]\s*[A-Za-z0-9-]{2,20}\b", re.IGNORECASE)
_LABELED_REF_RE = re.compile(
    r"\b(?:Invoice|Inv|Receipt|Order|PO|Case|Ref)\s*(?:no\.?|num\.?|number|id|#)\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9-]{2,20})\b",
    re.IGNORECASE,
)
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_KV_KEY_SPAN_RE = re.compile(r"(?:^|\s)([A-Za-z][A-Za-z0-9 _/\-#]{1,36}?):\s+")
_SLASH_DATE_RE = re.compile(r"\b(\d{2})[/-](\d{2})[/-](\d{4})\b")

_DATE_PATTERNS = (
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), ("%Y-%m-%d",)),
    (re.compile(r"\b\d{2}/\d{2}/\d{4}\b"), ("%d/%m/%Y", "%m/%d/%Y")),
    (re.compile(r"\b\d{2}-\d{2}-\d{4}\b"), ("%d-%m-%Y", "%m-%d-%Y")),
    (
        re.compile(
            r"\b\d{1,2}-(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d{2,4}\b",
            re.IGNORECASE,
        ),
        ("%d-%b-%Y", "%d-%b-%y"),
    ),
    (
        re.compile(
            r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\b",
            re.IGNORECASE,
        ),
        ("%d %B %Y",),
    ),
    (
        re.compile(
            r"\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4}\b",
            re.IGNORECASE,
        ),
        ("%d %b %Y",),
    ),
    (
        re.compile(
            r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2},\s*\d{4}\b",
            re.IGNORECASE,
        ),
        ("%B %d, %Y", "%b %d, %Y"),
    ),
)

_SYM_TO_ISO = {
    "$": "USD",
    "€": "EUR",
    "£": "GBP",
    "₹": "INR",
    "¥": "JPY",
}


class InformationExtractor:
    """Extracts and normalizes structured entities, monetary quantities, IDs, and key-value fields."""

    def __init__(self, text: str):
        self.text = text or ""

    def extract_emails(self) -> List[str]:
        emails = _EMAIL_RE.findall(self.text)
        return sorted(set(emails))

    def extract_phone_numbers(self) -> List[str]:
        raw_matches = _PHONE_RE.findall(self.text)
        cleaned: List[str] = []
        for match in raw_matches:
            digits = re.sub(r"\D", "", match)
            if 10 <= len(digits) <= 15:
                cleaned.append(match.strip())
        return sorted(set(cleaned))

    def extract_dates(self) -> List[str]:
        dates: List[str] = []
        for pattern, _ in _DATE_PATTERNS:
            dates.extend(pattern.findall(self.text))
        return sorted(set(dates))

    @staticmethod
    def _normalize_date(raw_date: str, formats: tuple[str, ...]) -> Optional[str]:
        cleaned = re.sub(r"\s+", " ", raw_date.strip())
        for fmt in formats:
            try:
                return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return None

    def _prefer_mdy_dates(self) -> bool:
        """Infer document-level MDY vs DMY preference from unambiguous numeric dates."""
        dmy_hits = 0
        mdy_hits = 0
        for m in _SLASH_DATE_RE.finditer(self.text):
            a, b = int(m.group(1)), int(m.group(2))
            if a > 12 and b <= 12:
                dmy_hits += 1
            elif b > 12 and a <= 12:
                mdy_hits += 1
        return mdy_hits > dmy_hits

    @staticmethod
    def _parse_currency_number(amt_str: str) -> Optional[float]:
        s = amt_str.strip()
        if "," in s and "." in s:
            if s.rfind(",") > s.rfind("."):
                s = s.replace(".", "").replace(",", ".")
            else:
                s = s.replace(",", "")
        elif "," in s:
            if re.search(r",\d{1,2}$", s):
                s = s.replace(",", ".")
            else:
                s = s.replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None

    def extract_normalized_dates(self) -> List[Dict[str, Optional[str]]]:
        seen: set[str] = set()
        results: List[Dict[str, Optional[str]]] = []
        prefer_mdy = self._prefer_mdy_dates()
        for pattern, formats in _DATE_PATTERNS:
            ordered_formats = tuple(reversed(formats)) if (prefer_mdy and len(formats) == 2 and formats[0].startswith("%d")) else formats
            for match in pattern.findall(self.text):
                if match in seen:
                    continue
                seen.add(match)
                results.append(
                    {
                        "raw": match,
                        "iso_8601": self._normalize_date(match, ordered_formats),
                    }
                )
        return results

    def extract_monetary_amounts(self) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for m in _CURRENCY_RE.finditer(self.text):
            raw = m.group(0).strip()
            if raw in seen:
                continue
            seen.add(raw)
            sym = m.group("sym")
            code = m.group("code")
            amt_str = m.group("amt1") or m.group("amt2") or "0"
            val = self._parse_currency_number(amt_str)
            if val is None:
                continue
            currency = _SYM_TO_ISO.get(sym, (code or "UNKNOWN").upper())
            results.append({"raw": raw, "value": val, "currency": currency})
        return results

    def extract_percentages(self) -> List[Dict[str, Any]]:
        seen: set[str] = set()
        out: List[Dict[str, Any]] = []
        for m in _PERCENT_RE.finditer(self.text):
            raw = m.group(0).strip()
            if raw in seen:
                continue
            seen.add(raw)
            out.append({"raw": raw, "value": float(m.group(1))})
        return out

    def extract_urls(self) -> List[str]:
        return sorted({u.rstrip(".,;:)") for u in _URL_RE.findall(self.text)})

    def extract_identifiers(self) -> Dict[str, List[str]]:
        refs = set(_REF_ID_RE.findall(self.text))
        refs.update(m.group(1).strip() for m in _LABELED_REF_RE.finditer(self.text))
        return {
            "dois": sorted(set(_DOI_RE.findall(self.text))),
            "arxiv_ids": sorted(set(_ARXIV_RE.findall(self.text))),
            "reference_ids": sorted(refs),
            "ibans": sorted(set(_IBAN_RE.findall(self.text))),
        }

    def extract_key_value_pairs(self) -> List[Dict[str, Any]]:
        pairs: List[Dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for line in self.text.splitlines():
            stripped = line.strip()
            if not stripped or len(stripped) > 260:
                continue
            matches = [
                m
                for m in _KV_KEY_SPAN_RE.finditer(stripped)
                if m.group(1).strip().lower() not in {"http", "https", "ftp", "mailto"}
            ]
            if not matches:
                continue
            for idx, m in enumerate(matches):
                key = m.group(1).strip()
                val_start = m.end()
                val_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(stripped)
                val = stripped[val_start:val_end].strip()
                if not val or val.startswith("//") or len(val) > 160:
                    continue
                if (key, val) in seen:
                    continue
                seen.add((key, val))
                pairs.append({"key": key, "value": val, "confidence": 0.9})
        return pairs

    def extract_all(self) -> Dict[str, Any]:
        """Run the full structured entity extraction & normalization suite."""
        emails = self.extract_emails()
        phones = self.extract_phone_numbers()
        norm_dates = self.extract_normalized_dates()
        amounts = self.extract_monetary_amounts()
        percentages = self.extract_percentages()
        urls = self.extract_urls()
        identifiers = self.extract_identifiers()
        key_values = self.extract_key_value_pairs()

        total_entities = (
            len(emails)
            + len(phones)
            + len(norm_dates)
            + len(amounts)
            + len(percentages)
            + len(urls)
            + sum(len(v) for v in identifiers.values())
            + len(key_values)
        )

        return {
            "total_entities": total_entities,
            "emails": emails,
            "phone_numbers": phones,
            "dates": norm_dates,
            "monetary_amounts": amounts,
            "percentages": percentages,
            "urls": urls,
            "identifiers": identifiers,
            "key_value_pairs": key_values,
        }
