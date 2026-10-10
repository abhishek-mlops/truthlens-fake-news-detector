# TruthLens

TruthLens is an evidence-aware research prototype for checking suspicious claims, forwarded messages, and news links. It combines Google Gemini with Google Search grounding and uses scikit-learn TF-IDF/cosine similarity only to rank evidence by textual relevance. A relevance score is not a truth or confidence score.

## What it does

- Accepts claim text and public HTTP(S) news URLs.
- Splits long messages into up to eight independently checkable claims.
- Grounds each claim with Gemini's Google Search tool.
- Displays only titles and URLs returned in Gemini grounding metadata; ungrounded model-generated URLs are discarded.
- Shows supporting and contradicting findings separately and preserves uncertainty as **Supported**, **Contradicted**, **Mixed Evidence**, or **Insufficient Evidence**.
- Compares the Gemini API-only verdict with an API + ML verdict. The ML step ranks grounded source text by TF-IDF cosine similarity; it does not make a truth claim by itself.
- Stores individual verification results and timestamps in a local SQLite database.
- Evaluates real API-only and API + ML predictions against a user-supplied labelled CSV. Accuracy, macro precision, macro recall, macro F1, and fixed-order four-class confusion matrices are calculated from those predictions with scikit-learn.

No verification result, research score, citation, or labelled example is prefilled. The CSV download is a header-only template, not a sample dataset.

History is stored in one SQLite database without per-user account isolation. Avoid submitting personal or sensitive content on a public deployment.

## Run on Replit

The project has a Vite frontend artifact and a Flask API worker. The shared API service forwards `/api/truthlens/*` requests to Flask; it does not implement verification logic itself.

1. Add `GEMINI_API_KEY` as a Replit Secret. The key is read by the Flask worker and is never sent to the browser.
2. Start the `artifacts/api-server: API Server` workflow. It starts the Flask worker and proxies its `/api/truthlens/*` routes.
3. Start the `artifacts/truthlens: web` workflow to use the frontend.

The Python dependencies are listed in `requirements.txt`. On a local checkout, install them with `python3 -m pip install -r requirements.txt`, then start both workflows with the commands above. The backend binds to loopback only; browser traffic goes through the API proxy.

The default SQLite database is `artifacts/truthlens/backend/data/truthlens.sqlite3`. It is ignored by Git. Set `TRUTHLENS_DB_PATH` to use another writable path.

## Labelled CSV evaluation

Upload a UTF-8 CSV with either `claim` or `text` and either `label` or `verdict` columns. Labels are case-insensitive, but must be one of the four displayed verdicts:

```csv
claim,label
```

The evaluator accepts 1–25 labelled rows and stops without saving partial metrics if a Gemini request fails. Each row makes a Google Search-grounded Gemini request, so evaluation uses the API quota associated with the configured key. The fixed confusion-matrix and macro-metric order is Supported, Contradicted, Mixed Evidence, Insufficient Evidence; absent classes contribute zero to macro precision/recall/F1.

## Development and tests

```bash
pnpm --filter @workspace/api-spec run codegen
pnpm run typecheck
PYTHONPATH=artifacts/truthlens/backend python3 -m unittest discover -s artifacts/truthlens/backend/tests
```

Relevant locations:

- `artifacts/truthlens/backend/app.py` — Flask routes
- `artifacts/truthlens/backend/truthlens/verifier.py` — Gemini grounding, decomposition, and TF-IDF ranking
- `artifacts/truthlens/backend/truthlens/fetching.py` — bounded public-page extraction and URL safety checks
- `artifacts/truthlens/backend/truthlens/evaluation.py` — CSV parsing and scikit-learn metrics
- `artifacts/truthlens/backend/truthlens/storage.py` — SQLite history and saved research evaluation
- `artifacts/truthlens/src/` — responsive frontend
