"""Run TruthLens research evaluation on a labelled CSV (requires GEMINI_API_KEY)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from truthlens.evaluation import evaluate_rows, parse_labelled_csv


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: python run_research_eval.py <csv_path> <dataset_name> [output_json]", file=sys.stderr)
        sys.exit(2)
    csv_path = Path(sys.argv[1])
    dataset_name = sys.argv[2]
    output = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    content = csv_path.read_text(encoding="utf-8")
    rows = parse_labelled_csv(content)
    result = evaluate_rows(dataset_name, rows)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
        print(f"Wrote {output}")
    else:
        print(text)


if __name__ == "__main__":
    main()
