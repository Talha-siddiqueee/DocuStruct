"""Trainable Multinomial Naive Bayes + TF-IDF document classifier with explainability."""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,}")
DEFAULT_MODEL_PATH = Path("output") / "docustruct_classifier.json"

_SEED_CORPUS: List[Tuple[str, str]] = [
    ("invoice_financial", "INVOICE INV-1001 Bill To Client Seller Tax ID VAT 18% Subtotal $840.00 Total Due $991.20 Payment Remittance IBAN GB81LZWO"),
    ("invoice_financial", "Receipt REF-402 Date of issue 09/18/2015 Net worth $450,00 Gross worth $495,00 Unit price Qty Amount Due USD EUR"),
    ("invoice_financial", "Purchase Order PO-8821 Billing statement balance due discount 5% wire transfer account number remittance"),
    ("scientific_paper", "Abstract. We propose a neural transformer architecture and evaluate empirical results on benchmark datasets. Theorem, hypothesis, methodology, arXiv:2401.0001 DOI 10.1145/12345 References."),
    ("scientific_paper", "Introduction. Previous work on statistical language modeling and ablation experiments demonstrates lower perplexity. Conclusion and future work et al."),
    ("scientific_paper", "Experimental setup, evaluation metrics, precision recall F1, baseline comparison, figure, table, dataset validation, proceedings."),
    ("legal_contract", "AGREEMENT. Whereas the Borrower and Lender hereby covenant and agree pursuant to Section 4.2, notwithstanding any provision herein, indemnification, governing law, jurisdiction, severability."),
    ("legal_contract", "Confidentiality and Non-Disclosure Agreement. Representations and warranties, counterparts, waiver, successors and assigns, arbitration, breach remedies, termination clause."),
    ("legal_contract", "Closing Date Schedule 5.12 sets forth subsidiaries, escrow, shares, participant, compliance with applicable statute and regulations, thereof, hereof."),
    ("resume_cv", "Curriculum Vitae. Education Bachelor of Science in Computer Science University. Experience Software Engineer internship. Skills Python SQL Machine Learning GitHub LinkedIn Certifications Achievements."),
    ("resume_cv", "Resume Summary. Full-stack developer with 3 years experience building APIs and data pipelines. Projects, Technical Skills, Education, GPA, Portfolio, References."),
    ("resume_cv", "Career Objective. Master of Engineering candidate. Work Experience, Academic Projects, Awards, Languages, Contact Email Phone."),
    ("tabular_dataset", "CSV spreadsheet dataset rows columns schema mean median std quartiles numeric categorical species island salary department records."),
    ("tabular_dataset", "Excel workbook Sheet1 Sheet2 summary statistics min max count null_count unique_count tabular profiling."),
    ("technical_specification", "Python Coding Style Guide PEP conventions indentation whitespace docstrings type annotations functions classes modules usage installation CLI."),
    ("technical_specification", "REST API Architecture Specification. Endpoints /health /extract JSON schema authentication protocol latency throughput FastAPI Starlette framework deployment Docker."),
    ("technical_specification", "System Design Document. Microservice pipeline configuration parameters SDK client server interface implementation requirements."),
    ("general_document", "Weekly team meeting notes, project updates, general announcements, travel itinerary, memo, and reminders for next week."),
    ("general_document", "Newsletter article covering community events, announcements, schedules, and general background reading."),
]


def _extract_features(text: str, file_extension: str = "") -> Counter:
    tokens = [t.lower() for t in _WORD_RE.findall(text or "")]
    feats: Counter = Counter()
    for tok in tokens:
        feats[tok] += 1
    for i in range(len(tokens) - 1):
        feats[f"{tokens[i]}_{tokens[i + 1]}"] += 1
    if file_extension:
        ext_norm = file_extension.lower().lstrip(".")
        if ext_norm:
            feats[f"__ext_{ext_norm}__"] += 3
    return feats


