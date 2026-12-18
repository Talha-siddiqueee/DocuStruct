"""Local AI & Machine Learning intelligence modules for DocuStruct."""

from ml.classifier import (
    DEFAULT_MODEL_PATH,
    TrainableDocumentClassifier,
    classify_hybrid,
    get_default_classifier,
)
from ml.clustering import cluster_documents, detect_anomalies
from ml.embeddings import (
    SemanticEmbedder,
    answer_question_over_passages,
    cosine_similarity,
)
from ml.nlp_enrichment import analyze_tone_and_modality, extract_named_entities

__all__ = [
    "DEFAULT_MODEL_PATH",
    "SemanticEmbedder",
    "TrainableDocumentClassifier",
    "analyze_tone_and_modality",
    "answer_question_over_passages",
    "classify_hybrid",
    "cluster_documents",
    "cosine_similarity",
    "detect_anomalies",
    "extract_named_entities",
    "get_default_classifier",
]
