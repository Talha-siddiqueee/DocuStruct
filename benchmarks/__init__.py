"""Quantitative evaluation and benchmarking suite for DocuStruct."""

from benchmarks.open_source_datasets import (
    OPEN_SOURCE_DATASETS,
    download_open_source_datasets,
    evaluate_open_source_datasets,
)
from benchmarks.run_benchmarks import (
    compute_cer_wer,
    run_all_benchmarks,
    run_classifier_benchmark,
    run_ocr_benchmark,
    run_pipeline_benchmark,
)

__all__ = [
    "OPEN_SOURCE_DATASETS",
    "compute_cer_wer",
    "download_open_source_datasets",
    "evaluate_open_source_datasets",
    "run_all_benchmarks",
    "run_classifier_benchmark",
    "run_ocr_benchmark",
    "run_pipeline_benchmark",
]
