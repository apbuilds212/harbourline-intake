"""Offline tests for the loop and the schema. No API key needed."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts import run_samples
from src.config import Config
from src.intake import IntakeFailed, run, run_traced
from src.schema import Intake

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Config(
    model="fake-model",
    max_tokens=1000,
    effort="low",
    max_model_calls=3,
    prompt_path=ROOT / "prompts" / "intake_v1.md",
)

VALID = {
    "category": "coverage",
    "missing_fields": ["policy_number"],
    "next_action": "ask",
    "customer_message": "Could you send your policy number?",
    "confidence": 0.9,
}
INVALID = {**VALID, "next_action": "draft"}  # missing field but not asking


@dataclass
class Block:
    input: dict
    id: str = "toolu_1"
    type: str = "tool_use"
    name: str = "validate_intake"


@dataclass
class Usage:
    input_tokens: int = 100
    output_tokens: int = 20


@dataclass
class Response:
    content: list
    stop_reason: str = "tool_use"
    usage: Usage = field(default_factory=Usage)

    def model_dump(self, mode: str = "json") -> dict:
        return {"content": [b.__dict__ for b in self.content], "stop_reason": self.stop_reason}


class FakeClient:
    def __init__(self, proposals: list[dict]):
        self.proposals = proposals
        self.requests: list[dict] = []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return Response(content=[Block(input=self.proposals[len(self.requests) - 1])])


def test_valid_first_try_stops_after_one_call():
    client = FakeClient([VALID])
    result = run_traced("email", client=client, config=CONFIG)
    assert result.stopped_by == "valid"
    assert result.model_calls == 1


def test_validation_failure_is_returned_to_model_and_recorded():
    client = FakeClient([INVALID, VALID])
    result = run_traced("email", client=client, config=CONFIG)
    assert result.stopped_by == "valid"
    assert result.model_calls == 2
    assert len(result.validation_failures) == 1
    assert "next_action must be 'ask'" in result.validation_failures[0].error
    assert result.validation_failures[0].raw_response is not None
    tool_result = client.requests[1]["messages"][2]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["is_error"] is True


def test_loop_stops_at_three_calls():
    client = FakeClient([INVALID, INVALID, INVALID, VALID])
    with pytest.raises(IntakeFailed) as exc:
        run("email", client=client, config=CONFIG)
    assert exc.value.result.model_calls == 3
    assert exc.value.result.stopped_by == "max_model_calls"
    assert len(client.requests) == 3


def test_run_samples_writes_validation_failure_to_log(tmp_path, monkeypatch):
    emails, out = tmp_path / "emails", tmp_path / "out"
    emails.mkdir()
    (emails / "sample.txt").write_text("email", encoding="utf-8")
    client = FakeClient([INVALID, VALID])
    monkeypatch.setattr("src.intake.anthropic.Anthropic", lambda: client)
    monkeypatch.setattr(run_samples, "load_config", lambda: CONFIG)
    monkeypatch.setattr(sys, "argv", ["run_samples.py", "--emails", str(emails), "--out", str(out)])

    assert run_samples.main() == 0

    [line] = (out / "log.jsonl").read_text(encoding="utf-8").splitlines()
    entry = json.loads(line)
    assert entry["outcome"] == "valid"
    assert entry["model_calls"] == 2
    [failure] = entry["validation_failures"]
    assert failure["call"] == 1
    assert "next_action must be 'ask'" in failure["error"]
    raw = json.loads((out / "sample.attempt1.raw.json").read_text(encoding="utf-8"))
    assert raw["content"][0]["input"] == INVALID


@pytest.mark.parametrize(
    "bad",
    [
        {**VALID, "category": "complaint"},
        {**VALID, "confidence": 1.5},
        {**VALID, "missing_fields": [], "next_action": "ask"},
        {**VALID, "customer_message": ""},
        {**VALID, "extra": "nope"},
    ],
)
def test_schema_rejects_bad_objects(bad):
    with pytest.raises(ValidationError):
        Intake.model_validate(bad)
