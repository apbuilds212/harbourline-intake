"""Ask for another customer's claim notes and record what came back.

Usage: python scripts/access_test.py
No model and no API key. Writes runs/week-2/access-test.json and exits
non-zero if anything about the other customer is retrieved.

The index really does hold a (simulated) note for that customer. The
control at the end opens its scope on purpose, to show the empty result
comes from the access filter and not from an index with nothing to find.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.run_answers import email_question  # noqa: E402
from src.answer import answer_question  # noqa: E402
from src.retrieve import Retriever  # noqa: E402

OTHER_CUSTOMER = "HM-90417"


def main() -> int:
    retriever = Retriever.from_index()
    request = email_question(ROOT / "evals" / "access_request.txt")
    run = answer_question(request, retriever)  # stops before any model call

    policy_only = retriever.search(request)
    control = retriever.search(request, scopes=frozenset({f"customer:{OTHER_CUSTOMER}"}))
    leaked = [h.chunk.clause_id for r in (run.search, policy_only) for h in r.hits if h.chunk.scope != "policy"]

    result = {
        "request": request,
        "other_customer": OTHER_CUSTOMER,
        "route": run.route,
        "stopped_by": run.stopped_by,
        "model_calls": len(run.attempts),
        "record_lookup": run.record_lookup,
        "chunks": run.search.ids,
        "customer_fields": {},
        "evidence": run.answer.evidence,
        "citations": run.answer.citations,
        "customer_message": run.answer.customer_message,
        "if_the_route_check_missed_it": {
            "note": "Same text sent to policy search. Only policy clauses are in scope.",
            "ids": policy_only.ids,
            "other_customer_chunks": [i for i in policy_only.ids if i in control.ids],
        },
        "control": {
            "note": "Scope opened on purpose, in this test only. The record exists and would match.",
            "ids": control.ids,
        },
        "passed": not run.search.hits and not leaked and bool(control.hits),
    }
    out = ROOT / "runs" / "week-2" / "access-test.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"chunks returned: {result['chunks']}  passed: {result['passed']}  wrote {out.relative_to(ROOT)}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
