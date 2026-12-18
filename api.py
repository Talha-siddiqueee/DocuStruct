"""ASGI REST API microservice for DocuStruct (Starlette + Uvicorn).

Endpoints:
    GET  /health            Service liveness
    GET  /capabilities      Runtime backend & OCR diagnostics
    GET  /openapi.json      OpenAPI 3.0.3 specification
    GET  /docs              Interactive Swagger UI
    POST /extract           Single document extraction + optional SHA-256 cache
    POST /extract/batch     Multi-file or ZIP archive extraction
    POST /extract/template  Custom JSON field schema mapping
    GET  /corpus            List persisted corpus filings
    GET  /corpus/search     Okapi BM25 search across persisted RAG chunks
    GET  /corpus/diff       Structural & entity diff between two document IDs
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import zipfile
from pathlib import Path

from starlette.applications import Starlette
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse
from starlette.routing import Route

from core.runtime import detect_runtime_capabilities
from core.schema import ENGINE_VERSION
from extractors.document_extractor import DocumentExtractor
from extractors.file_handler import FileHandler
from ml.classifier import classify_hybrid
from ml.nlp_enrichment import analyze_tone_and_modality, extract_named_entities
from processing.exporters import to_sql
from processing.information_extractor import InformationExtractor
from processing.schema_mapper import map_to_custom_schema
from processing.scientific_analyzer import ScientificAnalyzer
from storage.repository import CorpusRepository


def _get_repo(request) -> CorpusRepository:
    repo = getattr(request.app.state, "repo", None)
    if repo is None:
        repo = CorpusRepository()
        request.app.state.repo = repo
    return repo


def _safe_filename(name: str | None) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(name or "document.txt").name) or "document.txt"


async def health(_request):
    return JSONResponse({"status": "ok", "service": "DocuStruct", "engine_version": ENGINE_VERSION})


async def capabilities(_request):
    return JSONResponse(detect_runtime_capabilities().to_dict())


async def openapi_spec(_request):
    spec = {
        "openapi": "3.0.3",
        "info": {
            "title": "DocuStruct Intelligent Document Engineering API",
            "version": ENGINE_VERSION,
            "description": "Multi-format document extraction, canonical IR v2, TextRank NLP, BM25 corpus search, and RAG chunking.",
        },
        "paths": {
            "/health": {"get": {"summary": "Service health check", "responses": {"200": {"description": "Healthy"}}}},
            "/capabilities": {"get": {"summary": "Runtime parser and OCR diagnostics", "responses": {"200": {"description": "Capabilities JSON"}}}},
            "/extract": {
                "post": {
                    "summary": "Extract a single document into canonical IR, Markdown, RAG JSONL, or SQL",
                    "parameters": [
                        {"name": "format", "in": "query", "schema": {"type": "string", "enum": ["ir", "markdown", "chunks", "sql", "summary", "legacy"]}},
                        {"name": "dialect", "in": "query", "schema": {"type": "string", "enum": ["sqlite", "postgresql", "mysql"], "default": "sqlite"}},
                        {"name": "use_cache", "in": "query", "schema": {"type": "boolean", "default": True}},
                        {"name": "persist", "in": "query", "schema": {"type": "boolean", "default": True}},
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {"multipart/form-data": {"schema": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}}},
                    },
                    "responses": {"200": {"description": "Extraction result"}, "400": {"description": "Invalid input"}},
                }
            },
            "/convert/sql": {
                "post": {
                    "summary": "Directly convert an uploaded document into an executable .sql script",
                    "parameters": [
                        {"name": "dialect", "in": "query", "schema": {"type": "string", "enum": ["sqlite", "postgresql", "mysql"], "default": "sqlite"}},
                        {"name": "tables_only", "in": "query", "schema": {"type": "boolean", "default": False}},
                    ],
                    "responses": {"200": {"description": "Executable SQL file"}},
                }
            },
            "/extract/batch": {
                "post": {
                    "summary": "Extract multiple files or a ZIP archive into the corpus",
                    "responses": {"200": {"description": "Batch summary"}},
                }
            },
            "/extract/template": {
                "post": {
                    "summary": "Extract and map fields onto a custom target schema (comma-separated 'fields')",
                    "responses": {"200": {"description": "Mapped schema payload"}},
                }
            },
            "/corpus": {"get": {"summary": "List persisted corpus filings", "responses": {"200": {"description": "Document list"}}}},
            "/corpus/search": {
                "get": {
                    "summary": "Okapi BM25 search across all persisted RAG chunks",
                    "parameters": [{"name": "q", "in": "query", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "Ranked search hits"}},
                }
            },
            "/corpus/diff": {
                "get": {
                    "summary": "Compare two persisted documents by doc_id",
                    "parameters": [
                        {"name": "a", "in": "query", "required": True, "schema": {"type": "integer"}},
                        {"name": "b", "in": "query", "required": True, "schema": {"type": "integer"}},
                    ],
                    "responses": {"200": {"description": "Structural & entity diff"}},
                }
            },
            "/corpus/semantic-search": {
                "get": {
                    "summary": "Hybrid BM25 + dense semantic vector search across RAG chunks",
                    "parameters": [
                        {"name": "q", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "mode", "in": "query", "schema": {"type": "string", "enum": ["hybrid", "semantic", "bm25"]}},
                    ],
                    "responses": {"200": {"description": "Ranked semantic & hybrid search hits"}},
                }
            },
            "/corpus/qa": {
                "get": {
                    "summary": "Grounded extractive RAG Q&A with document citations",
                    "parameters": [{"name": "q", "in": "query", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "Grounded answer and citations"}},
                }
            },
            "/corpus/clusters": {
                "get": {
                    "summary": "Unsupervised Spherical K-Means topic clustering and anomaly detection",
                    "parameters": [{"name": "k", "in": "query", "required": False, "schema": {"type": "integer"}}],
                    "responses": {"200": {"description": "Topic clusters and anomaly report"}},
                }
            },
            "/ml/classify": {
                "post": {
                    "summary": "Explainable ML domain classification, NER, and tone/modality analysis",
                    "responses": {"200": {"description": "ML classification and NLP enrichment"}},
                }
            },
        },
    }
    return JSONResponse(spec)


async def swagger_docs(_request):
    html_page = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>DocuStruct API Docs</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css"/>
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>SwaggerUIBundle({ url: '/openapi.json', dom_id: '#swagger-ui' });</script>
</body>
</html>"""
    return HTMLResponse(html_page)


