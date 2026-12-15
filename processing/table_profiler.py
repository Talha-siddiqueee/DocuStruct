"""Statistical and schema profiling for tabular structures across formats.

Provides uniform header detection, semantic column type inference, descriptive
statistics (mean, median, quartiles, standard deviation, skewness), and
categorical frequency profiling for spreadsheets, CSV/TSV, PDF, and DOCX tables.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from core.schema import ExtractedTable


_CURRENCY_RE = re.compile(r"^[\$\€\£\₹\¥]\s*-?\d[\d,]*(?:\.\d+)?$|^-?\d[\d,]*(?:\.\d+)?\s*(?:USD|EUR|GBP|INR|JPY)$", re.I)
_PERCENT_RE = re.compile(r"^-?\d+(?:\.\d+)?\s*%$")
_INT_RE = re.compile(r"^-?\d[\d,]*$")
_FLOAT_RE = re.compile(r"^-?\d[\d,]*\.\d+$")
_DATE_RE = re.compile(
    r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4})$"
)
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_BOOL_VALS = {"true", "false", "yes", "no", "y", "n"}


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def _parse_numeric(val: Any) -> Optional[float]:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return None
        return float(val)
    if isinstance(val, str):
        s = val.strip().replace(",", "")
        s = re.sub(r"^[\$\€\£\₹\¥]\s*", "", s)
        s = re.sub(r"\s*(?:USD|EUR|GBP|INR|JPY|%)$", "", s, flags=re.I)
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _classify_value(val: Any) -> str:
    if _is_missing(val):
        return "empty"
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, int):
        return "integer"
    if isinstance(val, float):
        return "integer" if val.is_integer() else "float"
    text = str(val).strip()
    low = text.lower()
    if low in _BOOL_VALS:
        return "boolean"
    if _EMAIL_RE.match(text):
        return "email"
    if _CURRENCY_RE.match(text):
        return "currency"
    if _PERCENT_RE.match(text):
        return "percentage"
    if _DATE_RE.match(text):
        return "date"
    if _INT_RE.match(text):
        return "integer"
    if _FLOAT_RE.match(text):
        return "float"
    return "text"


def _quantile(sorted_vals: List[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def looks_like_header_row(rows: List[List[Any]]) -> bool:
    """Heuristically decide whether row 0 is a column header row."""
    if len(rows) < 2:
        return False
    first = [str(c).strip() if not _is_missing(c) else "" for c in rows[0]]
    non_empty = [c for c in first if c]
    if not non_empty:
        return False
    # Header cells should mostly be non-numeric strings and largely unique
    numeric_in_first = sum(1 for c in rows[0] if _classify_value(c) in {"integer", "float", "currency", "percentage"})
    if numeric_in_first / max(1, len(non_empty)) > 0.35:
        return False
    if len(set(non_empty)) < max(1, len(non_empty) * 0.7):
        return False

    # Compare against subsequent rows: if body contains numbers/dates while row 0 doesn't, strong header signal
    body_non_text = 0
    body_total = 0
    for r in rows[1:6]:
        for c in r:
            if not _is_missing(c):
                body_total += 1
                if _classify_value(c) != "text":
                    body_non_text += 1
    if body_total > 0 and body_non_text > 0 and numeric_in_first == 0:
        return True
    # Also true if all cells in row 0 are concise title-like strings (< 45 chars)
    return all(len(c) <= 45 for c in non_empty)


def profile_table(
    rows: List[List[Any]],
    *,
    table_id: str,
    title: Optional[str] = None,
    page: Optional[int] = None,
    sheet_name: Optional[str] = None,
    assume_header: Optional[bool] = None,
) -> ExtractedTable:
    """Normalize irregular rows into a rectangular typed ExtractedTable with column stats."""
    if not rows:
        return ExtractedTable(
            table_id=table_id,
            title=title,
            headers=[],
            rows=[],
            page=page,
            sheet_name=sheet_name,
            has_inferred_header=False,
        )

    width = max(len(r) for r in rows)
    padded: List[List[Any]] = [list(r) + [None] * (width - len(r)) for r in rows]

    if assume_header is None:
        has_header = looks_like_header_row(padded)
    else:
        has_header = assume_header

    if has_header:
        raw_headers = padded[0]
        headers: List[str] = []
        seen: Dict[str, int] = {}
        for idx, val in enumerate(raw_headers):
            base = str(val).strip() if not _is_missing(val) else f"col_{idx + 1}"
            if base in seen:
                seen[base] += 1
                base = f"{base}_{seen[base]}"
            else:
                seen[base] = 1
            headers.append(base)
        data_rows = padded[1:]
    else:
        headers = [f"col_{i + 1}" for i in range(width)]
        data_rows = padded

    column_types: Dict[str, str] = {}
    column_profiles: Dict[str, Dict[str, Any]] = {}

    for col_idx, col_name in enumerate(headers):
        col_vals = [r[col_idx] for r in data_rows]
        non_null = [v for v in col_vals if not _is_missing(v)]
        null_count = len(col_vals) - len(non_null)

        if not non_null:
            column_types[col_name] = "empty"
            column_profiles[col_name] = {
                "count": 0,
                "null_count": null_count,
                "unique_count": 0,
            }
            continue

        type_counts = Counter(_classify_value(v) for v in non_null)
        # Promote integer + float mix to float
        if set(type_counts.keys()) == {"integer", "float"}:
            dominant_type = "float"
        else:
            dominant_type = type_counts.most_common(1)[0][0]

        if dominant_type == "text":
            unique_ratio = len({str(v).strip() for v in non_null}) / len(non_null)
            if len(non_null) >= 3 and unique_ratio <= 0.6:
                dominant_type = "categorical"

        column_types[col_name] = dominant_type
        profile: Dict[str, Any] = {
            "count": len(non_null),
            "null_count": null_count,
            "unique_count": len({str(v).strip() for v in non_null}),
        }

        if dominant_type in {"integer", "float", "currency", "percentage"}:
            nums = [n for n in (_parse_numeric(v) for v in non_null) if n is not None]
            if nums:
                sorted_nums = sorted(nums)
                n_cnt = len(sorted_nums)
                mean_v = sum(sorted_nums) / n_cnt
                var_v = sum((x - mean_v) ** 2 for x in sorted_nums) / n_cnt if n_cnt > 1 else 0.0
                std_v = math.sqrt(var_v)
                skew_v = (
                    sum(((x - mean_v) / std_v) ** 3 for x in sorted_nums) / n_cnt
                    if n_cnt >= 3 and std_v > 0
                    else 0.0
                )
                profile.update(
                    {
                        "min": round(sorted_nums[0], 4),
                        "max": round(sorted_nums[-1], 4),
                        "sum": round(sum(sorted_nums), 4),
                        "mean": round(mean_v, 4),
                        "median": round(_quantile(sorted_nums, 0.5), 4),
                        "std": round(std_v, 4),
                        "q25": round(_quantile(sorted_nums, 0.25), 4),
                        "q75": round(_quantile(sorted_nums, 0.75), 4),
                        "skewness": round(skew_v, 4),
                    }
                )
        else:
            top = Counter(str(v).strip() for v in non_null).most_common(5)
            profile["top_values"] = [{"value": val, "count": cnt} for val, cnt in top]

        column_profiles[col_name] = profile

    return ExtractedTable(
        table_id=table_id,
        title=title,
        headers=headers,
        rows=data_rows,
        page=page,
        sheet_name=sheet_name,
        column_types=column_types,
        column_profiles=column_profiles,
        row_count=len(data_rows),
        column_count=len(headers),
        has_inferred_header=has_header,
    )
