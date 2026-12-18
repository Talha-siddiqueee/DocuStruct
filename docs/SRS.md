# Software Requirements Specification (SRS)
## DocuStruct v2.0 — Intelligent Multi-Format Document Extraction & Knowledge Engineering Platform

**Project Type:** Computer / Software Engineering Final Year Major Project  
**Author:** Talha Siddique  

---

## 1. Purpose & Scope
DocuStruct ingests heterogeneous, unstructured documents across 18 file formats (PDF, DOCX, XLSX/XLSM, CSV/TSV, TXT, Markdown, JSON, HTML, and raster images) and transforms them into a canonical, provenance-tracked Intermediate Representation (`DocumentIR` v2.0). The system provides interactive web exploration (Streamlit), automated batch CLI tooling, an ASGI REST microservice (Starlette + Uvicorn), persistent SQLite indexing with Okapi BM25 passage search, and quantitative NLP/graph analytics.

---

## 2. Functional Requirements

| ID | Requirement | Module |
| :--- | :--- | :--- |
| **FR-01** | Validate file existence, extension support (18 formats), magic-byte MIME signature consistency, and SHA-256 digest. | `extractors/file_handler.py` |
| **FR-02** | Extract layout-aware blocks from PDFs using XY-cut multi-column reading order, modal font heading clustering, header/footer suppression, vector table extraction, and scanned-page OCR fallback. | `extractors/pdf_extractor.py` |
| **FR-03** | Extract interleaved paragraphs, heading styles, metadata, and tables from `.docx` documents with pure-OOXML fallback. | `extractors/docx_extractor.py` |
| **FR-04** | Extract and statistically profile `.xlsx`, `.xlsm`, `.csv`, and `.tsv` sheets (header inference, semantic column types, quartiles, mean, std, skewness). | `extractors/excel_extractor.py`, `processing/table_profiler.py` |
| **FR-05** | Preprocess scanned images (illumination normalization, CLAHE, projection-profile skew estimation & deskewing, Sauvola binarization) and extract Tesseract TSV word/line bounding boxes & confidences. | `extractors/image_extractor.py` |
| **FR-06** | Decode multi-encoding text/markup (`.txt`, `.md`, `.json`, `.html`) and emit semantic blocks. | `extractors/text_extractor.py` |
| **FR-07** | Normalize extracted text via NFKC, ligature expansion, smart-quote replacement, hyphenation repair, and sentence continuation unwrapping. | `processing/text_cleaner.py` |
| **FR-08** | Extract and normalize emails, E.164/regional phones, ISO-8601 dates, currencies, percentages, URLs, DOIs, arXiv IDs, reference IDs, and key-value pairs; support custom target schema mapping. | `processing/information_extractor.py`, `processing/schema_mapper.py` |
| **FR-09** | Compute Shannon lexical entropy, readability scores (Flesch-Kincaid, Coleman-Liau, ARI), zero-shot domain probabilities, TextRank keyphrases/summaries, co-occurrence knowledge graphs, RAG semantic chunks, and 4-axis Extraction Fidelity Scores. | `processing/scientific_analyzer.py` |
| **FR-10** | Persist extracted documents, chunks, and normalized entities in SQLite with SHA-256 deduplication caching, Okapi BM25 cross-document search, entity cross-linking, and structural diffing. | `storage/repository.py` |
| **FR-11** | Export Canonical IR JSON, Reconstructed Markdown, RAG JSONL, Knowledge Graph JSON, Table CSV, and executable SQL (`.sql` across SQLite, PostgreSQL, and MySQL dialects). | `processing/exporters.py` |
| **FR-12** | Expose interactive Streamlit workbench UI, CLI (`doctor`, `extract`, `to-sql`, `serve`, `benchmark`, `ask`, `cluster`, `train`), and Starlette ASGI REST API (`/health`, `/capabilities`, `/openapi.json`, `/docs`, `/extract`, `/extract/batch`, `/extract/template`, `/convert/sql`, `/corpus`, `/corpus/search`, `/corpus/semantic-search`, `/corpus/qa`, `/corpus/clusters`, `/corpus/diff`, `/ml/classify`). | `app.py`, `cli.py`, `api.py` |
| **FR-13** | Train and execute a TF-IDF Multinomial Naive Bayes hybrid document classifier with JSON persistence (`fit`/`partial_fit`) and explainable per-prediction feature weights. | `ml/classifier.py` |
| **FR-14** | Compute local subword/n-gram dense vector embeddings (`SemanticEmbedder`) in SQLite, perform Hybrid BM25 + Cosine RAG retrieval, and generate grounded extractive Q&A with document/chunk citations. | `ml/embeddings.py`, `storage/repository.py` |
| **FR-15** | Perform unsupervised Spherical K-Means++ topic clustering with silhouette auto-tuning, statistical/semantic anomaly detection, contextual NER (persons, organizations, locations), and sentiment/modality scoring. | `ml/clustering.py`, `ml/nlp_enrichment.py` |

---

## 3. Non-Functional Requirements

| ID | Category | Specification |
| :--- | :--- | :--- |
| **NFR-01** | **Determinism & Offline Capability** | Core NLP, classification, TextRank, BM25, and graph extraction run locally without external LLM API keys. |
| **NFR-02** | **Graceful Degradation** | Missing optional native libraries (`cv2`, `numpy`, `python-docx`) automatically engage verified pure-Python / CLI fallbacks. |
| **NFR-03** | **Backwards Compatibility** | `DocumentExtractor.extract()` preserves legacy keys (`file_name`, `file_extension`, `document_type`, `data`, `cleaned_data`) alongside `ir`. |
| **NFR-04** | **Data Integrity** | SHA-256 provenance and magic-byte signature verification accompany every extracted payload. |
| **NFR-05** | **Testability & CI** | Automated `unittest`/`pytest` suite covering unit, integration, API, storage, and benchmark modules. |
| **NFR-06** | **Portability** | Containerized via `Dockerfile` and `docker-compose.yml` with pinned dependencies and Tesseract OCR. |