class TrainableDocumentClassifier:
    """Supervised TF-IDF weighted Multinomial Naive Bayes classifier.

    Supports initial training (`fit`), incremental updates (`partial_fit`),
    JSON persistence (`save`/`load`), evaluation metrics, and per-prediction
    feature explanations.
    """

    def __init__(self, alpha: float = 0.5):
        self.alpha = float(alpha)
        self.class_doc_counts: Counter = Counter()
        self.class_feature_tf: Dict[str, Counter] = defaultdict(Counter)
        self.class_total_weight: Dict[str, float] = defaultdict(float)
        self.doc_freq: Counter = Counter()
        self.total_docs: int = 0
        self.vocab: set[str] = set()

    def fit(self, samples: Sequence[Tuple[str, str]], extensions: Optional[Sequence[str]] = None) -> "TrainableDocumentClassifier":
        """Train classifier from scratch on `(label, text)` pairs."""
        self.class_doc_counts.clear()
        self.class_feature_tf.clear()
        self.class_total_weight.clear()
        self.doc_freq.clear()
        self.vocab.clear()
        self.total_docs = 0
        return self.partial_fit(samples, extensions=extensions)

    def partial_fit(self, samples: Sequence[Tuple[str, str]], extensions: Optional[Sequence[str]] = None) -> "TrainableDocumentClassifier":
        """Incrementally update class priors, vocabulary IDF, and likelihoods."""
        for idx, (label, text) in enumerate(samples):
            ext = extensions[idx] if extensions and idx < len(extensions) else ""
            feats = _extract_features(text, file_extension=ext)
            if not feats:
                continue
            self.total_docs += 1
            self.class_doc_counts[label] += 1
            for feat, cnt in feats.items():
                # Sublinear TF damping prevents long docs from dominating
                w = 1.0 + math.log1p(cnt)
                self.class_feature_tf[label][feat] += w
                self.class_total_weight[label] += w
                self.vocab.add(feat)
                self.doc_freq[feat] += 1
        return self

    def _idf(self, feat: str) -> float:
        df = self.doc_freq.get(feat, 0)
        return math.log((1.0 + self.total_docs) / (1.0 + df)) + 1.0

    def predict(self, text: str, *, file_extension: str = "", top_features: int = 5) -> Dict[str, Any]:
        """Predict domain probabilities and top explanatory features."""
        if not self.class_doc_counts:
            raise RuntimeError("TrainableDocumentClassifier is not fitted yet.")

        feats = _extract_features(text, file_extension=file_extension)
        vocab_size = max(1, len(self.vocab))
        log_scores: Dict[str, float] = {}
        contrib_by_class: Dict[str, List[Tuple[str, float]]] = {}

        for label, doc_cnt in self.class_doc_counts.items():
            prior = math.log((doc_cnt + 0.5) / (self.total_docs + 0.5 * len(self.class_doc_counts)))
            denom = self.class_total_weight[label] + self.alpha * vocab_size
            tf_map = self.class_feature_tf[label]
            score = prior
            contribs: List[Tuple[str, float]] = []

            for feat, cnt in feats.items():
                if feat not in self.vocab:
                    continue
                q_w = (1.0 + math.log1p(cnt)) * min(2.5, self._idf(feat))
                likelihood = math.log((tf_map.get(feat, 0.0) + self.alpha) / denom)
                term_val = q_w * likelihood
                score += term_val
                if not feat.startswith("__ext_"):
                    # Relative strength vs uniform baseline
                    rel = q_w * (likelihood - math.log(self.alpha / denom))
                    if rel > 0:
                        contribs.append((feat, round(rel, 3)))

            log_scores[label] = score
            contribs.sort(key=lambda x: x[1], reverse=True)
            contrib_by_class[label] = contribs[:top_features]

        # Temperature-scaled softmax for calibrated probabilities
        max_log = max(log_scores.values())
        scale = 0.08 if len(feats) > 30 else 0.18
        exps = {lbl: math.exp(max(-40.0, (val - max_log) * scale)) for lbl, val in log_scores.items()}
        z = sum(exps.values()) or 1.0
        probs = {k: round(v / z, 4) for k, v in sorted(exps.items(), key=lambda kv: kv[1], reverse=True)}
        top_label = next(iter(probs))

        return {
            "predicted_domain": top_label,
            "confidence": probs[top_label],
            "probabilities": probs,
            "top_features": [
                {"feature": f, "importance": imp}
                for f, imp in contrib_by_class.get(top_label, [])
            ],
        }

    def evaluate(self, samples: Sequence[Tuple[str, str]], extensions: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        """Compute accuracy, per-class precision/recall/F1, and macro-F1."""
        tp: Counter = Counter()
        fp: Counter = Counter()
        fn: Counter = Counter()
        correct = 0

        for idx, (gold, text) in enumerate(samples):
            ext = extensions[idx] if extensions and idx < len(extensions) else ""
            pred = self.predict(text, file_extension=ext)["predicted_domain"]
            if pred == gold:
                correct += 1
                tp[gold] += 1
            else:
                fp[pred] += 1
                fn[gold] += 1

        labels = sorted({g for g, _ in samples})
        per_class: Dict[str, Dict[str, float]] = {}
        f1s: List[float] = []
        for lbl in labels:
            p = tp[lbl] / (tp[lbl] + fp[lbl]) if (tp[lbl] + fp[lbl]) > 0 else 0.0
            r = tp[lbl] / (tp[lbl] + fn[lbl]) if (tp[lbl] + fn[lbl]) > 0 else 0.0
            f1 = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
            per_class[lbl] = {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4)}
            f1s.append(f1)

        total = len(samples)
        return {
            "samples": total,
            "accuracy": round(correct / max(1, total), 4),
            "macro_f1": round(sum(f1s) / max(1, len(f1s)), 4),
            "per_class": per_class,
        }

    def save(self, path: str | Path = DEFAULT_MODEL_PATH) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "alpha": self.alpha,
            "total_docs": self.total_docs,
            "class_doc_counts": dict(self.class_doc_counts),
            "class_total_weight": dict(self.class_total_weight),
            "doc_freq": dict(self.doc_freq),
            "class_feature_tf": {k: dict(v) for k, v in self.class_feature_tf.items()},
        }
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return out

    @classmethod
    def load(cls, path: str | Path = DEFAULT_MODEL_PATH) -> "TrainableDocumentClassifier":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        clf = cls(alpha=data.get("alpha", 0.5))
        clf.total_docs = int(data.get("total_docs", 0))
        clf.class_doc_counts = Counter(data.get("class_doc_counts", {}))
        clf.class_total_weight = defaultdict(float, {k: float(v) for k, v in data.get("class_total_weight", {}).items()})
        clf.doc_freq = Counter(data.get("doc_freq", {}))
        clf.class_feature_tf = defaultdict(
            Counter,
            {k: Counter(v) for k, v in data.get("class_feature_tf", {}).items()},
        )
        clf.vocab = set(clf.doc_freq.keys())
        return clf


