# DocuStruct 📄

### Intelligent Multi-Format Document Extraction, NLP & Knowledge Engineering Platform (v2.0)

**Software Engineering Final Year Major Project** — DocuStruct is a modular, production-oriented Python platform that transforms heterogeneous, unstructured documents (PDF, DOCX, XLSX, XLSM, CSV, TSV, TXT, Markdown, JSON, HTML, and scanned images) into a **Canonical Document Intermediate Representation (`DocumentIR`)** with layout reconstruction, cryptographic provenance, normalized entity mining, TextRank summarization, knowledge graphing, RAG-ready chunking, a REST API microservice, and an interactive Streamlit workbench.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    A["Input Artifacts (PDF, DOCX, XLSX, CSV, MD, HTML, Images)"] --> B["FileHandler (Magic Bytes + SHA-256)"]
    B --> C["Specialized Extractors (XY-Cut PDF, OOXML, Tabular, CV+OCR)"]
    C --> D["TextCleaner (NFKC, Ligatures, Hyphen Repair)"]
    D --> E["Canonical DocumentIR v2.0 (Blocks, Outline, Typed Tables)"]
    E --> F["NLP & Graph Engine (Entities, Entropy, TextRank, KG, RAG Chunks)"]
    F --> G["Exporters (IR JSON, Markdown, JSONL, CSV)"]
    F --> H["Interfaces (Streamlit Workbench, CLI, Starlette REST API)"]
```

---

## ✨ Key Engineering Features

### 1. Canonical IR & Cryptographic Provenance (`core/`)
- **Provenance & Integrity (`extractors/file_handler.py`):** SHA-256 digest, byte size, UTC ingestion timestamp, and **magic-byte MIME signature verification** to detect mismatched or spoofed file extensions across 18 supported formats.
- **Unified Schema (`core/schema.py`):** Normalizes every document into ordered `DocumentBlock` units (`title`, `heading`, `paragraph`, `list_item`, `table`, `code`, `caption`, `header`, `footer`, `ocr_line`), nested `SectionNode` outlines, and profiled `ExtractedTable` objects.

### 2. Layout-Aware & Computer Vision Extractors (`extractors/`)
- **PDF (`PDFExtractor`):** Geometry-aware span/block extraction (`pymupdf`) with **XY-cut / vertical-gutter multi-column reading order reconstruction**, character-weighted modal font clustering for heading inference, cross-page running header/footer filtering, vector table extraction, and **hybrid OCR fallback** for scanned pages.
- **Images & OCR (`ImageExtractor`):** OpenCV/NumPy computer-vision preprocessing pipeline (Laplacian sharpness, RMS/Michelson contrast, SNR estimate, morphological illumination normalization + CLAHE, **horizontal projection-profile variance skew estimation & affine deskewing**, bicubic upscaling, and **Sauvola local adaptive binarization**) with Tesseract TSV word/line/block bounding boxes and confidence statistics (plus direct Tesseract CLI fallback).
- **Word (`DOCXExtractor`):** Interleaved paragraph + table reading order, heading hierarchy, headers/footers, and core metadata, with a pure-stdlib OOXML (`zipfile` + `ElementTree`) fallback.
- **Spreadsheets & Delimited (`ExcelExtractor` + `TableProfiler`):** Supports `.xlsx`, `.xlsm`, `.csv`, and `.tsv` with automatic header-row inference, semantic column type detection, and descriptive statistics (`min`, `max`, `sum`, `mean`, `median`, `std`, `q25`, `q75`, `skewness`).
- **Text / Markup (`TXTExtractor`):** Multi-encoding fallback (`utf-8-sig`, `utf-16`, `utf-8`, `cp1252`, `latin-1`) and structural parsing for `.txt`, `.md`, `.json`, and `.html`/`.htm`.

### 3. Linguistic Cleaning, Entity Mining & Graph NLP (`processing/`)
- **Linguistic Normalization (`TextCleaner`):** NFKC Unicode normalization, ligature expansion (`ﬁ`, `ﬂ`, `ﬀ`, etc.), smart punctuation normalization, broken end-of-line hyphenation repair, smart prose unwrapping, and cleaning telemetry.
- **Entity Extraction & Normalization (`InformationExtractor`):** Extracts emails, E.164/regional phone numbers, **ISO-8601 normalized dates**, currencies + numeric values, percentages, URLs, DOIs, arXiv IDs, reference IDs (`INV-*`, `PO-*`), and `Key: Value` pairs.
- **Quantitative NLP, Graph & RAG (`ScientificAnalyzer`):**
  - Shannon lexical entropy, Guiraud's Root TTR, Hapax Legomena ratio, Flesch Reading Ease, Flesch-Kincaid Grade, Coleman-Liau, and ARI.
  - Softmax-calibrated zero-shot document domain classifier (`invoice_financial`, `scientific_paper`, `resume_cv`, `legal_contract`, `tabular_dataset`, `technical_specification`, `general_document`).
  - Weighted power-iteration PageRank (**TextRank**) keyphrase extraction and extractive summarization.
  - Entity & concept co-occurrence **Knowledge Graph** with centrality & component metrics.
  - Structure-aware **RAG Semantic Chunker** (JSONL export) and 4-axis **Extraction Fidelity Score** (`A–D` grade).
- **Local AI & Machine Learning Engine (`ml/`):**
  - **Trainable ML Classifier (`TrainableDocumentClassifier`):** Supervised TF-IDF + Multinomial Naive Bayes (`fit`/`partial_fit`/`save`/`load`) blended into a hybrid ensemble with explainable top predictive features.
  - **Dense Semantic Vector RAG & Extractive Q&A (`SemanticEmbedder`):** Subword + n-gram local vector embeddings persisted in SQLite, fused with Okapi BM25 via Reciprocal Rank Fusion (`search_hybrid`), and intent-aware extractive Q&A with citations.
  - **Unsupervised Clustering & Anomaly Detection:** Spherical K-Means++ document clustering with silhouette auto-tuning and Z-score/centroid-distance outlier flagging.
  - **NER & Tone/Modality Analysis:** Contextual extraction of persons, organizations, and locations plus sentiment polarity, legal obligation density, and scientific hedging density.

### 4. Interfaces: Workbench UI, CLI, REST API & Persistent Corpus
- **Interactive UI (`app.py`):** 5-page editorial workbench (`Dashboard`, `Document Workbench`, `Visualization Studio`, `Corpus History`, `System & API`) with batch upload, built-in sample quick-runners, custom JSON schema mapper, 21 interactive SVG charts & graphs (donuts, scatter plots, line/area trends, grouped bars, similarity heatmaps, fidelity radars, reading-order ribbons, lollipop charts, box-and-whisker quartiles, cluster bubble maps, and knowledge graphs), Hybrid RAG Q&A, structural diff, and multi-format downloads (including `.sql`).
- **Multi-Format Exporters (`processing/exporters.py`):** Export Canonical IR JSON, Markdown, RAG JSONL, Table CSV, and executable **SQL (`.sql`)** scripts (`sqlite`, `postgresql`, `mysql`) with typed schemas.
- **Persistent SQLite Corpus (`storage/repository.py`):** Stores `DocumentIR` payloads with SHA-256 deduplication cache, **Okapi BM25** passage search across all documents, cross-document entity linking, and unified structural/entity diffing.
- **REST API Microservice (`api.py`):** Starlette + Uvicorn ASGI service with OpenAPI (`/openapi.json`), Swagger UI (`/docs`), `/health`, `/capabilities`, `/extract`, `/extract/batch`, `/extract/template`, `/corpus`, `/corpus/search`, and `/corpus/diff`.
- **CLI & Benchmarks (`cli.py`, `benchmarks/`):** `doctor`, `extract`, `serve`, and `benchmark` (OCR CER/WER, classifier Precision/Recall/Macro-F1, and throughput latency).
- **DevOps & Documentation (`Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`, `docs/`):** Containerized deployment, CI automation, formal [SRS](docs/SRS.md), and [Architecture & UML/DFD/ERD Diagrams](docs/ARCHITECTURE_AND_DIAGRAMS.md).

---

## 📁 Project Structure

```text
DocuStruct/
├── app.py                          # Streamlit Document Workbench UI
├── api.py                          # Starlette ASGI REST API microservice
├── cli.py                          # Batch extraction, diagnostics & server CLI
├── requirements.txt
│
├── core/
│   ├── schema.py                   # Canonical DocumentIR, blocks, tables, section tree
│   └── runtime.py                  # Live backend & Tesseract capability probing
│
├── extractors/
│   ├── document_extractor.py       # End-to-end pipeline orchestrator
│   ├── file_handler.py             # Magic-byte verification & SHA-256 provenance
│   ├── pdf_extractor.py            # XY-cut layout, typography, tables, hybrid OCR
│   ├── docx_extractor.py           # Interleaved DOCX + pure-OOXML fallback
│   ├── excel_extractor.py          # XLSX/XLSM/CSV/TSV extractor
│   ├── image_extractor.py          # CV (Sauvola/CLAHE/deskew) + Tesseract TSV OCR
│   └── text_extractor.py           # Multi-encoding TXT/MD/JSON/HTML parser
│
├── processing/
│   ├── text_cleaner.py             # Ligature, hyphenation, and prose normalization
│   ├── information_extractor.py    # Normalized entities, ISO dates, currencies, KVs
│   ├── table_profiler.py           # Header inference & column statistical profiling
│   ├── scientific_analyzer.py      # Entropy, readability, TextRank, KG, RAG, fidelity
│   └── exporters.py                # Markdown, JSONL, CSV, and JSON exporters
│
└── tests/                          # Automated unit, integration, and API test suite
```

---

## ⚙️ Installation & Usage

```bash
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Make sure **Tesseract OCR** is installed and available on `PATH` (or at `C:\Program Files\Tesseract-OCR\tesseract.exe`).

