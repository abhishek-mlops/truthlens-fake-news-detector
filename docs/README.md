# TruthLens Documentation

## What TruthLens does

TruthLens combines Google Gemini with Google Search grounding and uses scikit-learn TF-IDF/cosine similarity only to rank evidence by textual relevance. A relevance score is not a truth or confidence score.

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

## Run locally

Use Node.js 22.12+ (or 24), pnpm 10, and Python 3.11+. On Windows, use WSL 2 with Ubuntu because the API service launches Gunicorn.

1. Extract the ZIP, open a terminal at the project root (the folder containing `package.json`), and install Node dependencies:

   ```bash
   npm install --global pnpm@10
   pnpm install
   ```

2. Create a Python environment and install backend dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

3. In **Terminal 1**, still at the project root, set the Gemini key and Python executable, then start the API service:

   ```bash
   export GEMINI_API_KEY="YOUR_GEMINI_API_KEY"
   export PYTHON="$PWD/.venv/bin/python"
   export PORT=8080
   pnpm --filter @workspace/api-server run dev
   ```
   Keep this terminal open. It starts Express and the Flask/Gunicorn worker.


4. Open **Terminal 2** at the same project root and start the web app:

   ```bash
   export PORT=5173
   export BASE_PATH=/
   export API_PROXY_TARGET=http://127.0.0.1:8080
   pnpm --filter @workspace/truthlens run dev
   ```

5. Open `http://localhost:5173` in your browser.

The Replit `GEMINI_API_KEY` secret is **not** included in the ZIP. Set it in Terminal 1 locally; do not commit it or paste it into the app's source files. On macOS/Linux, the commands above use Bash. For Windows, run the same commands in an Ubuntu/WSL terminal; Windows can open the app at `http://localhost:5173`.

## Run on Replit

Add `GEMINI_API_KEY` as a Replit Secret, then start the `artifacts/api-server: API Server` and `artifacts/truthlens: web` workflows. The API service forwards `/api/truthlens/*` requests to Flask; the Vite development server also proxies `/api` to the API service for local use.

The default SQLite database is `artifacts/truthlens/backend/data/truthlens.sqlite3`. It is ignored by Git. Set `TRUTHLENS_DB_PATH` to use another writable path.

## Deploy on Render

The repository includes a Render Blueprint and Dockerfile for a single web service that builds and serves the frontend and API together.

1. Push the repository to GitHub and open the [Render Dashboard](https://dashboard.render.com/).
2. Select **New** → **Blueprint**, connect `abhishek-mlops/truthlens-fake-news-detector`, and deploy the `main` branch.
3. Enter your `GEMINI_API_KEY` when Render prompts for it. Keep the key in Render's environment settings; do not put it in the repository.
4. Once the deploy succeeds, open the service URL shown by Render. The health endpoint is `/api/truthlens/health`.

The Blueprint uses Render's free plan and stores SQLite data under `/tmp`, which is ephemeral. Verification history can be lost when the service restarts or redeploys. For persistent history, use a paid service with a persistent disk mounted at `/var/data` and set `TRUTHLENS_DB_PATH=/var/data/truthlens.sqlite3`.

The app has no user accounts or per-user history isolation. Avoid submitting personal or sensitive content to a public deployment.

## Labelled CSV evaluation

Upload a UTF-8 CSV with either `claim` or `text` and either `label` or `verdict` columns. Labels are case-insensitive, but must be one of the four displayed verdicts:

```csv
claim,label
```

The evaluator accepts 1–25 labelled rows and stops without saving partial metrics if a Gemini request fails. Each row makes a Google Search-grounded Gemini request, so evaluation uses the API quota associated with the configured key. The fixed confusion-matrix and macro-metric order is Supported, Contradicted, Mixed Evidence, Insufficient Evidence; absent classes contribute zero to macro precision/recall/F1.

## Development and tests

Run these commands from the project root:

```bash
pnpm --filter @workspace/api-spec run codegen
pnpm run typecheck
PYTHONPATH=artifacts/truthlens/backend python3 -m unittest discover -s artifacts/truthlens/backend/tests
```

## Code map

- `artifacts/truthlens/backend/app.py` — Flask routes
- `artifacts/truthlens/backend/truthlens/verifier.py` — Gemini grounding, decomposition, and TF-IDF ranking
- `artifacts/truthlens/backend/truthlens/fetching.py` — bounded public-page extraction and URL safety checks
- `artifacts/truthlens/backend/truthlens/evaluation.py` — CSV parsing and scikit-learn metrics
- `artifacts/truthlens/backend/truthlens/storage.py` — SQLite history and saved research evaluation
- `artifacts/truthlens/src/` — responsive frontend
