import tempfile
import unittest
from pathlib import Path

import cli
from ml.classifier import TrainableDocumentClassifier, classify_hybrid
from ml.clustering import cluster_documents, detect_anomalies
from ml.embeddings import SemanticEmbedder, answer_question_over_passages, cosine_similarity
from ml.nlp_enrichment import analyze_tone_and_modality, extract_named_entities


class TestMLIntelligence(unittest.TestCase):
    def test_semantic_embedder_similarity_and_extractive_qa(self):
        emb = SemanticEmbedder(dim=192)
        v1 = emb.embed("Invoice total amount due is $1,250.00 payable by wire transfer.")
        v2 = emb.embed("Total invoice payment amount due for billing")
        v3 = emb.embed("Quantum chromodynamics lattice simulation parameters")
        self.assertGreater(cosine_similarity(v1, v2), cosine_similarity(v1, v3))

        passages = [
            {
                "doc_id": 1,
                "file_name": "inv.txt",
                "chunk_id": "chk-001",
                "section_path": ["Billing"],
                "score": 0.9,
                "text": "The invoice was issued on 2026-11-15. The total amount due is $1,250.00 USD.",
            },
            {
                "doc_id": 2,
                "file_name": "notes.txt",
                "chunk_id": "chk-002",
                "section_path": ["General"],
                "score": 0.3,
                "text": "Office supplies were ordered last Monday for the conference room.",
            },
        ]
        qa = answer_question_over_passages("How much is the total amount due?", passages, embedder=emb)
        self.assertEqual(qa["intent"], "money")
        self.assertIn("$1,250.00", qa["answer"])
        self.assertEqual(qa["citations"][0]["file_name"], "inv.txt")

    def test_trainable_classifier_fit_partial_fit_save_load_and_hybrid(self):
        samples = [
            ("invoice_financial", "Invoice INV-101 Subtotal $400 Total Due $440 VAT 10%"),
            ("invoice_financial", "Billing receipt PO-222 Amount due 900 USD"),
            ("legal_contract", "Whereas the Borrower covenants pursuant to Section 4 indemnification"),
            ("legal_contract", "Governing law arbitration severability and termination clause"),
            ("scientific_paper", "Abstract. Hypothesis and theorem evaluation on benchmark dataset"),
            ("scientific_paper", "Experiments show empirical accuracy improvement over baseline"),
        ]
        clf = TrainableDocumentClassifier().fit(samples)
        clf.partial_fit([("technical_specification", "REST API endpoint JSON schema deployment latency")])

        pred = clf.predict("Whereas the Borrower shall indemnify pursuant to arbitration clause")
        self.assertEqual(pred["predicted_domain"], "legal_contract")
        self.assertGreater(len(pred["top_features"]), 0)

        with tempfile.TemporaryDirectory() as tmp:
            mpath = Path(tmp) / "model.json"
            clf.save(mpath)
            loaded = TrainableDocumentClassifier.load(mpath)
            ev = loaded.evaluate(samples)
            self.assertEqual(ev["accuracy"], 1.0)

        hyb_only = classify_hybrid(
            "Abstract. Empirical dataset experiments and arXiv theorem",
            file_extension=".pdf",
        )
        self.assertEqual(hyb_only["predicted_domain"], "scientific_paper")
        self.assertEqual(hyb_only["model_type"], "tfidf_multinomial_nb")

        hyb = classify_hybrid(
            "Abstract. Empirical dataset experiments and arXiv theorem",
            file_extension=".pdf",
            heuristic_probs={"scientific_paper": 0.95, "general_document": 0.05},
        )
        self.assertEqual(hyb["predicted_domain"], "scientific_paper")
        self.assertEqual(hyb["model_type"], "hybrid_nb_tfidf_ensemble")

    def test_clustering_and_anomaly_detection(self):
        docs = [
            {"doc_id": 1, "file_name": "inv1.txt", "domain": "invoice_financial", "fidelity_score": 0.92, "shannon_entropy_bits": 4.2, "text": "Invoice subtotal tax VAT payment remittance total amount due USD"},
            {"doc_id": 2, "file_name": "inv2.txt", "domain": "invoice_financial", "fidelity_score": 0.90, "shannon_entropy_bits": 4.1, "text": "Billing invoice total tax discount payment due IBAN remittance"},
            {"doc_id": 3, "file_name": "sci1.pdf", "domain": "scientific_paper", "fidelity_score": 0.94, "shannon_entropy_bits": 4.5, "text": "Neural network transformer embeddings language model experiments dataset"},
            {"doc_id": 4, "file_name": "sci2.pdf", "domain": "scientific_paper", "fidelity_score": 0.93, "shannon_entropy_bits": 4.6, "text": "Deep learning transformer attention benchmark experiments dataset"},
            {"doc_id": 5, "file_name": "bad.pdf", "domain": "general_document", "fidelity_score": 0.35, "shannon_entropy_bits": 1.2, "signature_match": False, "text": "corrupted binary noise"},
        ]
        clu = cluster_documents(docs, n_clusters=2)
        self.assertEqual(clu["k"], 2)
        self.assertEqual(sum(c["size"] for c in clu["clusters"]), 5)

        anom = detect_anomalies(docs)
        self.assertGreaterEqual(anom["anomaly_count"], 1)
        self.assertEqual(anom["anomalies"][0]["file_name"], "bad.pdf")

    def test_ner_tone_modality_and_cli_train(self):
        legal = (
            "Agreement between Acme Technologies Inc. and Northwind Bank.\n"
            "Prepared by Alice Johnson in Columbus, OH 43215.\n"
            "The Borrower shall maintain valid compliance and must not breach obligations."
        )
        ner = extract_named_entities(legal)
        self.assertIn("Acme Technologies Inc", ner["organizations"])
        self.assertIn("Alice Johnson", ner["persons"])
        self.assertIn("Columbus, OH 43215", ner["locations"])

        tone = analyze_tone_and_modality(legal)
        self.assertEqual(tone["dominant_modality"], "prescriptive_legal")
        self.assertGreater(tone["deontic_obligation_density"], 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            mpath = Path(tmp) / "clf.json"
            rc = cli.main(["train", "--out", str(mpath)])
            self.assertEqual(rc, 0)
            self.assertTrue(mpath.is_file())


if __name__ == "__main__":
    unittest.main()