_CACHED_DEFAULT_CLF: Optional[TrainableDocumentClassifier] = None


def get_default_classifier(model_path: str | Path = DEFAULT_MODEL_PATH) -> TrainableDocumentClassifier:
    """Load persisted trained model if present, else train on the curated seed corpus."""
    global _CACHED_DEFAULT_CLF
    p = Path(model_path)
    if p.is_file():
        return TrainableDocumentClassifier.load(p)
    if _CACHED_DEFAULT_CLF is None:
        _CACHED_DEFAULT_CLF = TrainableDocumentClassifier(alpha=0.5).fit(_SEED_CORPUS)
    return _CACHED_DEFAULT_CLF


def classify_hybrid(
    text: str,
    *,
    file_extension: str = "",
    heuristic_probs: Optional[Dict[str, float]] = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
) -> Dict[str, Any]:
    """Blend supervised Naive Bayes TF-IDF probabilities with structural heuristic priors."""
    ml_clf = get_default_classifier(model_path)
    ml_res = ml_clf.predict(text, file_extension=file_extension, top_features=6)
    ml_probs = ml_res["probabilities"]

    if not heuristic_probs:
        return {
            **ml_res,
            "model_type": "tfidf_multinomial_nb",
            "ml_prediction": ml_res["predicted_domain"],
        }

    all_labels = set(ml_probs.keys()) | set(heuristic_probs.keys())
    blended = {
        lbl: 0.45 * ml_probs.get(lbl, 0.0) + 0.55 * heuristic_probs.get(lbl, 0.0)
        for lbl in all_labels
    }
    total = sum(blended.values()) or 1.0
    norm = {k: round(v / total, 4) for k, v in sorted(blended.items(), key=lambda kv: kv[1], reverse=True)}
    top = next(iter(norm))

    return {
        "predicted_domain": top,
        "confidence": norm[top],
        "probabilities": norm,
        "ml_prediction": ml_res["predicted_domain"],
        "ml_confidence": ml_res["confidence"],
        "top_features": ml_res["top_features"],
        "model_type": "hybrid_nb_tfidf_ensemble",
    }
