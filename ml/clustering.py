"""Unsupervised document topic clustering (Spherical K-Means++) and anomaly detection."""

from __future__ import annotations

import math
import random
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence

from ml.embeddings import SemanticEmbedder, cosine_similarity


_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{2,}")
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "have", "has", "had", "not", "but", "all", "any", "can", "will", "its",
        "into", "than", "then", "there", "these", "they", "their", "such", "may",
        "also", "each", "other", "more", "most", "only", "under", "over", "which",
        "where", "when", "what", "who", "how", "been", "being", "about", "using",
    }
)


def _normalize(vec: List[float]) -> List[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


def _mean_vector(vectors: Sequence[Sequence[float]]) -> List[float]:
    if not vectors:
        return []
    dim = len(vectors[0])
    acc = [0.0] * dim
    for vec in vectors:
        for i, v in enumerate(vec):
            acc[i] += v
    n = float(len(vectors))
    return _normalize([v / n for v in acc])


def _kmeans_spherical(
    vectors: List[List[float]],
    k: int,
    *,
    max_iter: int = 25,
    seed: int = 42,
) -> tuple[List[int], List[List[float]], float]:
    n = len(vectors)
    k = max(1, min(k, n))
    rng = random.Random(seed)

    # K-Means++ initialization using cosine distance (1 - cos)
    centroids: List[List[float]] = [list(vectors[rng.randrange(n)])]
    while len(centroids) < k:
        dists = []
        for vec in vectors:
            best_sim = max(cosine_similarity(vec, c) for c in centroids)
            dists.append(max(0.0, 1.0 - best_sim) ** 2)
        total_d = sum(dists)
        if total_d <= 1e-12:
            centroids.append(list(vectors[len(centroids) % n]))
            continue
        r = rng.random() * total_d
        upto = 0.0
        chosen = 0
        for idx, d in enumerate(dists):
            upto += d
            if upto >= r:
                chosen = idx
                break
        centroids.append(list(vectors[chosen]))

    assignments = [0] * n
    for _ in range(max_iter):
        changed = False
        for i, vec in enumerate(vectors):
            best_c = max(range(k), key=lambda c: cosine_similarity(vec, centroids[c]))
            if best_c != assignments[i]:
                assignments[i] = best_c
                changed = True

        grouped: Dict[int, List[List[float]]] = defaultdict(list)
        for i, cid in enumerate(assignments):
            grouped[cid].append(vectors[i])

        for cid in range(k):
            if grouped[cid]:
                centroids[cid] = _mean_vector(grouped[cid])

        if not changed:
            break

    # Compute mean silhouette score for cluster quality
    silhouette = 0.0
    if 1 < k < n:
        sil_vals: List[float] = []
        for i in range(n):
            own_c = assignments[i]
            own_members = [j for j in range(n) if assignments[j] == own_c and j != i]
            a_i = (
                sum(1.0 - cosine_similarity(vectors[i], vectors[j]) for j in own_members) / len(own_members)
                if own_members
                else 0.0
            )
            b_i = float("inf")
            for other_c in range(k):
                if other_c == own_c:
                    continue
                other_members = [j for j in range(n) if assignments[j] == other_c]
                if other_members:
                    d_other = sum(1.0 - cosine_similarity(vectors[i], vectors[j]) for j in other_members) / len(other_members)
                    b_i = min(b_i, d_other)
            if b_i == float("inf"):
                continue
            denom = max(a_i, b_i, 1e-9)
            sil_vals.append((b_i - a_i) / denom)
        silhouette = round(sum(sil_vals) / max(1, len(sil_vals)), 4)

    return assignments, centroids, silhouette


def _extract_cluster_keywords(texts: Sequence[str], all_texts: Sequence[str], top_k: int = 5) -> List[str]:
    global_df: Counter = Counter()
    for t in all_texts:
        global_df.update(set(tok.lower() for tok in _TOKEN_RE.findall(t or "") if tok.lower() not in _STOPWORDS))

    cluster_tf: Counter = Counter()
    for t in texts:
        cluster_tf.update(tok.lower() for tok in _TOKEN_RE.findall(t or "") if tok.lower() not in _STOPWORDS)

    n_total = max(1, len(all_texts))
    scored = []
    for tok, tf in cluster_tf.items():
        idf = math.log((1.0 + n_total) / (1.0 + global_df.get(tok, 0))) + 1.0
        scored.append((tok, (1.0 + math.log1p(tf)) * idf))
    scored.sort(key=lambda kv: kv[1], reverse=True)
    return [tok for tok, _ in scored[:top_k]]


def cluster_documents(
    docs: Sequence[Dict[str, Any]],
    *,
    n_clusters: Optional[int] = None,
    seed: int = 42,
) -> Dict[str, Any]:
    """Cluster documents via Spherical K-Means++ with TF-IDF cluster keyword labels.

    Each item in `docs` expects `text` (and optional `doc_id`, `file_name`, `domain`, `embedding`).
    """
    if not docs:
        return {"k": 0, "silhouette_score": 0.0, "clusters": []}

    embedder = SemanticEmbedder()
    vectors = [
        _normalize(list(d["embedding"])) if d.get("embedding") else embedder.embed(d.get("text", ""))
        for d in docs
    ]
    n = len(docs)

    if n == 1:
        kws = _extract_cluster_keywords([docs[0].get("text", "")], [docs[0].get("text", "")])
        return {
            "k": 1,
            "silhouette_score": 0.0,
            "clusters": [
                {
                    "cluster_id": 0,
                    "label": ", ".join(kws[:3]) or "cluster_0",
                    "keywords": kws,
                    "size": 1,
                    "documents": [
                        {
                            "doc_id": docs[0].get("doc_id"),
                            "file_name": docs[0].get("file_name"),
                            "domain": docs[0].get("domain"),
                            "centroid_similarity": 1.0,
                        }
                    ],
                }
            ],
        }

    if n_clusters is not None:
        best_k = max(1, min(int(n_clusters), n))
        assignments, centroids, best_sil = _kmeans_spherical(vectors, best_k, seed=seed)
    else:
        max_k = min(6, n - 1) if n >= 3 else 1
        if max_k <= 1:
            best_k = 1
            assignments, centroids, best_sil = _kmeans_spherical(vectors, 1, seed=seed)
        else:
            best_sil = -2.0
            best_k = 2
            assignments, centroids = [0] * n, []
            for cand_k in range(2, max_k + 1):
                assn, cents, sil = _kmeans_spherical(vectors, cand_k, seed=seed)
                if sil > best_sil:
                    best_sil = sil
                    best_k = cand_k
                    assignments, centroids = assn, cents

    all_texts = [d.get("text", "") for d in docs]
    grouped_indices: Dict[int, List[int]] = defaultdict(list)
    for idx, cid in enumerate(assignments):
        grouped_indices[cid].append(idx)

    clusters_out: List[Dict[str, Any]] = []
    for cid in sorted(grouped_indices.keys()):
        idxs = grouped_indices[cid]
        c_texts = [all_texts[i] for i in idxs]
        kws = _extract_cluster_keywords(c_texts, all_texts)
        members = []
        for i in idxs:
            sim = round(cosine_similarity(vectors[i], centroids[cid]), 4)
            members.append(
                {
                    "doc_id": docs[i].get("doc_id"),
                    "file_name": docs[i].get("file_name"),
                    "domain": docs[i].get("domain"),
                    "centroid_similarity": sim,
                }
            )
        members.sort(key=lambda m: m["centroid_similarity"], reverse=True)
        clusters_out.append(
            {
                "cluster_id": cid,
                "label": ", ".join(kws[:3]) or f"cluster_{cid}",
                "keywords": kws,
                "size": len(members),
                "documents": members,
            }
        )

    return {
        "k": len(clusters_out),
        "silhouette_score": round(best_sil, 4),
        "clusters": clusters_out,
    }


def detect_anomalies(
    docs: Sequence[Dict[str, Any]],
    *,
    z_threshold: float = 1.8,
) -> Dict[str, Any]:
    """Detect statistical & semantic outlier documents across a corpus."""
    if len(docs) < 3:
        return {"checked": len(docs), "anomaly_count": 0, "anomalies": []}

    embedder = SemanticEmbedder()
    vectors = [
        _normalize(list(d["embedding"])) if d.get("embedding") else embedder.embed(d.get("text", ""))
        for d in docs
    ]
    global_centroid = _mean_vector(vectors)
    distances = [1.0 - cosine_similarity(v, global_centroid) for v in vectors]

    fidelities = [float(d.get("fidelity_score", 0.85)) for d in docs]
    entropies = [float(d.get("shannon_entropy_bits", 4.0)) for d in docs]

    def _stats(vals: List[float]) -> tuple[float, float]:
        mu = sum(vals) / len(vals)
        var = sum((x - mu) ** 2 for x in vals) / len(vals)
        return mu, math.sqrt(var)

    d_mu, d_sd = _stats(distances)
    f_mu, f_sd = _stats(fidelities)
    e_mu, e_sd = _stats(entropies)

    anomalies: List[Dict[str, Any]] = []
    for idx, doc in enumerate(docs):
        reasons: List[str] = []
        z_dist = (distances[idx] - d_mu) / d_sd if d_sd > 1e-6 else 0.0
        z_fid = (f_mu - fidelities[idx]) / f_sd if f_sd > 1e-6 else 0.0
        z_ent = abs(entropies[idx] - e_mu) / e_sd if e_sd > 1e-6 else 0.0

        if z_dist >= z_threshold:
            reasons.append(f"semantic_outlier (z={z_dist:.2f})")
        if z_fid >= z_threshold or fidelities[idx] < 0.6:
            reasons.append(f"low_fidelity ({fidelities[idx]:.2f}, z={z_fid:.2f})")
        if z_ent >= z_threshold + 0.4:
            reasons.append(f"entropy_drift ({entropies[idx]:.2f} bits, z={z_ent:.2f})")
        if doc.get("signature_match") is False:
            reasons.append("magic_signature_mismatch")

        if reasons:
            score = round(max(z_dist, z_fid, z_ent, 2.0 if doc.get("signature_match") is False else 0.0), 3)
            anomalies.append(
                {
                    "doc_id": doc.get("doc_id"),
                    "file_name": doc.get("file_name"),
                    "domain": doc.get("domain"),
                    "anomaly_score": score,
                    "reasons": reasons,
                }
            )

    anomalies.sort(key=lambda a: a["anomaly_score"], reverse=True)
    return {
        "checked": len(docs),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies,
    }