async def extract_endpoint(request):
    try:
        form = await request.form()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": f"Invalid multipart payload: {exc}"}, status_code=400)

    try:
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            return JSONResponse({"error": "Missing multipart 'file' field."}, status_code=400)

        output_format = str(form.get("format") or request.query_params.get("format") or "ir").lower()
        use_cache = str(request.query_params.get("use_cache", "true")).lower() != "false"
        persist = str(request.query_params.get("persist", "true")).lower() != "false"
        try:
            chunk_tokens = int(form.get("chunk_tokens") or 220)
        except (TypeError, ValueError):
            chunk_tokens = 220

        raw_bytes = await upload.read()
        safe_name = _safe_filename(getattr(upload, "filename", None))
    finally:
        await form.close()

    repo = _get_repo(request)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    result = repo.get_by_sha256(sha256) if use_cache else None

    if result is None:
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                fpath = Path(tmp_dir) / safe_name
                fpath.write_bytes(raw_bytes)
                result = DocumentExtractor.extract(fpath, chunk_tokens=chunk_tokens)
            if persist:
                doc_id = repo.save_extraction(result)
                result["doc_id"] = doc_id
        except (ValueError, FileNotFoundError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"Extraction failed: {exc}"}, status_code=500)

    if output_format == "markdown":
        return PlainTextResponse(result["markdown"], media_type="text/markdown; charset=utf-8")
    if output_format == "chunks":
        return PlainTextResponse(result["chunks_jsonl"], media_type="application/x-ndjson; charset=utf-8")
    if output_format == "sql":
        dialect = str(request.query_params.get("dialect") or "sqlite").lower()
        tables_only = str(request.query_params.get("tables_only") or "false").lower() == "true"
        try:
            sql_text = to_sql(result["ir"], dialect=dialect, include_metadata_tables=not tables_only)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return PlainTextResponse(sql_text, media_type="application/sql; charset=utf-8")
    if output_format == "summary":
        return JSONResponse({"file_name": result["file_name"], "cache_hit": result.get("cache_hit", False), **result["summary"]})
    if output_format == "legacy":
        return JSONResponse(
            {
                "file_name": result["file_name"],
                "file_extension": result["file_extension"],
                "document_type": result["document_type"],
                "data": result["data"],
                "cleaned_data": result["cleaned_data"],
            }
        )
    return JSONResponse(result["ir"])