### 1. Launch the Streamlit Workbench
```bash
python -m streamlit run app.py
```

### 2. Launch the REST API Server
```bash
python cli.py serve --host 127.0.0.1 --port 8000
```
Endpoints:
- `GET /health` — Service liveness & engine version
- `GET /capabilities` — Runtime parser, OCR, and OpenCV diagnostics
- `POST /extract?format=ir|markdown|chunks|summary|legacy` — Multipart `file` upload extraction

### 3. Run the CLI
```bash
# Inspect environment & OCR readiness
python cli.py doctor

# Extract a file or directory into IR JSON, Markdown, and RAG JSONL
python cli.py extract sample.pdf --out output/ --format all
```

### 4. Run Benchmarks & Automated Tests
```bash
# Run OCR CER/WER, Classifier Macro-F1 & Latency Benchmarks
python cli.py benchmark

# Download & evaluate against online open-source datasets (FUNSD, Invoices, LEDGAR, arXiv, Penguins, PEP8, FastAPI)
python cli.py benchmark --open-source --out output/open_source_report.json

# Run full automated test suite
python -m unittest discover -s tests -v
```

### 5. Docker Deployment
```bash
docker compose up --build
```
- UI available at `http://localhost:8501`
- REST API & Swagger Docs available at `http://localhost:8000/docs`

---

## 👨‍💻 Author

**Talha Siddique**  
GitHub: https://github.com/Talha-siddiqueee
