import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import api
from storage.repository import CorpusRepository


async def _call_asgi(method: str, path: str, *, query: bytes = b"", headers: list | None = None, body: bytes = b""):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query,
        "headers": headers or [],
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }
    sent = False
    status_code = 500
    resp_headers = {}
    chunks = []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status_code, resp_headers
        if message["type"] == "http.response.start":
            status_code = message["status"]
            resp_headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await api.app(scope, receive, send)
    return status_code, resp_headers, b"".join(chunks)


def _multipart_file(field_name: str, filename: str, content: bytes, extra_fields: dict | None = None):
    boundary = "----DocuStructTestBoundary"
    parts = []
    for k, v in (extra_fields or {}).items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8")
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    headers = [(b"content-type", f"multipart/form-data; boundary={boundary}".encode("ascii"))]
    return headers, b"".join(parts)


class TestRESTAPI(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._prev_repo = getattr(api.app.state, "repo", None)
        api.app.state.repo = CorpusRepository(Path(self._tmp.name) / "api_test.db")

    def tearDown(self):
        api.app.state.repo = self._prev_repo
        self._tmp.cleanup()

    def test_health_capabilities_and_openapi_docs(self):
        status, _, body = asyncio.run(_call_asgi("GET", "/health"))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ok")

        status2, _, body2 = asyncio.run(_call_asgi("GET", "/capabilities"))
        self.assertEqual(status2, 200)
        self.assertIn("ocr_ready", json.loads(body2))

        status3, _, body3 = asyncio.run(_call_asgi("GET", "/openapi.json"))
        self.assertEqual(status3, 200)
        spec = json.loads(body3)
        self.assertEqual(spec["openapi"], "3.0.3")
        self.assertIn("/extract/batch", spec["paths"])

        status4, _, body4 = asyncio.run(_call_asgi("GET", "/docs"))
        self.assertEqual(status4, 200)
        self.assertIn("swagger-ui", body4.decode("utf-8"))

    def test_extract_cache_template_and_corpus_endpoints(self):
        content = b"INVOICE SUMMARY\n\nInvoice Number: INV-777\nEmail: ap@northwind.co\nTotal Amount: $950.00\n"
        headers, body_bytes = _multipart_file("file", "invoice.txt", content)

        status, _, body = asyncio.run(_call_asgi("POST", "/extract", headers=headers, body=body_bytes))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["schema_version"], "2.0")

        # Second call hits SHA-256 cache when format=summary
        status_s, _, body_s = asyncio.run(_call_asgi("POST", "/extract", query=b"format=summary", headers=headers, body=body_bytes))
        self.assertEqual(status_s, 200)
        self.assertTrue(json.loads(body_s)["cache_hit"])

        # Custom schema template mapping
        t_headers, t_body = _multipart_file("file", "invoice.txt", content, {"fields": "invoice_number, email, total, budget"})
        status_t, _, body_t = asyncio.run(_call_asgi("POST", "/extract/template", headers=t_headers, body=t_body))
        self.assertEqual(status_t, 200)
        mapped = json.loads(body_t)
        self.assertEqual(mapped["mapped"]["invoice_number"], "INV-777")
        self.assertEqual(mapped["mapped"]["total"], "$950.00")
        self.assertEqual(mapped["mapped"]["budget"]["value"], 950.0)

        # Corpus list + BM25 search
        status_c, _, body_c = asyncio.run(_call_asgi("GET", "/corpus"))
        self.assertEqual(status_c, 200)
        self.assertEqual(len(json.loads(body_c)["documents"]), 1)

        status_q, _, body_q = asyncio.run(_call_asgi("GET", "/corpus/search", query=b"q=INV-777"))
        self.assertEqual(status_q, 200)
        self.assertGreaterEqual(json.loads(body_q)["total_hits"], 1)

    def test_ml_classification_semantic_search_qa_and_clusters_endpoints(self):
        docs = [
            ("inv.txt", b"INVOICE INV-801\nTotal Amount Due: $1,420.00\nPayment Date: 2026-10-12\n"),
            ("paper.txt", b"Abstract. Transformer neural embeddings improve retrieval precision on benchmark datasets.\n"),
            ("legal.txt", b"Whereas the Borrower shall indemnify Northwind Corp. pursuant to arbitration clause.\n"),
        ]
        for fname, content in docs:
            headers, body_bytes = _multipart_file("file", fname, content)
            status, _, _ = asyncio.run(_call_asgi("POST", "/extract", headers=headers, body=body_bytes))
            self.assertEqual(status, 200)

        st_sem, _, body_sem = asyncio.run(_call_asgi("GET", "/corpus/semantic-search", query=b"q=transformer+retrieval&mode=hybrid"))
        self.assertEqual(st_sem, 200)
        sem_data = json.loads(body_sem)
        self.assertGreaterEqual(sem_data["total_hits"], 1)
        self.assertEqual(sem_data["hits"][0]["file_name"], "paper.txt")

        st_qa, _, body_qa = asyncio.run(_call_asgi("GET", "/corpus/qa", query=b"q=How+much+is+the+invoice+amount+due"))
        self.assertEqual(st_qa, 200)
        qa_data = json.loads(body_qa)
        self.assertIn("$1,420.00", qa_data["answer"])

        st_clu, _, body_clu = asyncio.run(_call_asgi("GET", "/corpus/clusters", query=b"k=2"))
        self.assertEqual(st_clu, 200)
        clu_data = json.loads(body_clu)
        self.assertEqual(clu_data["clustering"]["k"], 2)

        ml_payload = json.dumps({"text": "Whereas the Borrower covenants pursuant to Section 5 indemnification", "file_extension": ".txt"}).encode("utf-8")
        st_ml, _, body_ml = asyncio.run(
            _call_asgi("POST", "/ml/classify", headers=[(b"content-type", b"application/json")], body=ml_payload)
        )
        self.assertEqual(st_ml, 200)
        ml_data = json.loads(body_ml)
        self.assertEqual(ml_data["hybrid_classification"]["predicted_domain"], "legal_contract")
        self.assertEqual(ml_data["tone_modality"]["dominant_modality"], "prescriptive_legal")

        # Direct SQL conversion via /extract?format=sql and /convert/sql
        csv_h, csv_b = _multipart_file("file", "items.csv", b"item,qty,price\nPen,3,$2.50\nNotebook,2,$5.00\n")
        st_sql1, hdr_sql1, body_sql1 = asyncio.run(_call_asgi("POST", "/extract", query=b"format=sql&dialect=sqlite", headers=csv_h, body=csv_b))
        self.assertEqual(st_sql1, 200)
        self.assertIn("application/sql", hdr_sql1["content-type"])
        self.assertIn('CREATE TABLE IF NOT EXISTS "items"', body_sql1.decode("utf-8"))

        st_sql2, hdr_sql2, body_sql2 = asyncio.run(_call_asgi("POST", "/convert/sql", query=b"dialect=postgresql&tables_only=true", headers=csv_h, body=csv_b))
        self.assertEqual(st_sql2, 200)
        self.assertIn("items.sql", hdr_sql2["content-disposition"])
        self.assertIn("DOUBLE PRECISION", body_sql2.decode("utf-8"))
        self.assertNotIn("docustruct_documents", body_sql2.decode("utf-8"))

    def test_extract_missing_file_returns_400(self):
        boundary = "----EmptyBoundary"
        multipart_body = f"--{boundary}--\r\n".encode("utf-8")
        headers = [(b"content-type", f"multipart/form-data; boundary={boundary}".encode("ascii"))]
        status, _, body = asyncio.run(_call_asgi("POST", "/extract", headers=headers, body=multipart_body))
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(body))


if __name__ == "__main__":
    unittest.main()
