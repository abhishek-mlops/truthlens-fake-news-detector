from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from truthlens.evaluation import calculate_metrics, parse_labelled_csv
from truthlens.fetching import UnsafeUrlError, validate_public_url
from truthlens.storage import (
    delete_verification,
    get_research_status,
    get_verification,
    initialize_database,
    list_verifications,
    save_verification,
)
from truthlens.verifier import _hybrid_verdict, analyze_claim


class CsvParsingTests(unittest.TestCase):
    def test_parses_allowed_labels_case_insensitively(self) -> None:
        rows = parse_labelled_csv(
            "claim,label\nA documented claim,Supported\nAnother claim,mixed evidence\n"
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["label"], "Supported")
        self.assertEqual(rows[1]["label"], "Mixed Evidence")

    def test_rejects_unknown_dataset_labels(self) -> None:
        with self.assertRaisesRegex(ValueError, "four verdicts|Supported"):
            parse_labelled_csv("claim,label\nA claim,true\n")

    def test_accepts_text_and_verdict_headers(self) -> None:
        rows = parse_labelled_csv("text,verdict\nA claim,Contradicted\n")
        self.assertEqual(rows[0]["claim"], "A claim")


class ResearchMetricTests(unittest.TestCase):
    def test_metrics_and_confusion_matrix_use_all_four_labels(self) -> None:
        actual = [
            "Supported",
            "Contradicted",
            "Mixed Evidence",
            "Insufficient Evidence",
        ]
        predicted = [
            "Supported",
            "Supported",
            "Mixed Evidence",
            "Insufficient Evidence",
        ]
        metrics, matrix = calculate_metrics(actual, predicted)
        self.assertEqual(metrics["accuracy"], 0.75)
        self.assertAlmostEqual(metrics["precision"], 0.625)
        self.assertAlmostEqual(metrics["recall"], 0.75)
        self.assertAlmostEqual(metrics["macroF1"], 2 / 3, places=4)
        self.assertEqual(
            matrix,
            [
                [1, 0, 0, 0],
                [1, 0, 0, 0],
                [0, 0, 1, 0],
                [0, 0, 0, 1],
            ],
        )

    def test_hybrid_downgrades_when_no_source_is_relevant(self) -> None:
        verdict = _hybrid_verdict(
            "Supported",
            [
                {"mlSimilarityScore": 0.0, "stance": "supports"},
                {"mlSimilarityScore": 0.01, "stance": "supports"},
            ],
        )
        self.assertEqual(verdict, "Insufficient Evidence")

    def test_hybrid_weights_relevant_conflicting_sources_as_mixed(self) -> None:
        verdict = _hybrid_verdict(
            "Supported",
            [
                {"mlSimilarityScore": 0.25, "stance": "supports"},
                {"mlSimilarityScore": 0.2, "stance": "contradicts"},
            ],
        )
        self.assertEqual(verdict, "Mixed Evidence")

    def test_source_stance_matches_the_grounding_redirect_destination(self) -> None:
        redirect_url = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/test"
        source_url = "https://example.org/report"
        analysis = {
            "verdict": "Supported",
            "rationale": "The source confirms the date.",
            "supporting_findings": ["The source confirms the date."],
            "contradicting_findings": [],
            "evidence_assessments": [
                {
                    "source_url": source_url,
                    "stance": "supports",
                    "summary": "The report supports the claim.",
                }
            ],
        }
        ranked_source = {
            "title": "A real report",
            "url": redirect_url,
            "_resolved_url": source_url,
            "mlSimilarityScore": 0.4,
            "stance": "neutral",
            "stanceSummary": "",
            "snippet": "A factual sentence from the report.",
        }
        with (
            patch("truthlens.verifier.create_client"),
            patch("truthlens.verifier._grounded_analysis", return_value=(analysis, [{"title": "A real report", "url": redirect_url}])),
            patch("truthlens.verifier._rank_sources", return_value=[ranked_source]),
        ):
            result = analyze_claim("A factual claim about the report")
        self.assertEqual(result["evidence"][0]["url"], redirect_url)
        self.assertEqual(result["evidence"][0]["stance"], "supports")
        self.assertNotIn("_resolved_url", result["evidence"][0])

    def test_ungrounded_model_source_url_is_not_attached(self) -> None:
        redirect_url = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/test"
        analysis = {
            "verdict": "Supported",
            "rationale": "A test result.",
            "supporting_findings": [],
            "contradicting_findings": [],
            "evidence_assessments": [
                {
                    "source_url": "https://invented.example/fake",
                    "stance": "supports",
                    "summary": "This URL was not grounded.",
                }
            ],
        }
        ranked_source = {
            "title": "A grounded title",
            "url": redirect_url,
            "_resolved_url": "",
            "mlSimilarityScore": 0.4,
            "stance": "neutral",
            "stanceSummary": "",
            "snippet": "",
        }
        with (
            patch("truthlens.verifier.create_client"),
            patch("truthlens.verifier._grounded_analysis", return_value=(analysis, [{"title": "A grounded title", "url": redirect_url}])),
            patch("truthlens.verifier._rank_sources", return_value=[ranked_source]),
        ):
            result = analyze_claim("A factual claim")
        self.assertEqual(result["evidence"][0]["stance"], "neutral")
        self.assertEqual(result["evidence"][0]["stanceSummary"], "")


class UrlSafetyTests(unittest.TestCase):
    def test_rejects_localhost_and_private_ip_addresses(self) -> None:
        for url in ("http://localhost/news", "http://127.0.0.1/admin"):
            with self.subTest(url=url):
                with self.assertRaises(UnsafeUrlError):
                    validate_public_url(url)

    def test_rejects_non_http_protocols(self) -> None:
        with self.assertRaises(UnsafeUrlError):
            validate_public_url("file:///etc/passwd")


class SqliteHistoryTests(unittest.TestCase):
    def test_history_persists_and_can_be_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            database = Path(temporary_directory) / "truthlens.sqlite3"
            with patch.dict(os.environ, {"TRUTHLENS_DB_PATH": str(database)}):
                initialize_database()
                result = {
                    "id": 0,
                    "submittedInput": "A long enough claim for a storage test",
                    "inputType": "text",
                    "mode": "hybrid",
                    "verdict": "Insufficient Evidence",
                    "summary": "No network request was made in this test.",
                    "createdAt": "2026-10-10T00:00:00Z",
                }
                identifier = save_verification(result)
                self.assertEqual(get_verification(identifier)["id"], identifier)
                self.assertEqual(list_verifications(5)[0]["id"], identifier)
                self.assertEqual(get_research_status()["datasetLoaded"], False)
                self.assertTrue(delete_verification(identifier))
                self.assertIsNone(get_verification(identifier))


if __name__ == "__main__":
    unittest.main()
