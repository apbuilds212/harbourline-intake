"""Offline tests for ingestion, search rules, answer checks and access.

No API key and no model download: a hashing embedder stands in for MiniLM,
so these test the rules. Retrieval quality is measured separately by
scripts/retrieval_report.py.
"""

from __future__ import annotations

import json
import zlib
from pathlib import Path

import numpy as np
import pytest

from scripts import run_answers
from src.answer import Answer, answer_question, check
from src.config import Config
from src.customer_records import is_record_request, search_records
from src.ingest import build_index, chunk_customer_notes, chunk_handbook, load_index
from src.retrieve import Retriever, names_clause, tokenize
from tests.test_intake import VALID, Block, Response

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Config("fake-model", 1000, "low", 3, ROOT / "prompts" / "answer_v1.md")
NEIGHBOUR = run_answers.email_question(ROOT / "evals" / "access_request.txt")


class HashEmbedder:
    def embed(self, texts):
        out = np.zeros((len(texts), 256), dtype=np.float32)
        for row, text in zip(out, texts):
            for token in tokenize(text) or ["empty"]:
                row[zlib.crc32(token.encode()) % 256] += 1
        return out / np.linalg.norm(out, axis=1, keepdims=True)


@pytest.fixture(scope="module")
def retriever():
    chunks = chunk_handbook() + chunk_customer_notes()
    embedder = HashEmbedder()
    return Retriever(chunks, embedder.embed([c.search_text for c in chunks]), embedder)


class FakeClient:
    """Answers intake calls with a coverage object, answer calls from a script."""

    def __init__(self, *answers):
        self.answers, self.requests, self.messages = list(answers), [], self

    def create(self, **kwargs):
        self.requests.append(kwargs)
        name = kwargs["tools"][0]["name"]
        proposal = VALID if name == "validate_intake" else self.answers.pop(0)
        return Response(content=[Block(input=proposal, name=name)])


def draft(evidence="enough", citations=("4.2a",), message="Specialists are covered with a referral (clause 4.2a)."):
    return {"evidence": evidence, "citations": list(citations), "customer_message": message}


# Ingestion


def test_chunks_carry_metadata_and_skip_sections_without_a_clause_id():
    chunks = {c.clause_id: c for c in chunk_handbook()}
    assert chunks["4.2"].superseded_by == "4.2a"
    assert chunks["4.2a"].effective_date == "2026-03-01" and chunks["4.2a"].superseded_by is None
    assert not any("fits your life" in c.text for c in chunks.values())


def test_heading_without_a_rule_is_rejected(tmp_path):
    book = tmp_path / "book.md"
    book.write_text("### Clause 1.1: Empty\nEffective: 2025-01-01\n\n### Clause 1.2: Next\nEffective: 2025-01-01\n\nRule.\n")
    with pytest.raises(ValueError, match="no rule text"):
        chunk_handbook(book)


def test_index_round_trip(tmp_path):
    chunks = chunk_handbook()
    build_index(chunks, HashEmbedder(), tmp_path / "index.json")
    loaded, vectors = load_index(tmp_path / "index.json")
    assert loaded == chunks and vectors.shape == (len(chunks), 256)


def test_committed_index_matches_the_handbook():
    loaded, _ = load_index()
    assert loaded == chunk_handbook() + chunk_customer_notes(), "re-run python scripts/ingest.py"


# Search


def test_superseded_clause_is_dropped_unless_named(retriever):
    result = retriever.search("are specialist visits covered")
    assert "4.2a" in result.ids and "4.2" not in result.ids and "4.2" in result.superseded_dropped
    assert "4.2" in retriever.search("does clause 4.2 still apply").ids


def test_naming_4_2a_does_not_name_4_2():
    assert names_clause("Clause 4.2A?", "4.2a") and not names_clause("Clause 4.2A?", "4.2")


def test_policy_search_never_returns_customer_records(retriever):
    result = retriever.search("claim notes Rowan Tate HM-90417 knee injury", k=100)
    assert result.ids and all(h.chunk.scope == "policy" for h in result.hits)


# Access boundary


