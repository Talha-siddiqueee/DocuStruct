"""Scientific NLP, information-theoretic, graph-centrality, and RAG chunking engine.

Implements deterministic, reproducible mathematical algorithms with zero
external LLM API dependencies:
  - Shannon lexical entropy, Guiraud's Root TTR, Hapax Legomena ratio
  - Flesch Reading Ease, Flesch-Kincaid Grade Level, Coleman-Liau, ARI
  - Calibrated softmax zero-shot document archetype classifier
  - TextRank (PageRank over word co-occurrence & sentence similarity graphs)
  - Entity & Concept Co-occurrence Knowledge Graph with topology metrics
  - Structure-aware hierarchical semantic chunking for RAG pipelines
  - Composite Extraction Fidelity Score
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from core.schema import DocumentBlock, ExtractedTable


_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n{2,}")
_VOWEL_GROUP_RE = re.compile(r"[aeiouy]+", re.IGNORECASE)

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can",
        "could", "did", "do", "does", "done", "for", "from", "had", "has", "have",
        "he", "her", "here", "hers", "him", "his", "how", "i", "if", "in", "into",
        "is", "it", "its", "just", "may", "me", "might", "more", "most", "must",
        "my", "no", "not", "of", "on", "or", "other", "our", "out", "over", "own",
        "same", "she", "should", "so", "some", "such", "than", "that", "the",
        "their", "them", "then", "there", "these", "they", "this", "those", "through",
        "to", "too", "under", "up", "very", "was", "we", "were", "what", "when",
        "where", "which", "while", "who", "will", "with", "would", "you", "your",
    }
)

_ARCHETYPE_LEXICONS: Dict[str, Dict[str, float]] = {
    "invoice_financial": {
        "invoice": 3.0, "subtotal": 2.8, "total": 1.6, "tax": 2.2, "vat": 2.5,
        "gst": 2.5, "due": 1.8, "amount": 1.8, "billing": 2.4, "payment": 2.0,
        "receipt": 2.5, "balance": 1.7, "qty": 2.2, "price": 1.8, "discount": 1.8,
        "account": 1.2, "remittance": 2.6, "inv": 2.0, "iban": 2.8, "net": 1.6,
        "gross": 1.8, "worth": 1.8, "seller": 1.8, "issued": 1.4, "remit": 2.4,
    },
    "scientific_paper": {
        "abstract": 3.2, "introduction": 1.2, "methodology": 2.8, "methods": 1.8,
        "results": 1.3, "discussion": 1.5, "conclusion": 1.6, "references": 2.0,
        "experiment": 2.4, "experiments": 2.4, "hypothesis": 3.0, "dataset": 2.0,
        "algorithm": 2.0, "figure": 1.0, "theorem": 3.0, "arxiv": 3.2, "doi": 3.0,
        "empirical": 2.4, "baseline": 2.2, "ablation": 2.8, "et": 0.6, "al": 0.6,
    },
    "resume_cv": {
        "experience": 2.4, "education": 2.5, "skills": 2.6, "summary": 1.5,
        "projects": 2.0, "certifications": 2.5, "university": 2.0, "bachelor": 2.4,
        "master": 2.0, "curriculum": 2.6, "resume": 2.8, "internship": 2.2,
        "achievements": 2.2, "languages": 1.6, "linkedin": 2.4, "github": 2.0,
    },
    "legal_contract": {
        "agreement": 2.5, "hereinafter": 3.2, "whereas": 3.0, "clause": 2.5,
        "liability": 2.6, "indemnify": 3.0, "indemnification": 3.0, "jurisdiction": 2.8,
        "governing": 2.4, "confidential": 2.2, "termination": 2.2, "party": 1.6,
        "parties": 2.0, "obligations": 2.2, "warranty": 2.2, "warranties": 2.4,
        "arbitration": 2.8, "signature": 1.8, "pursuant": 2.8, "covenant": 2.8,
        "covenants": 2.8, "notwithstanding": 2.8, "provision": 2.4, "provisions": 2.4,
        "borrower": 2.8, "lender": 2.6, "purchaser": 2.6, "subsidiary": 2.2,
        "subsidiaries": 2.4, "closing": 1.8, "amendment": 2.4, "waiver": 2.6,
        "severability": 3.0, "counterparts": 2.8, "successors": 2.4, "assigns": 2.2,
        "remedies": 2.4, "breach": 2.6, "representations": 2.4, "thereof": 2.4,
        "hereof": 2.6, "hereto": 2.6, "herein": 2.2, "statute": 2.4,
        "compliance": 1.8, "participant": 1.8, "shares": 2.2, "escrow": 2.6,
        "schedule": 1.6, "article": 1.8,
    },
    "tabular_dataset": {
        "sheet": 2.0, "row": 1.6, "column": 1.8, "salary": 1.6, "department": 1.6,
        "csv": 2.4, "dataset": 2.2, "records": 1.8, "metrics": 1.6, "mean": 1.4,
    },
    "technical_specification": {
        "architecture": 2.4, "api": 2.4, "endpoint": 2.5, "schema": 2.4,
        "configuration": 2.2, "protocol": 2.3, "deployment": 2.2, "latency": 2.2,
        "throughput": 2.2, "module": 1.8, "pipeline": 2.0, "specification": 2.6,
        "requirements": 1.6, "authentication": 2.2, "parameters": 2.0,
        "python": 2.2, "pep": 2.4, "syntax": 2.2, "function": 1.8, "functions": 1.8,
        "class": 1.6, "classes": 1.8, "documentation": 2.0, "usage": 1.8,
        "install": 2.0, "json": 2.2, "http": 2.2, "rest": 2.0, "cli": 2.2,
        "server": 1.8, "framework": 2.0, "code": 1.8, "deprecated": 2.2,
        "whitespace": 2.2, "indentation": 2.4, "convention": 2.0, "conventions": 2.0,
        "coding": 2.0, "interface": 1.8, "implementation": 1.8, "docstring": 2.6,
        "annotations": 2.0, "async": 2.2,
    },
}


def _count_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    groups = _VOWEL_GROUP_RE.findall(w)
    count = len(groups)
    if w.endswith("e") and not w.endswith(("le", "ye")) and count > 1:
        count -= 1
    return max(1, count)


def _pagerank(adj: Dict[int, Dict[int, float]], damping: float = 0.85, max_iter: int = 40, tol: float = 1e-5) -> Dict[int, float]:
    """Deterministic weighted PageRank via power iteration."""
    nodes = list(adj.keys())
    n = len(nodes)
    if n == 0:
        return {}
    scores = {u: 1.0 / n for u in nodes}
    out_sums = {u: sum(adj[u].values()) for u in nodes}

    for _ in range(max_iter):
        next_scores: Dict[int, float] = {}
        diff = 0.0
        for u in nodes:
            rank_sum = 0.0
            for v, weight in adj[u].items():
                denom = out_sums.get(v, 0.0)
                if denom > 0:
                    rank_sum += scores[v] * (weight / denom)
            new_val = (1.0 - damping) / n + damping * rank_sum
            diff += abs(new_val - scores[u])
            next_scores[u] = new_val
        scores = next_scores
        if diff < tol:
            break
    return scores


class ScientificAnalyzer:
    """Runs quantitative NLP, graph analysis, classification, and chunking on cleaned document text."""

    @staticmethod
    def compute_lexical_metrics(text: str) -> Dict[str, Any]:
        """Compute Shannon entropy, richness indices, readability scores, and char composition."""
        src = text or ""
        tokens = [t.lower() for t in _WORD_RE.findall(src)]
        n_tokens = len(tokens)
        vocab = Counter(tokens)
        v_size = len(vocab)

        sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(src) if len(s.strip()) > 0]
        n_sentences = max(1, len(sentences)) if n_tokens > 0 else 0

        if n_tokens > 0:
            entropy = -sum((cnt / n_tokens) * math.log2(cnt / n_tokens) for cnt in vocab.values())
            max_entropy = math.log2(v_size) if v_size > 1 else 1.0
            norm_entropy = entropy / max_entropy if v_size > 1 else 0.0
            ttr = v_size / n_tokens
            guiraud_rttr = v_size / math.sqrt(n_tokens)
            hapax_count = sum(1 for cnt in vocab.values() if cnt == 1)
            hapax_ratio = hapax_count / v_size if v_size > 0 else 0.0

            syllables = sum(_count_syllables(t) for t in tokens)
            words_per_sent = n_tokens / max(1, n_sentences)
            syll_per_word = syllables / n_tokens
            chars_in_words = sum(len(t) for t in tokens)
            chars_per_word = chars_in_words / n_tokens

            flesch_ease = 206.835 - 1.015 * words_per_sent - 84.6 * syll_per_word
            fk_grade = 0.39 * words_per_sent + 11.8 * syll_per_word - 15.59
            ari = 4.71 * chars_per_word + 0.5 * words_per_sent - 21.43
            coleman_liau = 0.0588 * (chars_per_word * 100.0) - 0.296 * ((n_sentences / n_tokens) * 100.0) - 15.8
        else:
            entropy = norm_entropy = ttr = guiraud_rttr = hapax_ratio = 0.0
            flesch_ease = fk_grade = ari = coleman_liau = 0.0
            words_per_sent = syll_per_word = 0.0

        total_chars = len(src)
        alpha_c = sum(1 for c in src if c.isalpha())
        digit_c = sum(1 for c in src if c.isdigit())
        space_c = sum(1 for c in src if c.isspace())
        punct_c = max(0, total_chars - alpha_c - digit_c - space_c)

        return {
            "token_count": n_tokens,
            "vocabulary_size": v_size,
            "sentence_count": n_sentences,
            "avg_sentence_length_words": round(words_per_sent, 2),
            "avg_syllables_per_word": round(syll_per_word, 2),
            "shannon_entropy_bits": round(entropy, 4),
            "normalized_entropy": round(norm_entropy, 4),
            "type_token_ratio": round(ttr, 4),
            "guiraud_root_ttr": round(guiraud_rttr, 4),
            "hapax_legomena_ratio": round(hapax_ratio, 4),
            "readability": {
                "flesch_reading_ease": round(flesch_ease, 2),
                "flesch_kincaid_grade": round(max(0.0, fk_grade), 2),
                "automated_readability_index": round(max(0.0, ari), 2),
                "coleman_liau_index": round(max(0.0, coleman_liau), 2),
            },
            "character_profile": {
                "alpha_ratio": round(alpha_c / total_chars, 4) if total_chars else 0.0,
                "digit_ratio": round(digit_c / total_chars, 4) if total_chars else 0.0,
                "punctuation_ratio": round(punct_c / total_chars, 4) if total_chars else 0.0,
                "whitespace_ratio": round(space_c / total_chars, 4) if total_chars else 0.0,
            },
        }

    @staticmethod
    def classify_document(
        text: str,
        *,
        file_extension: str = "",
        entities: Optional[Dict[str, Any]] = None,
        tables: Optional[List[ExtractedTable]] = None,
    ) -> Dict[str, Any]:
        """Calibrated zero-shot archetype classification combining lexical and structural evidence."""
        tokens = Counter(t.lower() for t in _WORD_RE.findall(text or ""))
        scores: Dict[str, float] = {arch: 0.4 for arch in _ARCHETYPE_LEXICONS}
        scores["general_document"] = 1.2

        for arch, lexicon in _ARCHETYPE_LEXICONS.items():
            for kw, weight in lexicon.items():
                freq = tokens.get(kw, 0)
                if freq > 0:
                    # Sublinear TF saturation
                    scores[arch] += weight * (1.0 + math.log1p(freq))

        entities = entities or {}
        tables = tables or []
        if file_extension in {".xlsx", ".xlsm", ".csv", ".tsv"}:
            scores["tabular_dataset"] += 6.5
        if tables:
            scores["tabular_dataset"] += 1.5 * min(3, len(tables))
        if entities.get("monetary_amounts"):
            scores["invoice_financial"] += 2.6
        if entities.get("identifiers", {}).get("reference_ids"):
            scores["invoice_financial"] += 2.2
        if entities.get("identifiers", {}).get("ibans"):
            scores["invoice_financial"] += 2.6
        if entities.get("identifiers", {}).get("dois") or entities.get("identifiers", {}).get("arxiv_ids"):
            scores["scientific_paper"] += 4.5
        if entities.get("emails") and entities.get("phone_numbers"):
            scores["resume_cv"] += 1.2

        # Softmax calibration
        max_s = max(scores.values())
        exps = {k: math.exp((v - max_s) * 0.7) for k, v in scores.items()}
        z = sum(exps.values()) or 1.0
        probs = {k: round(v / z, 4) for k, v in sorted(exps.items(), key=lambda kv: kv[1], reverse=True)}
        top_label = next(iter(probs))
        return {
            "predicted_domain": top_label,
            "confidence": probs[top_label],
            "probabilities": probs,
        }

    @staticmethod
    def extract_keyphrases_and_summary(
        text: str,
        *,
        top_k_phrases: int = 10,
        top_k_sentences: int = 3,
    ) -> Dict[str, Any]:
        """Run TextRank over word co-occurrence and sentence similarity graphs."""
        src = text or ""
        raw_tokens = _WORD_RE.findall(src)
        content_tokens = [t.lower() for t in raw_tokens if len(t) >= 3 and t.lower() not in _STOPWORDS]

        # 1. Word co-occurrence graph (window=4)
        vocab = sorted(set(content_tokens))
        idx_map = {w: i for i, w in enumerate(vocab)}
        w_adj: Dict[int, Dict[int, float]] = {i: defaultdict(float) for i in range(len(vocab))}

        win = 4
        for i in range(len(content_tokens)):
            u = idx_map[content_tokens[i]]
            for j in range(i + 1, min(i + win, len(content_tokens))):
                v = idx_map[content_tokens[j]]
                if u != v:
                    w_adj[u][v] += 1.0
                    w_adj[v][u] += 1.0

        word_ranks = _pagerank(w_adj)
        word_score = {vocab[i]: score for i, score in word_ranks.items()}

        # Score 1- to 3-word candidate phrases bounded by stopwords/punctuation
        phrase_scores: Dict[str, float] = {}
        phrase_counts: Counter = Counter()
        cur_phrase: List[str] = []
        for tok in raw_tokens:
            low = tok.lower()
            if len(low) >= 3 and low not in _STOPWORDS:
                cur_phrase.append(low)
            else:
                if cur_phrase:
                    for n in range(1, min(4, len(cur_phrase) + 1)):
                        for s_i in range(len(cur_phrase) - n + 1):
                            ngram = " ".join(cur_phrase[s_i : s_i + n])
                            phrase_counts[ngram] += 1
                            score = sum(word_score.get(w, 0.0) for w in cur_phrase[s_i : s_i + n])
                            # Slight boost for concise multi-word concepts
                            if n > 1:
                                score *= 1.15
                            phrase_scores[ngram] = max(phrase_scores.get(ngram, 0.0), score)
                    cur_phrase.clear()
        if cur_phrase:
            for n in range(1, min(4, len(cur_phrase) + 1)):
                for s_i in range(len(cur_phrase) - n + 1):
                    ngram = " ".join(cur_phrase[s_i : s_i + n])
                    phrase_counts[ngram] += 1
                    score = sum(word_score.get(w, 0.0) for w in cur_phrase[s_i : s_i + n])
                    if n > 1:
                        score *= 1.15
                    phrase_scores[ngram] = max(phrase_scores.get(ngram, 0.0), score)

        ranked_phrases = sorted(phrase_scores.items(), key=lambda kv: kv[1], reverse=True)
        # Filter redundant sub-grams if a higher-scoring super-gram already covers them
        selected_phrases: List[Dict[str, Any]] = []
        for phrase, score in ranked_phrases:
            if len(selected_phrases) >= top_k_phrases:
                break
            if any(phrase != existing["phrase"] and phrase in existing["phrase"] for existing in selected_phrases):
                continue
            selected_phrases.append(
                {
                    "phrase": phrase,
                    "score": round(score, 5),
                    "frequency": phrase_counts[phrase],
                }
            )

        # 2. Extractive Sentence Summarization via TextRank
        sentences = [re.sub(r"\s+", " ", s).strip() for s in _SENTENCE_SPLIT_RE.split(src)]
        sentences = [s for s in sentences if len(_WORD_RE.findall(s)) >= 4]
        sent_sets = [
            {t.lower() for t in _WORD_RE.findall(s) if len(t) >= 3 and t.lower() not in _STOPWORDS}
            for s in sentences
        ]

        summary_sentences: List[Dict[str, Any]] = []
        if sentences:
            if len(sentences) <= top_k_sentences:
                summary_sentences = [
                    {"index": i, "text": s, "salience": round(1.0 / len(sentences), 4)}
                    for i, s in enumerate(sentences)
                ]
            else:
                s_adj: Dict[int, Dict[int, float]] = {i: defaultdict(float) for i in range(len(sentences))}
                for i in range(len(sentences)):
                    si = sent_sets[i]
                    if not si:
                        continue
                    for j in range(i + 1, len(sentences)):
                        sj = sent_sets[j]
                        if not sj:
                            continue
                        overlap = len(si & sj)
                        if overlap > 0:
                            sim = overlap / (math.log1p(len(si)) + math.log1p(len(sj)) + 1e-6)
                            s_adj[i][j] = sim
                            s_adj[j][i] = sim
                s_ranks = _pagerank(s_adj)
                top_indices = sorted(
                    sorted(range(len(sentences)), key=lambda idx: s_ranks.get(idx, 0.0), reverse=True)[:top_k_sentences]
                )
                summary_sentences = [
                    {"index": idx, "text": sentences[idx], "salience": round(s_ranks.get(idx, 0.0), 4)}
                    for idx in top_indices
                ]

        return {
            "keyphrases": selected_phrases,
            "extractive_summary": summary_sentences,
        }

    @staticmethod
    def build_knowledge_graph(
        text: str,
        entities: Dict[str, Any],
        keyphrases: List[Dict[str, Any]],
        blocks: Optional[List[DocumentBlock]] = None,
    ) -> Dict[str, Any]:
        """Construct an entity & concept co-occurrence graph with centrality metrics."""
        node_types: Dict[str, str] = {}

        for email in entities.get("emails", [])[:8]:
            node_types[email] = "email"
        for dt in entities.get("dates", [])[:8]:
            label = dt.get("iso_8601") or dt.get("raw")
            if label:
                node_types[label] = "date"
        for amt in entities.get("monetary_amounts", [])[:8]:
            node_types[amt["raw"]] = "money"
        for ref in entities.get("identifiers", {}).get("reference_ids", [])[:8]:
            node_types[ref] = "identifier"
        for iban in entities.get("identifiers", {}).get("ibans", [])[:4]:
            node_types[iban] = "identifier"
        for doi in entities.get("identifiers", {}).get("dois", [])[:6]:
            node_types[doi] = "doi"
        for arxiv in entities.get("identifiers", {}).get("arxiv_ids", [])[:4]:
            node_types[arxiv] = "arxiv"
        for kp in keyphrases[:10]:
            node_types.setdefault(kp["phrase"], "concept")

        if blocks:
            for blk in blocks:
                if blk.block_type in {"title", "heading"} and len(blk.text) <= 60:
                    clean_sec = re.sub(r"\s+", " ", blk.text.strip())
                    if clean_sec:
                        node_types.setdefault(clean_sec, "section")

        nodes = list(node_types.keys())
        if not nodes:
            return {
                "nodes": [],
                "edges": [],
                "metrics": {"node_count": 0, "edge_count": 0, "density": 0.0, "connected_components": 0},
            }

        # Segment document into sentence- and paragraph-level sliding co-occurrence windows
        raw_units = [w.strip() for w in re.split(r"\n{2,}|(?<=[.!?])\s+", text or "") if w.strip()]
        windows: List[str] = list(raw_units)
        for idx in range(len(raw_units) - 1):
            windows.append(f"{raw_units[idx]} {raw_units[idx + 1]}")

        edge_weights: Counter = Counter()
        node_hits: Counter = Counter()
        node_tokens = {
            nd: {t.lower() for t in _WORD_RE.findall(nd) if len(t) >= 3 and t.lower() not in _STOPWORDS}
            for nd in nodes
        }

        for win_txt in windows:
            w_low = win_txt.lower()
            w_toks = {t.lower() for t in _WORD_RE.findall(w_low)}
            present = []
            for nd in nodes:
                if nd.lower() in w_low:
                    present.append(nd)
                elif node_types[nd] in {"concept", "section"} and len(node_tokens[nd]) >= 2 and node_tokens[nd].issubset(w_toks):
                    present.append(nd)
            for nd in present:
                node_hits[nd] += 1
            for i in range(len(present)):
                for j in range(i + 1, len(present)):
                    a, b = sorted((present[i], present[j]))
                    edge_weights[(a, b)] += 1

        degree_w: Counter = Counter()
        edges_out: List[Dict[str, Any]] = []
        for (src, dst), weight in edge_weights.most_common(60):
            degree_w[src] += weight
            degree_w[dst] += weight
            edges_out.append({"source": src, "target": dst, "weight": weight})

        # Connected components via BFS
        adj_map: Dict[str, List[str]] = defaultdict(list)
        for e in edges_out:
            adj_map[e["source"]].append(e["target"])
            adj_map[e["target"]].append(e["source"])
        visited: set[str] = set()
        components = 0
        for nd in nodes:
            if nd in visited:
                continue
            components += 1
            queue = [nd]
            visited.add(nd)
            while queue:
                cur = queue.pop()
                for nxt in adj_map[cur]:
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append(nxt)

        n_cnt = len(nodes)
        e_cnt = len(edges_out)
        max_edges = n_cnt * (n_cnt - 1) / 2
        density = round(e_cnt / max_edges, 4) if max_edges > 0 else 0.0

        nodes_out = sorted(
            [
                {
                    "id": nd,
                    "type": node_types[nd],
                    "mentions": node_hits[nd],
                    "weighted_degree": degree_w[nd],
                }
                for nd in nodes
            ],
            key=lambda x: (x["weighted_degree"], x["mentions"]),
            reverse=True,
        )

        return {
            "nodes": nodes_out,
            "edges": edges_out,
            "metrics": {
                "node_count": n_cnt,
                "edge_count": e_cnt,
                "density": density,
                "connected_components": components,
            },
        }

    @staticmethod
    def build_semantic_chunks(
        blocks: List[DocumentBlock],
        *,
        fallback_text: str = "",
        target_tokens: int = 220,
    ) -> List[Dict[str, Any]]:
        """Generate structure-aware hierarchical chunks suitable for RAG indexing."""
        if not blocks and fallback_text.strip():
            blocks = [
                DocumentBlock(
                    block_id="blk-0001",
                    block_type="paragraph",
                    text=p.strip(),
                    reading_order=i,
                )
                for i, p in enumerate(re.split(r"\n{2,}", fallback_text.strip()))
                if p.strip()
            ]

        chunks: List[Dict[str, Any]] = []
        section_stack: List[Tuple[int, str]] = []
        buf_texts: List[str] = []
        buf_pages: List[int] = []
        buf_block_ids: List[str] = []
        buf_tokens = 0

        def flush_chunk(chunk_type: str = "prose") -> None:
            nonlocal buf_tokens
            if not buf_texts:
                return
            joined = "\n\n".join(buf_texts).strip()
            if not joined:
                buf_texts.clear()
                buf_pages.clear()
                buf_block_ids.clear()
                buf_tokens = 0
                return
            sec_path = [title for _, title in section_stack]
            cid = hashlib.sha256(f"{len(chunks)}:{joined}".encode("utf-8")).hexdigest()[:16]
            chunks.append(
                {
                    "chunk_id": f"chk-{len(chunks) + 1:03d}-{cid}",
                    "chunk_type": chunk_type,
                    "section_path": sec_path,
                    "pages": sorted(set(buf_pages)),
                    "block_ids": list(buf_block_ids),
                    "estimated_tokens": max(1, len(joined.split())),
                    "character_count": len(joined),
                    "text": joined,
                }
            )
            buf_texts.clear()
            buf_pages.clear()
            buf_block_ids.clear()
            buf_tokens = 0

        for blk in blocks:
            if blk.block_type in {"header", "footer"}:
                continue
            if blk.block_type in {"title", "heading"}:
                flush_chunk()
                lvl = 0 if blk.block_type == "title" else max(1, int(blk.level or 1))
                while section_stack and section_stack[-1][0] >= lvl:
                    section_stack.pop()
                section_stack.append((lvl, blk.text.strip()))
                continue

            if blk.block_type == "table":
                flush_chunk()
                tbl_lines = blk.text.splitlines()
                if (
                    len(blk.text.split()) > target_tokens
                    and len(tbl_lines) >= 4
                    and tbl_lines[0].lstrip().startswith("|")
                    and tbl_lines[1].lstrip().startswith("|")
                ):
                    header_lines = tbl_lines[:2]
                    header_tokens = sum(len(ln.split()) for ln in header_lines)
                    row_buf: List[str] = []
                    row_toks = 0
                    for rline in tbl_lines[2:]:
                        rt = len(rline.split())
                        if row_buf and header_tokens + row_toks + rt > target_tokens:
                            buf_texts.append("\n".join(header_lines + row_buf))
                            if blk.page is not None:
                                buf_pages.append(blk.page)
                            buf_block_ids.append(blk.block_id)
                            flush_chunk(chunk_type="table")
                            row_buf = []
                            row_toks = 0
                        row_buf.append(rline)
                        row_toks += rt
                    if row_buf:
                        buf_texts.append("\n".join(header_lines + row_buf))
                        if blk.page is not None:
                            buf_pages.append(blk.page)
                        buf_block_ids.append(blk.block_id)
                        flush_chunk(chunk_type="table")
                else:
                    buf_texts.append(blk.text)
                    if blk.page is not None:
                        buf_pages.append(blk.page)
                    buf_block_ids.append(blk.block_id)
                    flush_chunk(chunk_type="table")
                continue

            tok_est = len(blk.text.split())
            if tok_est > target_tokens and blk.block_type in {"paragraph", "ocr_line"}:
                flush_chunk()
                # Split oversized paragraph on sentence boundaries to honor target_tokens
                sents = [s.strip() for s in _SENTENCE_SPLIT_RE.split(blk.text) if s.strip()]
                for sent in sents:
                    s_tok = len(sent.split())
                    if buf_tokens > 0 and buf_tokens + s_tok > target_tokens:
                        flush_chunk()
                    buf_texts.append(sent)
                    if blk.page is not None:
                        buf_pages.append(blk.page)
                    buf_block_ids.append(blk.block_id)
                    buf_tokens += s_tok
                continue

            if buf_tokens > 0 and buf_tokens + tok_est > target_tokens:
                flush_chunk()

            buf_texts.append(blk.text)
            if blk.page is not None:
                buf_pages.append(blk.page)
            buf_block_ids.append(blk.block_id)
            buf_tokens += tok_est

        flush_chunk()
        return chunks

    @staticmethod
    def compute_quality_score(
        *,
        cleaned_text: str,
        signature_match: bool,
        blocks: List[DocumentBlock],
        tables: List[ExtractedTable],
        entities: Dict[str, Any],
        ocr_confidence: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute interpretable [0, 1] Extraction Fidelity Score across 4 orthogonal axes."""
        src = cleaned_text or ""
        n_chars = len(src)
        if n_chars > 0:
            printable = sum(1 for c in src if c.isprintable() or c in "\n\t")
            text_integrity = (printable / n_chars) * (1.0 if signature_match else 0.85)
        else:
            text_integrity = 0.0

        ocr_score = min(1.0, max(0.0, ocr_confidence / 100.0)) if ocr_confidence is not None else 1.0

        has_headings = any(b.block_type in {"title", "heading"} for b in blocks)
        has_tables = len(tables) > 0
        has_kvs = bool(entities.get("key_value_pairs"))
        richness_pts = 0.35 + (0.25 if len(blocks) >= 2 else 0.0) + (0.15 if has_headings else 0.0) + (0.15 if has_tables else 0.0) + (0.10 if has_kvs else 0.0)
        structural_richness = min(1.0, richness_pts)

        ent_count = int(entities.get("total_entities", 0))
        info_density = min(1.0, 0.3 + 0.14 * min(5, ent_count)) if n_chars > 0 else 0.0

        overall = (
            0.35 * text_integrity
            + 0.25 * ocr_score
            + 0.20 * structural_richness
            + 0.20 * info_density
        )
        grade = "A" if overall >= 0.85 else "B" if overall >= 0.7 else "C" if overall >= 0.5 else "D"

        return {
            "overall_fidelity": round(overall, 4),
            "grade": grade,
            "breakdown": {
                "text_integrity": round(text_integrity, 4),
                "ocr_confidence": round(ocr_score, 4),
                "structural_richness": round(structural_richness, 4),
                "information_density": round(info_density, 4),
            },
        }
