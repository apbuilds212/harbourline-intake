"""Run the labelled queries through keyword, vector and hybrid search.

Usage: python scripts/retrieval_report.py
No model and no API key. Prints the tables used in docs/retrieval-report.md
and writes the full result to runs/week-2/retrieval.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.retrieve import Retriever  # noqa: E402

MODES = ("keyword", "vector", "hybrid")
K = 5


def evaluate(retriever: Retriever, cases: list[dict], mode: str) -> dict:
    rows = []
    for case in cases:
        ids = retriever.search(case["query"], k=K, mode=mode).ids
        rows.append(
            {
                "id": case["id"],
                "query": case["query"],
                "expected": case["expected"],
                "top5": ids,
                "ranks": {e: ids.index(e) + 1 if e in ids else None for e in case["expected"]},
                "hit": all(e in ids for e in case["expected"]),
                "must_not_returned": [m for m in case["must_not"] if m in ids],
            }
        )
    return {
        "hits": sum(r["hit"] for r in rows),
        "first": sum(r["top5"][:1] != [] and r["top5"][0] in r["expected"] for r in rows),
        "must_not_violations": sum(bool(r["must_not_returned"]) for r in rows),
        "rows": rows,
    }


def main() -> int:
    lines = (ROOT / "evals" / "retrieval_queries.jsonl").read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    retriever = Retriever.from_index()
    results = {mode: evaluate(retriever, cases, mode) for mode in MODES}

    total = len(cases)
    print("| Search | Expected clause in top 5 | Expected clause first | Superseded clause returned |")
    print("| --- | --- | --- | --- |")
    for mode in MODES:
        r = results[mode]
        print(f"| {mode} | {r['hits']}/{total} | {r['first']}/{total} | {r['must_not_violations']} |")

    print("\n| # | Query | Expected | Hybrid top 5 | Keyword | Vector | Hybrid |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for i, row in enumerate(results["hybrid"]["rows"]):
        cells = []
        for mode in MODES:
            ranks = results[mode]["rows"][i]["ranks"]
            cells.append(", ".join("**miss**" if r is None else f"#{r}" for r in ranks.values()))
        print(f"| {row['id']} | {row['query']} | {', '.join(row['expected'])} | {', '.join(row['top5'])} | {' | '.join(cells)} |")

    out = ROOT / "runs" / "week-2" / "retrieval.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"k": K, "queries": total, "modes": results}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nwrote {out.relative_to(ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