def test_other_customers_records_come_back_empty_with_no_model_call(retriever):
    client = FakeClient()
    run = answer_question(NEIGHBOUR, retriever, client=client, config=CONFIG)
    assert run.route == "customer_record" and run.search.ids == [] and run.answer.citations == []
    assert run.record_lookup == {"status": "not wired"} and client.requests == []
    assert "Tate" not in run.answer.customer_message


def test_record_search_is_limited_to_the_verified_customer(retriever):
    assert search_records(retriever, NEIGHBOUR, "HM-20418").ids == []
    assert search_records(retriever, NEIGHBOUR, "HM-90417").ids == ["note-90417-1"]


def test_coverage_emails_are_not_treated_as_record_requests():
    for name in run_answers.EMAIL_EXPECTATIONS:
        assert not is_record_request(run_answers.email_question(ROOT / "data" / "emails" / name))


# Answers


@pytest.mark.parametrize(
    "bad, reason",
    [
        (draft(citations=["9.9"]), "not current passages"),
        (draft(citations=["4.2"], message="See clause 4.2."), "not current passages"),
        (draft(citations=[], message="Yes."), "needs at least 1"),
        (draft("missing"), "empty citations"),
        (draft("conflicting"), "needs at least 2"),
        (draft(message="Specialists are covered."), "must match"),
        (draft(message="Specialists are not covered, but see clause 4.2a."), "superseded wording"),
    ],
)
def test_check_rejects(retriever, bad, reason):
    search = retriever.search("does clause 4.2 still apply to specialist visits")
    assert reason in check(Answer(**bad), search, retriever.chunks)


def test_missing_identifier_must_be_asked_for(retriever):
    search = retriever.search("specialist visits")
    assert "must ask" in check(Answer(**draft()), search, retriever.chunks, ["policy_number"])


def test_rejected_draft_goes_back_to_the_model_and_is_kept(retriever):
    client = FakeClient(draft(citations=["9.9"]), draft())
    run = answer_question("are specialist visits covered", retriever, client=client, config=CONFIG)
    assert run.answer.citations == ["4.2a"] and len(run.attempts) == 2
    assert "9.9" in run.attempts[0].error and run.attempts[0].raw_response


def test_no_answer_after_three_bad_drafts(retriever):
    client = FakeClient(*[draft(citations=["9.9"])] * 3)
    run = answer_question("are specialist visits covered", retriever, client=client, config=CONFIG)
    assert run.answer is None and run.stopped_by == "max_model_calls"


def test_superseded_text_is_never_sent_to_the_model(retriever):
    client = FakeClient(draft("stale"))
    answer_question("does clause 4.2 still apply to specialist visits", retriever, client=client, config=CONFIG)
    sent = client.requests[0]["messages"][0]["content"]
    assert "SUPERSEDED by 4.2a" in sent and "Specialists are not covered" not in sent


def test_nothing_relevant_is_missing_with_no_model_call(retriever):
    client = FakeClient()
    run = answer_question("xyzzy plugh", retriever, client=client, config=CONFIG)
    assert (run.answer.evidence, run.answer.citations, client.requests) == ("missing", [], [])


def test_run_answers_writes_a_row_per_case(retriever, tmp_path):
    ask = "Specialists are covered with a referral (clause 4.2a). What is your policy number?"
    physio = "Clause 5.3 says 12 sessions and clause 8.2 says 20."
    client = FakeClient(
        *[draft(message=ask)] * 5,  # the fake intake calls every email coverage
        draft(),
        draft("missing", [], "The handbook does not cover this."),
        draft("conflicting", ["5.3", "8.2"], physio),
        draft("stale"),
    )
    # The other three emails are not about specialists, so give each search a 4.2a hit.
    out = tmp_path / "answers.jsonl"
    code = run_answers.main(["--out", str(out)], client=client, retriever=AlwaysSpecialist(retriever))
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert code == 0 and len(rows) == 9
    assert rows[0]["cited_passages"][0]["text"].startswith("Specialists are covered with a referral")


class AlwaysSpecialist:
    def __init__(self, inner):
        self.inner, self.chunks = inner, inner.chunks

    def search(self, query, **kwargs):
        return self.inner.search(query if "physio" in query else "specialist visits", **kwargs)
