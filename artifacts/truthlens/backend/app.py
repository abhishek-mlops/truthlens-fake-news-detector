from __future__ import annotations

import logging
import os

from flask import Flask, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from truthlens.evaluation import evaluate_rows, parse_labelled_csv
from truthlens.fetching import UnsafeUrlError
from truthlens.storage import (
    delete_verification,
    get_research_status,
    get_verification,
    initialize_database,
    list_verifications,
    save_research_evaluation,
    save_verification,
)
from truthlens.verifier import GeminiUnavailable, VerificationError, verify_submission


logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("truthlens")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2_200_000
initialize_database()


@app.get("/api/truthlens/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/api/truthlens/verify")
def verify():
    body = request.get_json(silent=True) or {}
    submitted = body.get("input")
    mode = body.get("mode")
    if not isinstance(submitted, str) or not 8 <= len(submitted.strip()) <= 12000:
        return jsonify({"error": "Enter a claim or public news URL between 8 and 12,000 characters."}), 400
    if mode not in {"api_only", "hybrid"}:
        return jsonify({"error": "Choose API-only or API + ML mode."}), 400
    try:
        result = verify_submission(submitted.strip(), mode)
        result["id"] = save_verification(result)
        return jsonify(result)
    except UnsafeUrlError as exc:
        return jsonify({"error": str(exc)}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except GeminiUnavailable as exc:
        logger.info("Gemini verification unavailable: %s", exc)
        return jsonify({"error": str(exc)}), 503
    except VerificationError as exc:
        return jsonify({"error": str(exc)}), 422
    except Exception:
        logger.exception("Unexpected verification failure")
        return jsonify({"error": "Verification failed unexpectedly. Try again later."}), 500


@app.get("/api/truthlens/history")
def history():
    try:
        limit = min(100, max(1, int(request.args.get("limit", "25"))))
    except ValueError:
        return jsonify({"error": "The history limit must be a number."}), 400
    return jsonify(list_verifications(limit))


@app.get("/api/truthlens/history/<int:verification_id>")
def history_item(verification_id: int):
    result = get_verification(verification_id)
    if result is None:
        return jsonify({"error": "Verification not found."}), 404
    return jsonify(result)


@app.delete("/api/truthlens/history/<int:verification_id>")
def remove_history_item(verification_id: int):
    return jsonify({"deleted": delete_verification(verification_id)})


@app.get("/api/truthlens/research")
def research_status():
    return jsonify(get_research_status())


@app.post("/api/truthlens/research/evaluate")
def research_evaluate():
    body = request.get_json(silent=True) or {}
    dataset_name = body.get("datasetName")
    csv_content = body.get("csvContent")
    if not isinstance(dataset_name, str) or not dataset_name.strip():
        return jsonify({"error": "Add a name for this labelled dataset."}), 400
    if not isinstance(csv_content, str):
        return jsonify({"error": "Choose a labelled CSV file to evaluate."}), 400
    try:
        rows = parse_labelled_csv(csv_content)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        result = evaluate_rows(dataset_name, rows)
        return jsonify(save_research_evaluation(result))
    except GeminiUnavailable as exc:
        logger.info("Research evaluation stopped: %s", exc)
        return jsonify({"error": str(exc)}), 503
    except Exception:
        logger.exception("Research evaluation failed")
        return jsonify(
            {
                "error": "Evaluation stopped before completion. No partial metrics were saved; check Gemini availability and try again."
            }
        ), 500


@app.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return jsonify({"error": "The request is too large. Keep CSV files under 2 MB."}), 413


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("TRUTHLENS_PORT", "5187")),
        debug=False,
        threaded=True,
    )
