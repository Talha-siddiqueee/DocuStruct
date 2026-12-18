"""Local semantic vector embeddings, hybrid RAG scoring, and grounded extractive Q&A."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Sequence, Tuple


_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can",
        "could", "did", "do", "does", "for", "from", "had", "has", "have", "how",
        "in", "into", "is", "it", "its", "may", "of", "on", "or", "our", "out",
        "over", "that", "the", "their", "them", "then", "there", "these", "they",
        "this", "those", "to", "under", "was", "we", "were", "what", "when",
        "where", "which", "while", "who", "will", "with", "would",
    }
)


def _signed_hash_index(feature: str, dim: int) -> Tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(digest, "little")
    idx = val % dim
    sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
    return idx, sign


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length dense vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return float(dot / (na * nb))


class SemanticEmbedder:
    """Deterministic subword + n-gram signed random-projection semantic embedder.

    Combines word unigrams, bigrams, and character 3-5-grams into a compact L2-normalized
    dense vector so morphologically related terms and OCR variants match reliably offline.
    """

    def __init__(self, dim: int = 192):
        self.dim = max(32, int(dim))

    @staticmethod
    def _extract_weighted_features(text: str) -> Counter:
        tokens = [t.lower() for t in _WORD_RE.findall(text or "")]
        feats: Counter = Counter()
        content_tokens: List[str] = []

        for tok in tokens:
            if len(tok) < 2:
                continue
            if tok not in _STOPWORDS:
                feats[f"w:{tok}"] += 1.6
                content_tokens.append(tok)
                # Character 3-4-5-grams capture roots, stems, and OCR typos
                padded = f"<{tok}>"
                if len(tok) >= 4:
                    for n in (3, 4, 5):
                        if len(padded) >= n:
                            w = 0.45 if n == 3 else (0.55 if n == 4 else 0.65)
                            for i in range(len(padded) - n + 1):
                                feats[f"c{n}:{padded[i : i + n]}"] += w
            else:
                feats[f"s:{tok}"] += 0.25

        for i in range(len(content_tokens) - 1):
            feats[f"b:{content_tokens[i]}_{content_tokens[i + 1]}"] += 1.25

        return feats

    def embed(self, text: str) -> List[float]:
        """Encode text into an L2-normalized dense vector of length `self.dim`."""
        feats = self._extract_weighted_features(text)
        vec = [0.0] * self.dim
        if not feats:
            return vec

        for feat, raw_weight in feats.items():
            idx, sign = _signed_hash_index(feat, self.dim)
            vec[idx] += sign * (1.0 + math.log1p(raw_weight))

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 1e-12:
            vec = [round(v / norm, 6) for v in vec]
        return vec

    def embed_batch(self, texts: Iterable[str]) -> List[List[float]]:
        return [self.embed(t) for t in texts]


def _detect_question_intent(question: str) -> str:
    q = (question or "").lower()
    if any(k in q for k in ("how much", "cost", "price", "total", "amount", "salary", "budget", "tax", "$")):
        return "money"
    if any(k in q for k in ("when", "date", "deadline", "year", "issued", "due")):
        return "date"
    if any(k in q for k in ("email", "contact", "phone", "url", "website", "iban", "doi", "arxiv", "invoice")):
        return "identifier"
    if q.startswith("who") or "author" in q or "who " in q:
        return "person_org"
    return "general"


def answer_question_over_passages(
    question: str,
    passages: Sequence[Dict[str, Any]],
    *,
    embedder: SemanticEmbedder | None = None,
    max_sentences: int = 3,
) -> Dict[str, Any]:
    """Generate a grounded extractive answer with citations from retrieved RAG passages."""
    q = (question or "").strip()
    if not q or not passages:
        return {
            "question": q,
            "answer": "No relevant passages were found in the indexed corpus.",
            "confidence": 0.0,
            "intent": _detect_question_intent(q),
            "citations": [],
        }

    emb = embedder or SemanticEmbedder()
    q_vec = emb.embed(q)
    q_terms = {t.lower() for t in _WORD_RE.findall(q) if len(t) >= 2 and t.lower() not in _STOPWORDS}
    intent = _detect_question_intent(q)

    candidates: List[Dict[str, Any]] = []
    for p_idx, passage in enumerate(passages):
        text = passage.get("text") or passage.get("snippet") or ""
        p_score = float(passage.get("score", 0.0))
        sents = [re.sub(r"\s+", " ", s).strip() for s in _SENT_SPLIT_RE.split(text) if len(s.strip()) >= 12]
        if not sents and text.strip():
            sents = [re.sub(r"\s+", " ", text).strip()]

        for sent in sents:
            s_terms = {t.lower() for t in _WORD_RE.findall(sent) if len(t) >= 2 and t.lower() not in _STOPWORDS}
            overlap = len(q_terms & s_terms) / max(1, len(q_terms)) if q_terms else 0.0
            sem = max(0.0, cosine_similarity(q_vec, emb.embed(sent)))

            intent_bonus = 0.0
            if intent == "money" and re.search(r"[\$\€\£\₹\¥]\s*\d|\d+[.,]\d{2}\s*(?:USD|EUR|GBP|INR)?", sent, re.I):
                intent_bonus = 0.25
            elif intent == "date" and re.search(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\b", sent):
                intent_bonus = 0.25
            elif intent == "identifier" and re.search(r"@|https?://|10\.\d{4,9}/|arXiv:|INV[-#]|[A-Z]{2}\d{2}[A-Z0-9]{11,}", sent, re.I):
                intent_bonus = 0.25
            elif intent == "person_org" and re.search(r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b", sent):
                intent_bonus = 0.15

            rank_decay = 1.0 / (1.0 + 0.15 * p_idx)
            score = (0.45 * sem + 0.40 * overlap + intent_bonus + 0.15 * min(1.0, p_score)) * rank_decay
            candidates.append(
                {
                    "sentence": sent,
                    "score": round(score, 4),
                    "doc_id": passage.get("doc_id"),
                    "file_name": passage.get("file_name"),
                    "chunk_id": passage.get("chunk_id"),
                    "section_path": passage.get("section_path", []),
                }
            )

    candidates.sort(key=lambda c: c["score"], reverse=True)
    selected: List[Dict[str, Any]] = []
    seen_sents: set[str] = set()
    for cand in candidates:
        norm = cand["sentence"].lower()
        if norm in seen_sents:
            continue
        seen_sents.add(norm)
        selected.append(cand)
        if len(selected) >= max_sentences:
            break

    if not selected:
        return {
            "question": q,
            "answer": "No grounded answer sentence could be extracted.",
            "confidence": 0.0,
            "intent": intent,
            "citations": [],
        }

    answer_text = " ".join(c["sentence"] for c in selected)
    top_conf = min(0.99, round(selected[0]["score"], 4))
    return {
        "question": q,
        "answer": answer_text,
        "confidence": top_conf,
        "intent": intent,
        "citations": [
            {
                "doc_id": c["doc_id"],
                "file_name": c["file_name"],
                "chunk_id": c["chunk_id"],
                "section_path": c["section_path"],
                "sentence": c["sentence"],
                "score": c["score"],
            }
            for c in selected
        ],
    }