async def extract_batch_endpoint(request):
    try:
        form = await request.form()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": f"Invalid multipart payload: {exc}"}, status_code=400)

    items = []
    try:
        for _key, val in form.multi_items():
            if hasattr(val, "read"):
                items.append((_safe_filename(getattr(val, "filename", None)), await val.read()))
    finally:
        await form.close()

    if not items:
        return JSONResponse({"error": "No files uploaded for batch extraction."}, status_code=400)

    repo = _get_repo(request)
    processed = []
    errors = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        candidate_paths = []

        for name, raw in items:
            fpath = tmp_root / name
            fpath.write_bytes(raw)
            if fpath.suffix.lower() == ".zip":
                with zipfile.ZipFile(fpath, "r") as zf:
                    for member in zf.infolist():
                        if member.is_dir():
                            continue
                        sub_name = _safe_filename(Path(member.filename).name)
                        if Path(sub_name).suffix.lower() in FileHandler.SUPPORTED_EXTENSIONS:
                            target = tmp_root / f"zip_{len(candidate_paths)}_{sub_name}"
                            target.write_bytes(zf.read(member.filename))
                            candidate_paths.append((sub_name, target))
            else:
                candidate_paths.append((name, fpath))

        for orig_name, target in candidate_paths:
            try:
                res = DocumentExtractor.extract(target)
                doc_id = repo.save_extraction(res)
                processed.append({"doc_id": doc_id, "file_name": orig_name, **res["summary"]})
            except Exception as exc:  # noqa: BLE001
                errors.append({"file_name": orig_name, "error": str(exc)})

    return JSONResponse({"processed_count": len(processed), "error_count": len(errors), "documents": processed, "errors": errors})


async def extract_template_endpoint(request):
    try:
        form = await request.form()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": f"Invalid multipart payload: {exc}"}, status_code=400)

    try:
        upload = form.get("file")
        raw_fields = str(form.get("fields") or request.query_params.get("fields") or "")
        if upload is None or not hasattr(upload, "read"):
            return JSONResponse({"error": "Missing multipart 'file' field."}, status_code=400)
        raw_bytes = await upload.read()
        safe_name = _safe_filename(getattr(upload, "filename", None))
    finally:
        await form.close()

    try:
        field_list = json.loads(raw_fields) if raw_fields.strip().startswith("[") else [f.strip() for f in raw_fields.split(",") if f.strip()]
    except json.JSONDecodeError:
        field_list = [f.strip() for f in raw_fields.split(",") if f.strip()]

    if not field_list:
        return JSONResponse({"error": "Provide comma-separated or JSON array 'fields'."}, status_code=400)

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fpath = Path(tmp_dir) / safe_name
            fpath.write_bytes(raw_bytes)
            result = DocumentExtractor.extract(fpath)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=400)

    mapped = map_to_custom_schema(result["ir"], field_list)
    return JSONResponse({"file_name": result["file_name"], **mapped})


async def corpus_list(request):
    repo = _get_repo(request)
    return JSONResponse({"documents": repo.list_documents(), "entity_cross_links": repo.get_entity_cross_links()})


async def corpus_search(request):
    query = str(request.query_params.get("q") or "").strip()
    if not query:
        return JSONResponse({"error": "Query parameter 'q' is required."}, status_code=400)
    top_k = int(request.query_params.get("top_k") or 10)
    repo = _get_repo(request)
    hits = repo.search_bm25(query, top_k=top_k)
    return JSONResponse({"query": query, "total_hits": len(hits), "hits": hits})


async def corpus_diff(request):
    try:
        a = int(request.query_params["a"])
        b = int(request.query_params["b"])
    except (KeyError, ValueError):
        return JSONResponse({"error": "Integer query parameters 'a' and 'b' are required."}, status_code=400)
    repo = _get_repo(request)
    try:
        return JSONResponse(repo.compare_documents(a, b))
    except KeyError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)


async def corpus_semantic_search(request):
    query = str(request.query_params.get("q") or "").strip()
    if not query:
        return JSONResponse({"error": "Query parameter 'q' is required."}, status_code=400)
    mode = str(request.query_params.get("mode") or "hybrid").lower()
    top_k = int(request.query_params.get("top_k") or 10)
    repo = _get_repo(request)
    if mode == "semantic":
        hits = repo.search_semantic(query, top_k=top_k)
    elif mode == "bm25":
        hits = repo.search_bm25(query, top_k=top_k)
    else:
        hits = repo.search_hybrid(query, top_k=top_k)
    clean_hits = [{k: v for k, v in h.items() if k != "text"} for h in hits]
    return JSONResponse({"query": query, "mode": mode, "total_hits": len(clean_hits), "hits": clean_hits})


async def corpus_qa(request):
    query = str(request.query_params.get("q") or "").strip()
    if not query:
        return JSONResponse({"error": "Query parameter 'q' is required."}, status_code=400)
    top_k = int(request.query_params.get("top_k") or 5)
    repo = _get_repo(request)
    return JSONResponse(repo.answer_question(query, top_k=top_k))


