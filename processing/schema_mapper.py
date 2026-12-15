"""Custom target-schema mapping over extracted DocumentIR entities and key-values."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List


def _norm_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", key.strip().lower()).strip("_")


def map_to_custom_schema(ir: Dict[str, Any], fields: Iterable[str]) -> Dict[str, Any]:
    """Map requested schema field names onto extracted key-values and normalized entities."""
    requested = [f.strip() for f in fields if f and f.strip()]
    entities = ir.get("entities", {})
    kv_pairs = entities.get("key_value_pairs", [])
    kv_lookup = {_norm_key(kv["key"]): kv for kv in kv_pairs}

    mapped: Dict[str, Any] = {}
    sources: Dict[str, str] = {}
    missing: List[str] = []

    for field in requested:
        nf = _norm_key(field)

        # 1. Exact or substring match in extracted Key-Value pairs
        if nf in kv_lookup:
            mapped[field] = kv_lookup[nf]["value"]
            sources[field] = f"key_value:{kv_lookup[nf]['key']}"
            continue

        partial_kv = next((kv for k_norm, kv in kv_lookup.items() if nf in k_norm or k_norm in nf), None)
        if partial_kv is not None:
            mapped[field] = partial_kv["value"]
            sources[field] = f"key_value:{partial_kv['key']}"
            continue

        # 2. Semantic fallback to normalized entity buckets
        if any(tok in nf for tok in ("email", "mail")) and entities.get("emails"):
            mapped[field] = entities["emails"][0]
            sources[field] = "entity:emails"
        elif any(tok in nf for tok in ("phone", "mobile", "tel", "contact")) and entities.get("phone_numbers"):
            mapped[field] = entities["phone_numbers"][0]
            sources[field] = "entity:phone_numbers"
        elif any(tok in nf for tok in ("date", "issued", "due")) and entities.get("dates"):
            d0 = entities["dates"][0]
            mapped[field] = d0.get("iso_8601") or d0.get("raw")
            sources[field] = "entity:dates"
        elif any(tok in nf for tok in ("amount", "total", "price", "cost", "salary", "budget")) and entities.get("monetary_amounts"):
            a0 = entities["monetary_amounts"][0]
            mapped[field] = {"value": a0["value"], "currency": a0["currency"], "raw": a0["raw"]}
            sources[field] = "entity:monetary_amounts"
        elif any(tok in nf for tok in ("url", "website", "link")) and entities.get("urls"):
            mapped[field] = entities["urls"][0]
            sources[field] = "entity:urls"
        elif "doi" in nf and entities.get("identifiers", {}).get("dois"):
            mapped[field] = entities["identifiers"]["dois"][0]
            sources[field] = "entity:dois"
        elif "iban" in nf and entities.get("identifiers", {}).get("ibans"):
            mapped[field] = entities["identifiers"]["ibans"][0]
            sources[field] = "entity:ibans"
        elif any(tok in nf for tok in ("invoice", "ref", "id", "number")) and entities.get("identifiers", {}).get("reference_ids"):
            mapped[field] = entities["identifiers"]["reference_ids"][0]
            sources[field] = "entity:reference_ids"
        else:
            mapped[field] = None
            sources[field] = "unmatched"
            missing.append(field)

    matched_cnt = len(requested) - len(missing)
    coverage = round(matched_cnt / len(requested), 4) if requested else 1.0

    return {
        "mapped": mapped,
        "sources": sources,
        "missing_fields": missing,
        "coverage_ratio": coverage,
    }
