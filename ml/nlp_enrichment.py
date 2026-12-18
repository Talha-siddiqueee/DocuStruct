"""Lightweight Named Entity Recognition (NER) and Tone/Modality analysis."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List


_ORG_SUFFIX_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&'.-]*(?:\s+[A-Z][A-Za-z0-9&'.-]*){0,4}\s+"
    r"(?:Inc\.?|LLC|Ltd\.?|PLC|Corp\.?|Corporation|Company|Co\.|GmbH|AG|LLP|"
    r"University|Institute|Laboratories|Labs|Technologies|Systems|Bank|Group|Associates))\b"
)
_PERSON_CONTEXT_RE = re.compile(
    r"\b(?:Author|Authors|To|From|Sender|Client|Customer|Manager|Director|Dr\.|Prof\.|"
    r"Mr\.|Ms\.|Mrs\.|Attorney General|Prepared by|Signed by)\s*:?\s*"
    r"([A-Z][a-z]{1,20}(?:\s+[A-Z]\.?)?\s+[A-Z][a-z]{1,24})\b"
)
_CITY_STATE_ZIP_RE = re.compile(
    r"\b([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?,\s*[A-Z]{2}(?:\s+\d{5}(?:-\d{4})?)?)\b"
)
_REGION_PREFIX_RE = re.compile(
    r"\b((?:State|Commonwealth|Republic|Kingdom|Province|City)\s+of\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)\b"
)

_NON_PERSON_TERMS = frozenset(
    {
        "abstract", "introduction", "conclusion", "invoice", "summary", "section",
        "table", "figure", "confidential", "agreement", "department", "project",
        "technical", "specification", "document", "report", "united states",
    }
)

_POSITIVE_WORDS = frozenset(
    {
        "achieve", "achieved", "accurate", "accuracy", "advantage", "approved", "benefit",
        "best", "clean", "clear", "compliant", "effective", "efficient", "enhanced",
        "excellent", "gain", "growth", "high", "improve", "improved", "improvement",
        "optimal", "outperform", "positive", "reliable", "robust", "significant",
        "strong", "success", "successful", "superior", "valid", "verified",
    }
)
_NEGATIVE_WORDS = frozenset(
    {
        "absent", "adverse", "breach", "broken", "cancel", "cancelled", "corrupt",
        "damage", "default", "defect", "delay", "denied", "dispute", "error",
        "fail", "failed", "failure", "fault", "fraud", "invalid", "liability",
        "loss", "missing", "penalty", "problem", "prohibited", "reject", "risk",
        "spoofed", "terminate", "termination", "violation", "warning", "weak",
    }
)
_DEONTIC_OBLIGATION = frozenset(
    {
        "shall", "must", "required", "mandatory", "covenant", "covenants", "hereby",
        "prohibited", "agrees", "undertakes", "warrants", "obligated", "pursuant",
    }
)
_EPISTEMIC_HEDGING = frozenset(
    {
        "approximately", "suggests", "indicates", "hypothesis", "hypothesize",
        "empirical", "likely", "potential", "appears", "estimate", "estimated",
        "preliminary", "observed", "evaluate", "experiments",
    }
)
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")


def extract_named_entities(text: str) -> Dict[str, List[str]]:
    """Extract persons, organizations, and locations via contextual & morphological patterns."""
    src = text or ""

    orgs: List[str] = []
    seen_org: set[str] = set()
    for m in _ORG_SUFFIX_RE.finditer(src):
        val = re.sub(r"\s+", " ", m.group(1)).strip(" ,;.")
        low = val.lower()
        if len(val) >= 4 and low not in seen_org:
            seen_org.add(low)
            orgs.append(val)

    persons: List[str] = []
    seen_per: set[str] = set()
    for m in _PERSON_CONTEXT_RE.finditer(src):
        val = re.sub(r"\s+", " ", m.group(1)).strip(" ,;.")
        low = val.lower()
        if low not in seen_per and low not in _NON_PERSON_TERMS and low not in seen_org:
            seen_per.add(low)
            persons.append(val)

    locations: List[str] = []
    seen_loc: set[str] = set()
    for pattern in (_CITY_STATE_ZIP_RE, _REGION_PREFIX_RE):
        for m in pattern.finditer(src):
            val = re.sub(r"\s+", " ", m.group(1)).strip(" ,;.")
            low = val.lower()
            if low not in seen_loc and low not in seen_org:
                seen_loc.add(low)
                locations.append(val)

    return {
        "persons": persons[:20],
        "organizations": orgs[:20],
        "locations": locations[:20],
    }


def analyze_tone_and_modality(text: str) -> Dict[str, Any]:
    """Compute sentiment polarity, subjectivity, deontic obligation, and scientific hedging."""
    tokens = [t.lower() for t in _WORD_RE.findall(text or "")]
    n = len(tokens)
    if n == 0:
        return {
            "sentiment_label": "neutral",
            "polarity": 0.0,
            "subjectivity": 0.0,
            "deontic_obligation_density": 0.0,
            "epistemic_hedging_density": 0.0,
            "dominant_modality": "factual",
            "signal_counts": {"positive": 0, "negative": 0, "obligation": 0, "hedging": 0},
        }

    counts = Counter(tokens)
    pos = sum(counts[w] for w in _POSITIVE_WORDS if w in counts)
    neg = sum(counts[w] for w in _NEGATIVE_WORDS if w in counts)
    obl = sum(counts[w] for w in _DEONTIC_OBLIGATION if w in counts)
    hed = sum(counts[w] for w in _EPISTEMIC_HEDGING if w in counts)

    polarity = (pos - neg) / max(1, pos + neg) if (pos + neg) > 0 else 0.0
    subjectivity = min(1.0, (pos + neg) / max(10, n * 0.25))
    obl_density = obl / n
    hed_density = hed / n

    if polarity >= 0.2:
        sent_label = "positive"
    elif polarity <= -0.2:
        sent_label = "negative"
    else:
        sent_label = "neutral"

    if obl_density > hed_density and obl >= 2:
        modality = "prescriptive_legal"
    elif hed_density > obl_density and hed >= 2:
        modality = "analytical_scientific"
    else:
        modality = "factual_declarative"

    return {
        "sentiment_label": sent_label,
        "polarity": round(polarity, 4),
        "subjectivity": round(subjectivity, 4),
        "deontic_obligation_density": round(obl_density, 4),
        "epistemic_hedging_density": round(hed_density, 4),
        "dominant_modality": modality,
        "signal_counts": {
            "positive": pos,
            "negative": neg,
            "obligation": obl,
            "hedging": hed,
        },
    }
