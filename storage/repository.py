"""SQLite Corpus Repository with SHA-256 deduplication, BM25 search, entity linking, and diff."""

from __future__ import annotations

import difflib
import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from ml.clustering import cluster_documents, detect_anomalies
from ml.embeddings import (
    SemanticEmbedder,
    answer_question_over_passages,
    cosine_similarity,
)


_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
DEFAULT_DB_PATH = Path("output") / "docustruct_corpus.db"
_EMBEDDER = SemanticEmbedder(dim=192)


def _tokenize(text: str) -> List[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "")]


class CorpusRepository:
    """Persists extracted DocumentIR payloads and powers cross-document retrieval & diff."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sha256 TEXT NOT NULL UNIQUE,
                    file_name TEXT NOT NULL,
                    file_extension TEXT NOT NULL,
                    document_type TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    fidelity_score REAL NOT NULL,
                    fidelity_grade TEXT NOT NULL,
                    total_entities INTEGER NOT NULL,
                    total_tables INTEGER NOT NULL,
                    total_chunks INTEGER NOT NULL,
                    processing_time_ms REAL NOT NULL,
                    created_at_utc TEXT NOT NULL,
                    result_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    chunk_id TEXT NOT NULL,
                    chunk_type TEXT NOT NULL,
                    section_path TEXT NOT NULL,
                    text TEXT NOT NULL,
                    token_count INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    entity_type TEXT NOT NULL,
                    entity_value TEXT NOT NULL,
                    normalized_value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunk_embeddings (
                    chunk_row_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
                    doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    vector_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_docs_sha ON documents(sha256);
                CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
                CREATE INDEX IF NOT EXISTS idx_entities_norm ON entities(entity_type, normalized_value);
                CREATE INDEX IF NOT EXISTS idx_chunk_emb_doc ON chunk_embeddings(doc_id);
                """
            )

    @staticmethod
    def _extract_indexable_entities(ir: Dict[str, Any]) -> List[tuple[str, str, str]]:
        ent = ir.get("entities", {})
        rows: List[tuple[str, str, str]] = []
        for email in ent.get("emails", []):
            rows.append(("email", email, email.lower()))
        for phone in ent.get("phone_numbers", []):
            digits = re.sub(r"\D", "", phone)
            rows.append(("phone", phone, digits))
        for d in ent.get("dates", []):
            norm = d.get("iso_8601") or d.get("raw", "")
            rows.append(("date", d.get("raw", ""), norm))
        for m in ent.get("monetary_amounts", []):
            rows.append(("money", m.get("raw", ""), f"{m.get('currency', '')}:{m.get('value', '')}"))
        for url in ent.get("urls", []):
            rows.append(("url", url, url.lower()))
        ids = ent.get("identifiers", {})
        for doi in ids.get("dois", []):
            rows.append(("doi", doi, doi.lower()))
        for arxiv in ids.get("arxiv_ids", []):
            rows.append(("arxiv", arxiv, arxiv.lower()))
        for ref in ids.get("reference_ids", []):
            rows.append(("reference_id", ref, ref.upper()))
        for iban in ids.get("ibans", []):
            rows.append(("iban", iban, iban.upper()))
        return rows

    def save_extraction(self, result: Dict[str, Any]) -> int:
        """Upsert an extraction result by SHA-256 and index its chunks and entities."""
        ir = result["ir"]
        prov = ir["provenance"]
        summary = result["summary"]
        sha256 = prov["sha256"]
        now_utc = datetime.now(timezone.utc).isoformat()
        serialized = json.dumps(result, ensure_ascii=False, default=str)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    sha256, file_name, file_extension, document_type, domain,
                    fidelity_score, fidelity_grade, total_entities, total_tables,
                    total_chunks, processing_time_ms, created_at_utc, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sha256) DO UPDATE SET
                    file_name=excluded.file_name,
                    file_extension=excluded.file_extension,
                    document_type=excluded.document_type,
                    domain=excluded.domain,
                    fidelity_score=excluded.fidelity_score,
                    fidelity_grade=excluded.fidelity_grade,
                    total_entities=excluded.total_entities,
                    total_tables=excluded.total_tables,
                    total_chunks=excluded.total_chunks,
                    processing_time_ms=excluded.processing_time_ms,
                    created_at_utc=excluded.created_at_utc,
                    result_json=excluded.result_json
                """,
                (
                    sha256,
                    result["file_name"],
                    result["file_extension"],
                    result["document_type"],
                    summary["domain"],
                    float(summary["fidelity_score"]),
                    summary["fidelity_grade"],
                    int(summary["total_entities"]),
                    int(summary["total_tables"]),
                    int(summary["total_chunks"]),
                    float(summary["processing_time_ms"]),
                    now_utc,
                    serialized,
                ),
            )
            row = conn.execute("SELECT id FROM documents WHERE sha256 = ?", (sha256,)).fetchone()
            doc_id = int(row["id"])

            conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM entities WHERE doc_id = ?", (doc_id,))

            for chk in ir.get("chunks", []):
                cur = conn.execute(
                    """
                    INSERT INTO chunks (doc_id, chunk_id, chunk_type, section_path, text, token_count)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc_id,
                        chk["chunk_id"],
                        chk["chunk_type"],
                        json.dumps(chk.get("section_path", [])),
                        chk["text"],
                        int(chk.get("estimated_tokens", 1)),
                    ),
                )
                chunk_row_id = int(cur.lastrowid)
                vec = _EMBEDDER.embed(chk["text"])
                conn.execute(
                    """
                    INSERT INTO chunk_embeddings (chunk_row_id, doc_id, vector_json)
                    VALUES (?, ?, ?)
                    """,
                    (chunk_row_id, doc_id, json.dumps(vec)),
                )

            for etype, eval_raw, eval_norm in self._extract_indexable_entities(ir):
                conn.execute(
                    """
                    INSERT INTO entities (doc_id, entity_type, entity_value, normalized_value)
                    VALUES (?, ?, ?, ?)
                    """,
                    (doc_id, etype, eval_raw, eval_norm),
                )

        return doc_id

    def get_by_sha256(self, sha256: str) -> Optional[Dict[str, Any]]:
        """Retrieve cached extraction payload by cryptographic SHA-256 digest."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, created_at_utc, result_json FROM documents WHERE sha256 = ?",
                (sha256,),
            ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["result_json"])
        payload["cache_hit"] = True
        payload["doc_id"] = int(row["id"])
        payload["cached_at_utc"] = row["created_at_utc"]
        return payload

    def list_documents(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, sha256, file_name, file_extension, document_type, domain,
                       fidelity_score, fidelity_grade, total_entities, total_tables,
                       total_chunks, processing_time_ms, created_at_utc
                FROM documents
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_document(self, doc_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT id, result_json FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            return None
        payload = json.loads(row["result_json"])
        payload["doc_id"] = int(row["id"])
        return payload

    def delete_document(self, doc_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            return cur.rowcount > 0

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM documents")

    def search_bm25(self, query: str, *, top_k: int = 10, k1: float = 1.5, b: float = 0.75) -> List[Dict[str, Any]]:
        """Rank persisted RAG chunks across all documents using Okapi BM25."""
        q_terms = list(dict.fromkeys(_tokenize(query)))
        if not q_terms:
            return []

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.doc_id, c.chunk_id, c.chunk_type, c.section_path, c.text,
                       d.file_name, d.domain, d.fidelity_grade
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                """
            ).fetchall()

        if not rows:
            return []

        corpus_tokens = [_tokenize(r["text"]) for r in rows]
        n_docs = len(corpus_tokens)
        avg_dl = sum(len(toks) for toks in corpus_tokens) / max(1, n_docs)

        df: Counter = Counter()
        tf_list: List[Counter] = []
        for toks in corpus_tokens:
            counts = Counter(toks)
            tf_list.append(counts)
            for term in counts:
                df[term] += 1

        results: List[Dict[str, Any]] = []
        for idx, r in enumerate(rows):
            counts = tf_list[idx]
            dl = len(corpus_tokens[idx]) or 1
            score = 0.0
            matched: List[str] = []

            for term in q_terms:
                f = counts.get(term, 0)
                if f == 0:
                    continue
                matched.append(term)
                n_q = df.get(term, 0)
                idf = math.log(1.0 + (n_docs - n_q + 0.5) / (n_q + 0.5))
                denom = f + k1 * (1.0 - b + b * (dl / max(avg_dl, 1e-6)))
                score += idf * ((f * (k1 + 1.0)) / denom)

            if score > 0.0:
                text = r["text"]
                snippet = text if len(text) <= 280 else text[:277] + "..."
                results.append(
                    {
                        "doc_id": int(r["doc_id"]),
                        "file_name": r["file_name"],
                        "domain": r["domain"],
                        "fidelity_grade": r["fidelity_grade"],
                        "chunk_id": r["chunk_id"],
                        "chunk_type": r["chunk_type"],
                        "section_path": json.loads(r["section_path"]),
                        "score": round(score, 4),
                        "matched_terms": matched,
                        "snippet": snippet,
                    }
                )

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:top_k]

    def get_entity_cross_links(self, *, min_docs: int = 2) -> List[Dict[str, Any]]:
        """Find entities appearing across multiple persisted documents."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT e.entity_type, e.normalized_value, MIN(e.entity_value) AS display_value,
                       d.id AS doc_id, d.file_name
                FROM entities e
                JOIN documents d ON d.id = e.doc_id
                GROUP BY e.entity_type, e.normalized_value, d.id
                """
            ).fetchall()

        grouped: Dict[tuple[str, str], Dict[str, Any]] = {}
        for r in rows:
            key = (r["entity_type"], r["normalized_value"])
            bucket = grouped.setdefault(
                key,
                {
                    "entity_type": r["entity_type"],
                    "normalized_value": r["normalized_value"],
                    "display_value": r["display_value"],
                    "documents": [],
                },
            )
            bucket["documents"].append({"doc_id": int(r["doc_id"]), "file_name": r["file_name"]})

        links = [v for v in grouped.values() if len(v["documents"]) >= min_docs]
        links.sort(key=lambda x: len(x["documents"]), reverse=True)
        return links

    def compare_documents(self, doc_id_a: int, doc_id_b: int) -> Dict[str, Any]:
        """Compute structural, entity, and lexical diff between two stored documents."""
        doc_a = self.get_document(doc_id_a)
        doc_b = self.get_document(doc_id_b)
        if doc_a is None or doc_b is None:
            raise KeyError("One or both document IDs were not found in CorpusRepository.")

        ir_a = doc_a["ir"]
        ir_b = doc_b["ir"]
        text_a = ir_a.get("cleaned_text", "")
        text_b = ir_b.get("cleaned_text", "")

        ratio = difflib.SequenceMatcher(None, text_a, text_b).ratio()
        diff_lines = list(
            difflib.unified_diff(
                text_a.splitlines(),
                text_b.splitlines(),
                fromfile=doc_a["file_name"],
                tofile=doc_b["file_name"],
                lineterm="",
                n=2,
            )
        )

        ents_a = {f"{et}:{nv}" for et, _ev, nv in self._extract_indexable_entities(ir_a)}
        ents_b = {f"{et}:{nv}" for et, _ev, nv in self._extract_indexable_entities(ir_b)}

        return {
            "doc_a": {"doc_id": doc_id_a, "file_name": doc_a["file_name"], "fidelity": ir_a["quality"]["overall_fidelity"]},
            "doc_b": {"doc_id": doc_id_b, "file_name": doc_b["file_name"], "fidelity": ir_b["quality"]["overall_fidelity"]},
            "text_similarity_ratio": round(ratio, 4),
            "fidelity_delta": round(ir_b["quality"]["overall_fidelity"] - ir_a["quality"]["overall_fidelity"], 4),
            "table_count_delta": len(ir_b.get("tables", [])) - len(ir_a.get("tables", [])),
            "shared_entities": sorted(ents_a & ents_b),
            "added_entities": sorted(ents_b - ents_a),
            "removed_entities": sorted(ents_a - ents_b),
            "unified_diff": diff_lines[:150],
        }

    def search_semantic(self, query: str, *, top_k: int = 10, min_similarity: float = 0.05) -> List[Dict[str, Any]]:
        """Rank persisted RAG chunks by local dense semantic vector cosine similarity."""
        q = (query or "").strip()
        if not q:
            return []
        q_vec = _EMBEDDER.embed(q)

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id AS chunk_row_id, c.doc_id, c.chunk_id, c.chunk_type, c.section_path, c.text,
                       d.file_name, d.domain, d.fidelity_grade, ce.vector_json
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                LEFT JOIN chunk_embeddings ce ON ce.chunk_row_id = c.id
                """
            ).fetchall()

            results: List[Dict[str, Any]] = []
            missing_vectors: List[tuple[int, int, str]] = []
            for r in rows:
                if r["vector_json"]:
                    vec = json.loads(r["vector_json"])
                else:
                    vec = _EMBEDDER.embed(r["text"])
                    missing_vectors.append((int(r["chunk_row_id"]), int(r["doc_id"]), json.dumps(vec)))

                sim = cosine_similarity(q_vec, vec)
                if sim >= min_similarity:
                    text = r["text"]
                    snippet = text if len(text) <= 280 else text[:277] + "..."
                    results.append(
                        {
                            "doc_id": int(r["doc_id"]),
                            "file_name": r["file_name"],
                            "domain": r["domain"],
                            "fidelity_grade": r["fidelity_grade"],
                            "chunk_id": r["chunk_id"],
                            "chunk_type": r["chunk_type"],
                            "section_path": json.loads(r["section_path"]),
                            "score": round(sim, 4),
                            "semantic_similarity": round(sim, 4),
                            "matched_terms": [],
                            "snippet": snippet,
                            "text": text,
                        }
                    )

            for row_id, did, vjson in missing_vectors:
                conn.execute(
                    "INSERT OR IGNORE INTO chunk_embeddings (chunk_row_id, doc_id, vector_json) VALUES (?, ?, ?)",
                    (row_id, did, vjson),
                )

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:top_k]

    def search_hybrid(self, query: str, *, top_k: int = 10, semantic_weight: float = 0.5) -> List[Dict[str, Any]]:
        """Fuse Okapi BM25 and dense semantic cosine retrieval via Reciprocal Rank Fusion + score blending."""
        q = (query or "").strip()
        if not q:
            return []

        bm25_hits = self.search_bm25(q, top_k=max(20, top_k * 3))
        sem_hits = self.search_semantic(q, top_k=max(20, top_k * 3), min_similarity=0.02)
        if not bm25_hits and not sem_hits:
            return []

        max_bm25 = max((h["score"] for h in bm25_hits), default=1.0) or 1.0
        merged: Dict[tuple[int, str], Dict[str, Any]] = {}

        # Lookup full chunk text for BM25 hits when needed
        for rank, hit in enumerate(bm25_hits, start=1):
            key = (hit["doc_id"], hit["chunk_id"])
            rrf = (1.0 - semantic_weight) / (30.0 + rank)
            norm_b = hit["score"] / max_bm25
            merged[key] = {
                **hit,
                "bm25_score": hit["score"],
                "semantic_similarity": 0.0,
                "_rrf": rrf,
                "_blend": (1.0 - semantic_weight) * norm_b,
            }

        for rank, hit in enumerate(sem_hits, start=1):
            key = (hit["doc_id"], hit["chunk_id"])
            rrf = semantic_weight / (30.0 + rank)
            if key in merged:
                merged[key]["semantic_similarity"] = hit["semantic_similarity"]
                merged[key]["text"] = hit.get("text") or merged[key].get("text") or merged[key]["snippet"]
                merged[key]["_rrf"] += rrf
                merged[key]["_blend"] += semantic_weight * hit["semantic_similarity"]
            else:
                merged[key] = {
                    **hit,
                    "bm25_score": 0.0,
                    "_rrf": rrf,
                    "_blend": semantic_weight * hit["semantic_similarity"],
                }

        ranked: List[Dict[str, Any]] = []
        for item in merged.values():
            fused = 0.65 * item["_blend"] + 0.35 * min(1.0, item["_rrf"] * 30.0)
            item["score"] = round(fused, 4)
            item.pop("_rrf", None)
            item.pop("_blend", None)
            ranked.append(item)

        ranked.sort(key=lambda x: x["score"], reverse=True)
        return ranked[:top_k]

    def answer_question(self, question: str, *, top_k: int = 5) -> Dict[str, Any]:
        """Run Hybrid RAG retrieval and grounded extractive Q&A over the persisted corpus."""
        passages = self.search_hybrid(question, top_k=top_k)
        # Ensure full chunk text is available for sentence scoring
        with self._connect() as conn:
            for p in passages:
                if "text" not in p:
                    row = conn.execute(
                        "SELECT text FROM chunks WHERE doc_id = ? AND chunk_id = ?",
                        (p["doc_id"], p["chunk_id"]),
                    ).fetchone()
                    if row is not None:
                        p["text"] = row["text"]
        qa = answer_question_over_passages(question, passages, embedder=_EMBEDDER)
        qa["retrieved_passages"] = [
            {k: v for k, v in p.items() if k != "text"}
            for p in passages
        ]
        return qa

    def _load_corpus_ml_docs(self) -> List[Dict[str, Any]]:
        docs = self.list_documents(limit=500)
        payloads: List[Dict[str, Any]] = []
        for d in docs:
            full = self.get_document(int(d["id"]))
            if not full:
                continue
            ir = full.get("ir", {})
            lex = ir.get("analytics", {}).get("lexical", {})
            prov = ir.get("provenance", {})
            payloads.append(
                {
                    "doc_id": int(d["id"]),
                    "file_name": d["file_name"],
                    "domain": d["domain"],
                    "fidelity_score": float(d["fidelity_score"]),
                    "shannon_entropy_bits": float(lex.get("shannon_entropy_bits", 4.0)),
                    "signature_match": prov.get("signature_match", True),
                    "text": ir.get("cleaned_text", ""),
                }
            )
        return payloads

    def cluster_corpus(self, *, n_clusters: Optional[int] = None) -> Dict[str, Any]:
        """Cluster persisted documents using Spherical K-Means++."""
        return cluster_documents(self._load_corpus_ml_docs(), n_clusters=n_clusters)

    def detect_corpus_anomalies(self, *, z_threshold: float = 1.8) -> Dict[str, Any]:
        """Detect semantic or quality-metric anomalies across persisted documents."""
        return detect_anomalies(self._load_corpus_ml_docs(), z_threshold=z_threshold)
