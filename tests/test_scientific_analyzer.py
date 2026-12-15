import unittest

from core.schema import DocumentBlock
from processing.information_extractor import InformationExtractor
from processing.scientific_analyzer import ScientificAnalyzer


class TestScientificAnalyzer(unittest.TestCase):
    SAMPLE_SCI_TEXT = (
        "Abstract. Transformer neural architectures achieve strong empirical performance on structured document "
        "layout reconstruction. Our methodology combines XY-cut geometric segmentation with weighted TextRank graphs.\n\n"
        "Methods. We evaluate the algorithm on multi-column scientific papers with DOI 10.1000/test123 and arXiv:2501.01234. "
        "Experiments demonstrate significant latency reduction and higher entity recall across heterogeneous datasets.\n\n"
        "Results. Entropy regularization stabilizes graph centrality scores during iterative convergence."
    )

    def test_lexical_metrics_and_readability(self):
        lex = ScientificAnalyzer.compute_lexical_metrics(self.SAMPLE_SCI_TEXT)
        self.assertGreater(lex["token_count"], 40)
        self.assertGreater(lex["shannon_entropy_bits"], 4.0)
        self.assertGreater(lex["guiraud_root_ttr"], 4.0)
        self.assertGreater(lex["readability"]["flesch_kincaid_grade"], 5.0)

    def test_zero_shot_classification(self):
        entities = InformationExtractor(self.SAMPLE_SCI_TEXT).extract_all()
        clf = ScientificAnalyzer.classify_document(self.SAMPLE_SCI_TEXT, file_extension=".pdf", entities=entities)
        self.assertEqual(clf["predicted_domain"], "scientific_paper")
        self.assertGreater(clf["confidence"], 0.6)
        self.assertAlmostEqual(sum(clf["probabilities"].values()), 1.0, places=2)

    def test_textrank_and_knowledge_graph_and_rag_chunks(self):
        entities = InformationExtractor(self.SAMPLE_SCI_TEXT).extract_all()
        tr = ScientificAnalyzer.extract_keyphrases_and_summary(self.SAMPLE_SCI_TEXT, top_k_phrases=6, top_k_sentences=2)
        self.assertGreater(len(tr["keyphrases"]), 3)
        self.assertEqual(len(tr["extractive_summary"]), 2)

        blocks = [
            DocumentBlock(block_id="b1", block_type="heading", level=1, text="Abstract", reading_order=1),
            DocumentBlock(block_id="b2", block_type="paragraph", text=self.SAMPLE_SCI_TEXT, reading_order=2),
        ]
        kg = ScientificAnalyzer.build_knowledge_graph(self.SAMPLE_SCI_TEXT, entities, tr["keyphrases"], blocks=blocks)
        self.assertGreater(kg["metrics"]["node_count"], 3)
        self.assertGreater(kg["metrics"]["edge_count"], 1)

        chunks = ScientificAnalyzer.build_semantic_chunks(blocks, target_tokens=30)
        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual(chunks[0]["section_path"], ["Abstract"])

    def test_legal_and_tech_classification_and_table_chunking(self):
        legal_txt = (
            "Notwithstanding any other provision of this Article, the Borrower covenants pursuant to "
            "Section 5.12 that all representations and warranties remain effective upon Closing."
        )
        legal_clf = ScientificAnalyzer.classify_document(legal_txt, file_extension=".txt")
        self.assertEqual(legal_clf["predicted_domain"], "legal_contract")

        tech_txt = (
            "Introduction. Python Coding Style Guide and PEP conventions for indentation, whitespace, "
            "docstrings, function annotations, and JSON HTTP API client usage."
        )
        tech_clf = ScientificAnalyzer.classify_document(tech_txt, file_extension=".html")
        self.assertEqual(tech_clf["predicted_domain"], "technical_specification")

        rows = "\n".join(f"| Row{i} | {i * 10} | Category{i % 3} |" for i in range(40))
        md_table = "| Name | Score | Group |\n| --- | --- | --- |\n" + rows
        tbl_block = DocumentBlock(block_id="t1", block_type="table", text=md_table, reading_order=1)
        chunks = ScientificAnalyzer.build_semantic_chunks([tbl_block], target_tokens=45)
        self.assertGreater(len(chunks), 2)
        for chk in chunks:
            self.assertEqual(chk["chunk_type"], "table")
            self.assertTrue(chk["text"].startswith("| Name | Score | Group |"))


if __name__ == "__main__":
    unittest.main()
