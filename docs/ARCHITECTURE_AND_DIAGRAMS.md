# System Architecture & Engineering Diagrams

## 1. Data Flow Diagram (DFD Level 0 — Context Diagram)

```mermaid
flowchart LR
    U["User / Client System"] -->|Upload File, Query, Schema| DS["DocuStruct Platform (UI / CLI / REST API)"]
    DS -->|IR JSON, Markdown, RAG JSONL, CSV, Diff| U
    DS <-->|Persist / Cache / BM25 Index| DB[("SQLite Corpus DB")]
    DS <-->|OCR Invocation| TESS["Tesseract OCR Engine"]
```

---

## 2. Data Flow Diagram (DFD Level 1 — Internal Pipeline)

```mermaid
flowchart TD
    IN["1.0 Ingestion & Magic-Byte Validation (FileHandler)"] --> CACHE{"SHA-256 Cache Hit?"}
    CACHE -- Yes --> RET["Return Cached DocumentIR"]
    CACHE -- No --> EXT["2.0 Format-Specific Extraction (PDF / DOCX / XLSX / Image / Text)"]
    EXT --> CLN["3.0 Linguistic Normalization (TextCleaner)"]
    CLN --> IR["4.0 Canonical IR Assembly & Section Tree"]
    IR --> ENT["5.0 Entity Mining & Schema Mapping"]
    IR --> NLP["6.0 Entropy, Readability, Classifier, TextRank, KG & RAG Chunking"]
    ENT --> QUAL["7.0 4-Axis Extraction Fidelity Scoring"]
    NLP --> QUAL
    QUAL --> PERSIST["8.0 SQLite Persistence & BM25 Indexing"]
    PERSIST --> EXP["9.0 Exporters (IR JSON / MD / JSONL / CSV)"]
```

---

## 3. Sequence Diagram — Extraction & Caching Flow

```mermaid
sequenceDiagram
    actor User
    participant UI as Workbench / REST API
    participant Repo as CorpusRepository (SQLite)
    participant Pipe as DocumentExtractor
    participant NLP as ScientificAnalyzer

    User->>UI: Upload document + config
    UI->>Repo: get_by_sha256(sha256)
    alt Cache Hit
        Repo-->>UI: Cached DocumentIR (cache_hit=true)
    else Cache Miss
        UI->>Pipe: extract(file_path)
        Pipe->>Pipe: Validate + Format Extractor + TextCleaner
        Pipe->>NLP: Entities + Entropy + TextRank + KG + Chunks + Quality
        NLP-->>Pipe: Analytics & Quality Payload
        Pipe-->>UI: DocumentIR + Markdown + JSONL
        UI->>Repo: save_extraction(result)
    end
    UI-->>User: Render / Return Structured Output
```

---

## 4. Entity-Relationship Diagram (SQLite Corpus Store)

```mermaid
erDiagram
    DOCUMENTS ||--o{ CHUNKS : contains
    DOCUMENTS ||--o{ ENTITIES : indexes

    DOCUMENTS {
        int id PK
        text sha256 UK
        text file_name
        text file_extension
        text document_type
        text domain
        real fidelity_score
        text fidelity_grade
        int total_entities
        int total_tables
        int total_chunks
        real processing_time_ms
        text created_at_utc
        text result_json
    }

    CHUNKS {
        int id PK
        int doc_id FK
        text chunk_id
        text chunk_type
        text section_path
        text text
        int token_count
    }

    ENTITIES {
        int id PK
        int doc_id FK
        text entity_type
        text entity_value
        text normalized_value
    }
```

---

## 5. UML Class Overview

```mermaid
classDiagram
    class DocumentExtractor {
        +EXTRACTOR_MAP: dict
        +extract(file_path) dict
        +clean_nested_data(value) Any
    }
    class FileHandler {
        +SUPPORTED_EXTENSIONS: set
        +validate_files() bool
        +compute_sha256() str
        +detect_mime_signature() tuple
        +build_provenance() ProvenanceInfo
    }
    class TextCleaner {
        +clean() dict
        +repair_line_hyphenations(text) tuple
        +unwrap_prose_continuations(text) tuple
    }
    class InformationExtractor {
        +extract_emails() list
        +extract_phone_numbers() list
        +extract_dates() list
        +extract_all() dict
    }
    class ScientificAnalyzer {
        +compute_lexical_metrics(text) dict
        +classify_document(text) dict
        +extract_keyphrases_and_summary(text) dict
        +build_knowledge_graph(...) dict
        +build_semantic_chunks(...) list
        +compute_quality_score(...) dict
    }
    class CorpusRepository {
        +save_extraction(result) int
        +get_by_sha256(sha256) dict
        +search_bm25(query) list
        +get_entity_cross_links() list
        +compare_documents(a, b) dict
    }

    DocumentExtractor --> FileHandler
    DocumentExtractor --> TextCleaner
    DocumentExtractor --> InformationExtractor
    DocumentExtractor --> ScientificAnalyzer
    CorpusRepository ..> DocumentExtractor : stores output
```
