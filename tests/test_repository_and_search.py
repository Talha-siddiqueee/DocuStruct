import tempfile
import unittest
from pathlib import Path

from extractors.document_extractor import DocumentExtractor
from processing.schema_mapper import map_to_custom_schema
from storage.repository import CorpusRepository


class TestRepositorySearchAndSchema(unittest.TestCase):
    def test_sqlite_persistence_cache_bm25_links_and_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            repo = CorpusRepository(tmp_dir / "corpus.db")

            doc1 = tmp_dir / "v1.txt"
            doc1.write_text(
                "PROJECT PROPOSAL\n\n"
                "Author: Alice\nEmail: team@acme.io\nRef: REF-100\n\n"
                "Architecture uses layout reconstruction and Okapi BM25 ranking.",
                encoding="utf-8",
            )
            doc2 = tmp_dir / "v2.txt"
            doc2.write_text(
                "PROJECT PROPOSAL\n\n"
                "Author: Alice\nEmail: team@acme.io\nRef: REF-200\n\n"
                "Architecture uses layout reconstruction, Okapi BM25 ranking, and graph centrality.",
                encoding="utf-8",
            )

            res1 = DocumentExtractor.extract(doc1)
            res2 = DocumentExtractor.extract(doc2)

            id1 = repo.save_extraction(res1)
            id2 = repo.save_extraction(res2)
            self.assertNotEqual(id1, id2)
            self.assertEqual(len(repo.list_documents()), 2)

            # SHA-256 cache hit
            cached = repo.get_by_sha256(res1["ir"]["provenance"]["sha256"])
            self.assertIsNotNone(cached)
            self.assertTrue(cached["cache_hit"])

            # BM25 search
            hits = repo.search_bm25("graph centrality", top_k=5)
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(hits[0]["file_name"], "v2.txt")

            # Semantic & Hybrid search + Extractive RAG Q&A
            sem_hits = repo.search_semantic("Okapi ranking centrality", top_k=5)
            self.assertGreaterEqual(len(sem_hits), 1)
            hyb_hits = repo.search_hybrid("graph centrality architecture", top_k=5)
            self.assertGreaterEqual(len(hyb_hits), 1)
            qa = repo.answer_question("What does architecture use?", top_k=3)
            self.assertIn("BM25", qa["answer"])
            self.assertGreater(len(qa["citations"]), 0)

            # Clustering & anomaly check
            clu = repo.cluster_corpus()
            self.assertGreaterEqual(clu["k"], 1)

            # Cross-document entity link (shared email team@acme.io)
            links = repo.get_entity_cross_links(min_docs=2)
            self.assertTrue(any(lk["normalized_value"] == "team@acme.io" for lk in links))

            # Structural & entity diff
            diff = repo.compare_documents(id1, id2)
            self.assertGreater(diff["text_similarity_ratio"], 0.7)
            self.assertIn("reference_id:REF-200", diff["added_entities"])
            self.assertIn("reference_id:REF-100", diff["removed_entities"])

    def test_custom_schema_mapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "inv.txt"
            p.write_text(
                "Invoice Number: INV-909\nCustomer Name: Bob\nEmail: bob@test.co\nDate: 2026-12-01\nTotal Amount: $550.00\n",
                encoding="utf-8",
            )
            res = DocumentExtractor.extract(p)
            mapped = map_to_custom_schema(res["ir"], ["invoice_number", "email", "date", "total", "missing_field"])
            self.assertEqual(mapped["mapped"]["invoice_number"], "INV-909")
            self.assertEqual(mapped["mapped"]["email"], "bob@test.co")
            self.assertEqual(mapped["mapped"]["date"], "2026-12-01")
            self.assertEqual(mapped["mapped"]["total"], "$550.00")
            self.assertEqual(mapped["sources"]["total"], "key_value:Total Amount")
            self.assertEqual(mapped["missing_fields"], ["missing_field"])
            self.assertEqual(mapped["coverage_ratio"], 0.8)


if __name__ == "__main__":
    unittest.main()
