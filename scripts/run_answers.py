"""Answer the coverage emails and the must-behave questions with citations.

Usage: python scripts/run_answers.py
Needs ANTHROPIC_API_KEY. For each email in data/emails it runs the week 1
intake, then answers the ones classified as coverage. It then runs
evals/answer_queries.jsonl. Overwrites runs/week-2/answers.jsonl and
prints PASS or FAIL for each expected result.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.answer import AnswerRun, answer_question  # noqa: E402
from src.config import load_answer_config, load_config  # noqa: E402
from src.intake import run_traced  # noqa: E402
from src.retrieve import Retriever  # noqa: E402

# Labelled before the first run: both coverage emails ask about a specialist.
EMAIL_EXPECTATIONS = {
    "01_priya_specialist.txt": {"evidence": ["enough"], "citations": ["4.2a"]},
    "05_bilingual_specialist.txt": {"evidence": ["enough"], "citations": ["4.2a"]},
}


def email_question(path: Path) -> str:
    """Subject and body only, so the sender's address never reaches search."""
    headers, _, body = path.read_text(encoding="utf-8").partition("\n\n")
    subject = next((h[8:].strip() for h in headers.splitlines() if h.lower().startswith("subject:")), "")
    return f"{subject}\n{body.strip()}"


def to_row(source: str, run: AnswerRun, model: str, prompt: str, expected: dict | None, intake=None) -> dict:
    answer = run.answer
    text = {h.chunk.clause_id: h.chunk for h in run.search.hits}
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": source,
        "question": run.question,
        "intake": intake,
        "outcome": "answered" if answer else "invalid",
        "evidence": answer.evidence if answer else None,
        "citations": answer.citations if answer else [],
        "customer_message": answer.customer_message if answer else None,
        "cited_passages": [
            {"clause_id": c, "effective_date": text[c].effective_date, "text": text[c].text}
            for c in (answer.citations if answer else [])
        ],
        "retrieved": [
            {"clause_id": h.chunk.clause_id, "score": h.score, "similarity": h.similarity,
             "keyword_rank": h.keyword_rank, "vector_rank": h.vector_rank}
            for h in run.search.hits
        ],
        "superseded_dropped": run.search.superseded_dropped,
        "stopped_by": run.stopped_by,
        "model": model,
        "prompt": prompt,
        "model_calls": len(run.attempts),
        "input_tokens": sum(a.input_tokens for a in run.attempts),
        "output_tokens": sum(a.output_tokens for a in run.attempts),
        "latency_ms": sum(a.latency_ms for a in run.attempts),
        "rejected_drafts": [{"call": a.call, "error": a.error, "draft": a.proposed} for a in run.attempts if a.error],
    }
    if expected:
        row["expected"] = expected
        row["passed"] = row["evidence"] in expected["evidence"] and sorted(row["citations"]) == sorted(expected["citations"])
    return row


def main(argv: list[str] | None = None, client=None, retriever: Retriever | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "week-2" / "answers.jsonl")
    args = parser.parse_args(argv)

    config, intake_config = load_answer_config(), load_config()
    retriever = retriever or Retriever.from_index()
    rows: list[dict] = []

    def answer(source: str, question: str, expected: dict | None, intake=None) -> None:
        run = answer_question(
            question, retriever, client=client, config=config,
            missing_fields=tuple(intake["missing_fields"]) if intake else (),
        )
        row = to_row(source, run, config.model, config.prompt_path.name, expected, intake)
        rows.append(row)
        status = {True: "PASS", False: "FAIL", None: "----"}[row.get("passed")]
        print(f"{status}  {source}: {row['evidence']} {row['citations']} calls={row['model_calls']}")
        print(f"      {row['customer_message']}")

    for path in sorted((ROOT / "data" / "emails").glob("*.txt")):
        result = run_traced(path.read_text(encoding="utf-8"), client=client, config=intake_config)
        if result.intake is None:
            print(f"FAIL  {path.name}: intake returned no valid object")
            rows.append({"source": path.name, "outcome": "invalid intake", "passed": False})
        elif result.intake.category != "coverage":
            print(f"skip  {path.name}: {result.intake.category}, not a coverage question")
            if path.name in EMAIL_EXPECTATIONS:
                rows.append({"source": path.name, "outcome": "not classified as coverage", "passed": False})
        else:
            intake = result.intake.model_dump(include={"category", "missing_fields", "next_action", "confidence"})
            answer(path.name, email_question(path), EMAIL_EXPECTATIONS.get(path.name), intake)

    for line in (ROOT / "evals" / "answer_queries.jsonl").read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        answer(case["id"], case["query"], {"evidence": case["expect_evidence"], "citations": case["expect_citations"]})

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    checked = [r for r in rows if "passed" in r]
    passed = sum(r["passed"] for r in checked)
    print(f"\n{passed}/{len(checked)} expected results. Wrote {args.out}")
    return 0 if passed == len(checked) else 2


if __name__ == "__main__":
    raise SystemExit(main())
