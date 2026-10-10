from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "truthlens.sqlite3"


def database_path() -> Path:
    return Path(os.environ.get("TRUTHLENS_DB_PATH", str(DEFAULT_DB_PATH)))


def connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database() -> None:
    with connect() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS verifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submitted_input TEXT NOT NULL,
                input_type TEXT NOT NULL,
                mode TEXT NOT NULL,
                verdict TEXT NOT NULL,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS research_evaluations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_name TEXT NOT NULL,
                row_count INTEGER NOT NULL,
                evaluated_at TEXT NOT NULL,
                result_json TEXT NOT NULL
            );
            """
        )


def save_verification(result: dict[str, Any]) -> int:
    with connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO verifications
                (submitted_input, input_type, mode, verdict, summary, created_at, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result["submittedInput"],
                result["inputType"],
                result["mode"],
                result["verdict"],
                result["summary"],
                result["createdAt"],
                json.dumps(result, ensure_ascii=False),
            ),
        )
        return int(cursor.lastrowid)


def list_verifications(limit: int = 25) -> list[dict[str, Any]]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT id, submitted_input, input_type, mode, verdict, summary, created_at
            FROM verifications
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "submittedInput": row["submitted_input"],
            "inputType": row["input_type"],
            "mode": row["mode"],
            "verdict": row["verdict"],
            "summary": row["summary"],
            "createdAt": row["created_at"],
        }
        for row in rows
    ]


def get_verification(verification_id: int) -> dict[str, Any] | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT id, payload_json FROM verifications WHERE id = ?",
            (verification_id,),
        ).fetchone()
    if row is None:
        return None
    result = json.loads(row["payload_json"])
    result["id"] = row["id"]
    return result


def delete_verification(verification_id: int) -> bool:
    with connect() as connection:
        cursor = connection.execute(
            "DELETE FROM verifications WHERE id = ?",
            (verification_id,),
        )
        return cursor.rowcount > 0


def save_research_evaluation(result: dict[str, Any]) -> dict[str, Any]:
    stored = {key: value for key, value in result.items() if key != "id"}
    with connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO research_evaluations
                (dataset_name, row_count, evaluated_at, result_json)
            VALUES (?, ?, ?, ?)
            """,
            (
                result["datasetName"],
                result["rowCount"],
                result["evaluatedAt"],
                json.dumps(stored, ensure_ascii=False),
            ),
        )
        result["id"] = int(cursor.lastrowid)
        connection.execute(
            "UPDATE research_evaluations SET result_json = ? WHERE id = ?",
            (json.dumps(result, ensure_ascii=False), result["id"]),
        )
    return result


def get_research_status() -> dict[str, Any]:
    with connect() as connection:
        row = connection.execute(
            """
            SELECT id, dataset_name, row_count, result_json
            FROM research_evaluations
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()
    if row is None:
        return {
            "datasetLoaded": False,
            "datasetName": None,
            "datasetRows": 0,
            "latestEvaluation": None,
        }
    result = json.loads(row["result_json"])
    result["id"] = row["id"]
    return {
        "datasetLoaded": True,
        "datasetName": row["dataset_name"],
        "datasetRows": row["row_count"],
        "latestEvaluation": result,
    }
