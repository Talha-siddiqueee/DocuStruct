import unittest

from processing.visualizations import (
    box_whisker_svg,
    chunk_histogram_svg,
    cluster_bubble_svg,
    corpus_scatter_svg,
    donut_chart_svg,
    grouped_bar_chart_svg,
    heatmap_matrix_svg,
    horizontal_bar_chart_svg,
    line_area_chart_svg,
    lollipop_chart_svg,
    numeric_scatter_svg,
    polarity_gauge_svg,
    radar_chart_svg,
    reading_order_strip_svg,
    stacked_strip_svg,
)


class TestVisualizations(unittest.TestCase):
    def test_svg_charts_render_cleanly_and_escape_html(self):
        donut = donut_chart_svg({"invoice_financial": 3, "<script>": 1}, center_label="DOCS")
        self.assertIn("<svg", donut)
        self.assertNotIn("<script>", donut)
        self.assertIn("&lt;script&gt;", donut)

        bars = horizontal_bar_chart_svg([("Emails", 4, "4"), ("URLs", 2, "2")])
        self.assertIn("<svg", bars)
        self.assertIn("Emails", bars)

        radar = radar_chart_svg([("Text", 0.95), ("OCR", 0.88), ("Structure", 0.72), ("Density", 0.65)])
        self.assertIn("<polygon", radar)

        strip = stacked_strip_svg([("Alpha", 0.7, "#16140F"), ("Digits", 0.3, "#E8472B")])
        self.assertIn("<svg", strip)
        self.assertIn("70.0%", strip)

        gauge = polarity_gauge_svg(-0.45, 0.62)
        self.assertIn("NEGATIVE", gauge)
        self.assertIn("0.62", gauge)

        box = box_whisker_svg("Salary", {"min": 40, "q25": 55, "median": 70, "q75": 85, "max": 100, "mean": 71, "std": 15})
        self.assertIn("Salary", box)
        self.assertIn("40.00", box)

        hist = chunk_histogram_svg(
            [{"chunk_id": "chk-001", "chunk_type": "prose", "estimated_tokens": 180}, {"chunk_id": "chk-002", "chunk_type": "table", "estimated_tokens": 210}],
            target_tokens=220,
        )
        self.assertIn("target 220 tok", hist)

        scatter = corpus_scatter_svg([{"file_name": "a.pdf", "fidelity_score": 0.94, "fidelity_grade": "A", "processing_time_ms": 42.0}])
        self.assertIn("<circle", scatter)

        bubbles = cluster_bubble_svg(
            {
                "k": 1,
                "clusters": [
                    {"cluster_id": 0, "label": "invoice, tax", "size": 2, "documents": [{"file_name": "inv.pdf", "centroid_similarity": 0.91}]}
                ],
            }
        )
        self.assertIn("C0 (2)", bubbles)

    def test_empty_inputs_return_graceful_cards(self):
        self.assertIn("No categorical", donut_chart_svg({}))
        self.assertIn("No metric", horizontal_bar_chart_svg([]))
        self.assertIn("No semantic chunks", chunk_histogram_svg([]))
        self.assertIn("No corpus filings", corpus_scatter_svg([]))
        self.assertIn("No topic clusters", cluster_bubble_svg({}))
        self.assertIn("No sequential", line_area_chart_svg([]))
        self.assertIn("No multi-series", grouped_bar_chart_svg([], []))
        self.assertIn("Need at least", heatmap_matrix_svg([], []))
        self.assertIn("No ranked", lollipop_chart_svg([]))
        self.assertIn("No semantic blocks", reading_order_strip_svg([]))
        self.assertIn("Need at least", numeric_scatter_svg([1.0], [2.0], x_label="x", y_label="y"))

    def test_studio_charts_render_svg_elements(self):
        line_area = line_area_chart_svg([("doc1", 0.85), ("doc2", 0.94)], y_label="Fidelity")
        self.assertIn("<path", line_area)
        self.assertIn("Fidelity", line_area)

        grouped = grouped_bar_chart_svg(
            ["a.pdf", "b.csv"],
            [("Entities", [4, 0], "#E8472B"), ("Tables", [1, 2], "#2F6B4F")],
        )
        self.assertIn("<rect", grouped)
        self.assertIn("Entities", grouped)

        heatmap = heatmap_matrix_svg(["a.pdf", "b.pdf"], [[1.0, 0.42], [0.42, 1.0]])
        self.assertIn("0.42", heatmap)

        lolli = lollipop_chart_svg([("word vectors", 0.085, "0.0850"), ("transformer", 0.062, "0.0620")])
        self.assertIn("<circle", lolli)
        self.assertIn("word vectors", lolli)

        ribbon = reading_order_strip_svg([
            {"reading_order": 1, "block_type": "title", "text": "Paper Title"},
            {"reading_order": 2, "block_type": "paragraph", "text": "Body text content here."},
        ])
        self.assertIn("Reading order block ribbon", ribbon)

        num_scat = numeric_scatter_svg([1.0, 2.0, 3.0], [10.0, 20.0, 30.0], x_label="Age", y_label="Salary")
        self.assertIn("Age", num_scat)
        self.assertIn("Salary", num_scat)


if __name__ == "__main__":
    unittest.main()
