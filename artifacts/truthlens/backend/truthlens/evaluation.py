from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone
from typing import Any

from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support

from .verifier import VERDICTS, analyze_claim


MAX_EVALUATION_ROWS = 25
MAX_CSV_BYTES = 2_000_000


def normalize_dataset_label(value: str) -> str:
    normalized = re.sub(r"\s+", " ", value.strip().casefold())
    for verdict in VERDICTS:
        if normalized == verdict.casefold():
            return verdict
    raise ValueError(
        "Labels must be Supported, Contradicted, Mixed Evidence, or Insufficient Evidence (case-insensitive)."
    )


def parse_labelled_csv(csv_content: str) -> list[dict[str, str]]:
    if len(csv_content.encode("utf-8")) > MAX_CSV_BYTES:
        raise ValueError("The CSV is larger than the 2 MB upload limit.")
    reader = csv.DictReader(io.StringIO(csv_content.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError("The CSV needs a header row with claim and label columns.")
    columns = {name.strip().casefold(): name for name in reader.fieldnames if name}
    claim_column = columns.get("claim") or columns.get("text")
    label_column = columns.get("label") or columns.get("verdict")
    if not claim_column or not label_column:
        raise ValueError("Use a claim (or text) column and a label (or verdict) column.")

    rows: list[dict[str, str]] = []
    for line_number, row in enumerate(reader, start=2):
        claim = (row.get(claim_column) or "").strip()
        raw_label = (row.get(label_column) or "").strip()
        if not claim and not raw_label:
            continue
        if not claim:
            raise ValueError(f"Row {line_number} has a label but no claim text.")
        try:
            label = normalize_dataset_label(raw_label)
        except ValueError as exc:
            raise ValueError(f"Row {line_number}: {exc}") from exc
        rows.append({"claim": claim[:5000], "label": label})
        if len(rows) > MAX_EVALUATION_ROWS:
            raise ValueError(
                f"Limit each evaluation to {MAX_EVALUATION_ROWS} labelled claims to control Gemini API usage."
            )
    if not rows:
        raise ValueError("The CSV contains no labelled claim rows.")
    return rows


def calculate_metrics(
    actual: list[str],
    predicted: list[str],
) -> tuple[dict[str, float], list[list[int]]]:
    precision, recall, macro_f1, _ = precision_recall_fscore_support(
        actual,
        predicted,
        labels=list(VERDICTS),
        average="macro",
        zero_division=0,
    )
    metrics = {
        "accuracy": round(float(accuracy_score(actual, predicted)), 4),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "macroF1": round(float(macro_f1), 4),
    }
    matrix = confusion_matrix(actual, predicted, labels=list(VERDICTS)).tolist()
    return metrics, [[int(value) for value in row] for row in matrix]


def evaluate_rows(dataset_name: str, rows: list[dict[str, str]]) -> dict[str, Any]:
    actual = [row["label"] for row in rows]
    result_rows: list[dict[str, str]] = []
    for row in rows:
        analysis = analyze_claim(row["claim"])
        result_rows.append(
            {
                "claim": row["claim"],
                "actualLabel": row["label"],
                "apiPrediction": analysis["apiVerdict"],
                "hybridPrediction": analysis["hybridVerdict"],
            }
        )

    api_metrics, api_matrix = calculate_metrics(
        actual,
        [row["apiPrediction"] for row in result_rows],
    )
    hybrid_metrics, hybrid_matrix = calculate_metrics(
        actual,
        [row["hybridPrediction"] for row in result_rows],
    )
    return {
        "id": 0,
        "datasetName": dataset_name.strip()[:160],
        "evaluatedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "rowCount": len(result_rows),
        "labels": list(VERDICTS),
        "apiOnly": api_metrics,
        "apiPlusMl": hybrid_metrics,
        "confusionMatrixApiOnly": api_matrix,
        "confusionMatrixApiPlusMl": hybrid_matrix,
        "rows": result_rows,
    }
