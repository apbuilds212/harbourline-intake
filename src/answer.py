"""Week 2: answer a coverage question from retrieved clauses, or decline.

Retrieval runs first, in code. The model sees only what came back. Code
then checks the draft: a citation the search did not return is an error,
and so is any use of a superseded clause.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import anthropic
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.config import Config, load_answer_config
from src.customer_records import is_record_request, lookup, search_records
from src.intake import Attempt
from src.retrieve import TOKEN, Retriever, SearchResult

TOOL_NAME = "submit_answer"
NO_EVIDENCE = (
    "I could not find a clause in the handbook that covers this. "
    "A colleague will check and come back to you."
)
NO_RECORDS = (
    "I can only discuss a policy or claim with the person it belongs to, once we have confirmed who they are. "
    "I have not looked up or shared any records."
)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence: Literal["enough", "missing", "conflicting", "stale"]
    citations: list[str]
    customer_message: str = Field(min_length=1)


@dataclass
class AnswerRun:
    question: str
    route: str  # "policy" or "customer_record"
    search: SearchResult
    answer: Answer | None = None
    stopped_by: str = "max_model_calls"  # or "valid", "no_evidence", "access_boundary"
    record_lookup: dict | None = None
    attempts: list[Attempt] = field(default_factory=list)


def check(answer: Answer, search: SearchResult, all_chunks, missing_fields=()) -> str | None:
    """Return the first rule the draft breaks, or None."""
    current = {h.chunk.clause_id for h in search.hits if not h.chunk.superseded_by}
    cited = answer.citations
    if len(set(cited)) != len(cited):
        return "citations repeats an id"
    if unknown := [c for c in cited if c not in current]:
        return f"citations {unknown} are not current passages that search returned; allowed: {sorted(current)}"
    minimum = {"enough": 1, "stale": 1, "conflicting": 2, "missing": 0}[answer.evidence]
    if len(cited) < minimum:
        return f"evidence '{answer.evidence}' needs at least {minimum} citation(s)"
    if answer.evidence == "missing" and cited:
        return "evidence 'missing' must have an empty citations list"

    known = {c.clause_id for c in all_chunks if c.scope == "policy"}
    mentioned = set(TOKEN.findall(answer.customer_message.lower())) & known
    if mentioned != set(cited):
        return f"customer_message names clauses {sorted(mentioned)} but citations is {sorted(cited)}; they must match"

    message = " ".join(answer.customer_message.lower().split())
    for chunk in all_chunks:
        if chunk.superseded_by:
            for sentence in re.split(r"(?<=[.!?])\s+", chunk.text.lower()):
                if sentence.rstrip(".!?") in message:
                    return f"customer_message repeats the superseded wording of clause {chunk.clause_id}"
    if missing_fields and "?" not in answer.customer_message:
        return f"customer_message must ask for the missing identifiers: {list(missing_fields)}"
    return None


def _passages(search: SearchResult) -> str:
    parts = []
    for hit in search.hits:
        c = hit.chunk
        if c.superseded_by:
            parts.append(f'<passage id="{c.clause_id}" status="SUPERSEDED by {c.superseded_by}">Text withheld.</passage>')
        else:
            parts.append(
                f'<passage id="{c.clause_id}" effective="{c.effective_date}" title="{c.title}">{c.text}</passage>'
            )
    return "\n".join(parts)


def _tool() -> dict:
    return {
        "name": TOOL_NAME,
        "description": "Submit the answer. The application checks it and returns 'valid' or the rule it breaks.",
        "input_schema": Answer.model_json_schema(),
    }


def answer_question(
    question: str,
    retriever: Retriever,
    client: anthropic.Anthropic | None = None,
    config: Config | None = None,
    missing_fields: tuple[str, ...] = (),
) -> AnswerRun:
    if is_record_request(question):
        run = AnswerRun(question, "customer_record", search_records(retriever, question))
        run.record_lookup = lookup(None)
        run.answer = Answer(evidence="missing", citations=[], customer_message=NO_RECORDS)
        run.stopped_by = "access_boundary"
        return run

    run = AnswerRun(question, "policy", retriever.search(question))
    if not run.search.hits:
        run.answer = Answer(evidence="missing", citations=[], customer_message=NO_EVIDENCE)
        run.stopped_by = "no_evidence"
        return run

    config = config or load_answer_config()
    client = client or anthropic.Anthropic()
    content = f"<question>\n{question.strip()}\n</question>\n\n<passages>\n{_passages(run.search)}\n</passages>"
    if missing_fields:
        content += f"\n\nIdentifiers missing from the email: {', '.join(missing_fields)}"
    messages: list[dict[str, Any]] = [{"role": "user", "content": content}]

    for call in range(1, config.max_model_calls + 1):
        started = time.perf_counter()
        response = client.messages.create(
            model=config.model,
            max_tokens=config.max_tokens,
            system=config.prompt_path.read_text(encoding="utf-8"),
            tools=[_tool()],
            tool_choice={"type": "auto"},
            output_config={"effort": config.effort},
            messages=messages,
        )
        attempt = Attempt(
            call=call,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            latency_ms=round((time.perf_counter() - started) * 1000),
            stop_reason=response.stop_reason,
        )
        run.attempts.append(attempt)
        messages.append({"role": "assistant", "content": response.content})

        tool_use = next((b for b in response.content if b.type == "tool_use" and b.name == TOOL_NAME), None)
        if tool_use is None:
            attempt.error = f"no {TOOL_NAME} call (stop_reason={response.stop_reason})"
            attempt.raw_response = response.model_dump(mode="json")
            messages.append({"role": "user", "content": f"Submit the answer by calling {TOOL_NAME}."})
            continue

        attempt.proposed = tool_use.input
        try:
            proposed = Answer.model_validate(tool_use.input)
            attempt.error = check(proposed, run.search, retriever.chunks, missing_fields)
        except ValidationError as exc:
            attempt.error = str(exc)
        if attempt.error is None:
            run.answer, run.stopped_by = proposed, "valid"
            return run

        attempt.raw_response = response.model_dump(mode="json")
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_use.id,
                        "is_error": True,
                        "content": f"Rejected. Fix the answer and call {TOOL_NAME} again.\n{attempt.error}",
                    }
                ],
            }
        )
    return run