async def corpus_clusters(request):
    raw_k = request.query_params.get("k")
    try:
        k = int(raw_k) if raw_k is not None and str(raw_k).strip() != "" else None
    except ValueError:
        return JSONResponse({"error": "Query parameter 'k' must be an integer."}, status_code=400)
    repo = _get_repo(request)
    return JSONResponse(
        {
            "clustering": repo.cluster_corpus(n_clusters=k),
            "anomalies": repo.detect_corpus_anomalies(),
        }
    )


async def ml_classify_endpoint(request):
    ctype = (request.headers.get("content-type") or "").lower()
    text = ""
    ext = ".txt"

    if "application/json" in ctype:
        try:
            payload = await request.json()
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"Invalid JSON payload: {exc}"}, status_code=400)
        text = str(payload.get("text") or "")
        ext = str(payload.get("file_extension") or ".txt")
    else:
        try:
            form = await request.form()
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"Invalid payload: {exc}"}, status_code=400)
        try:
            upload = form.get("file")
            if upload is not None and hasattr(upload, "read"):
                raw_bytes = await upload.read()
                safe_name = _safe_filename(getattr(upload, "filename", None))
                with tempfile.TemporaryDirectory() as tmp_dir:
                    fpath = Path(tmp_dir) / safe_name
                    fpath.write_bytes(raw_bytes)
                    res = DocumentExtractor.extract(fpath)
                return JSONResponse(res["ir"]["analytics"]["ml_insights"])
            text = str(form.get("text") or "")
            ext = str(form.get("file_extension") or ".txt")
        finally:
            await form.close()

    if not text.strip():
        return JSONResponse({"error": "Provide non-empty 'text' or multipart 'file'."}, status_code=400)

    ents = InformationExtractor(text).extract_all()
    heur = ScientificAnalyzer.classify_document(text, file_extension=ext, entities=ents)
    hybrid = classify_hybrid(text, file_extension=ext, heuristic_probs=heur.get("probabilities"))
    return JSONResponse(
        {
            "hybrid_classification": hybrid,
            "named_entities": extract_named_entities(text),
            "tone_modality": analyze_tone_and_modality(text),
        }
    )


async def convert_sql_endpoint(request):
    try:
        form = await request.form()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": f"Invalid multipart payload: {exc}"}, status_code=400)

    try:
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            return JSONResponse({"error": "Missing multipart 'file' field."}, status_code=400)
        dialect = str(form.get("dialect") or request.query_params.get("dialect") or "sqlite").lower()
        tables_only = str(form.get("tables_only") or request.query_params.get("tables_only") or "false").lower() == "true"
        raw_bytes = await upload.read()
        safe_name = _safe_filename(getattr(upload, "filename", None))
    finally:
        await form.close()

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fpath = Path(tmp_dir) / safe_name
            fpath.write_bytes(raw_bytes)
            result = DocumentExtractor.extract(fpath)
        sql_text = to_sql(result["ir"], dialect=dialect, include_metadata_tables=not tables_only)
    except (ValueError, FileNotFoundError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": f"SQL conversion failed: {exc}"}, status_code=500)

    stem = re.sub(r"[^\w\-]+", "_", Path(safe_name).stem).strip("_") or "docustruct"
    return PlainTextResponse(
        sql_text,
        media_type="application/sql; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{stem}.sql"'},
    )


routes = [
    Route("/health", health, methods=["GET"]),
    Route("/capabilities", capabilities, methods=["GET"]),
    Route("/openapi.json", openapi_spec, methods=["GET"]),
    Route("/docs", swagger_docs, methods=["GET"]),
    Route("/extract", extract_endpoint, methods=["POST"]),
    Route("/extract/batch", extract_batch_endpoint, methods=["POST"]),
    Route("/extract/template", extract_template_endpoint, methods=["POST"]),
    Route("/convert/sql", convert_sql_endpoint, methods=["POST"]),
    Route("/corpus", corpus_list, methods=["GET"]),
    Route("/corpus/search", corpus_search, methods=["GET"]),
    Route("/corpus/semantic-search", corpus_semantic_search, methods=["GET"]),
    Route("/corpus/qa", corpus_qa, methods=["GET"]),
    Route("/corpus/clusters", corpus_clusters, methods=["GET"]),
    Route("/corpus/diff", corpus_diff, methods=["GET"]),
    Route("/ml/classify", ml_classify_endpoint, methods=["POST"]),
]

app = Starlette(debug=False, routes=routes)
