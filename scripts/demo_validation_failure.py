"""Force one validation failure, to show how the intake logs it.

This makes NO API call. A scripted stand-in replaces the model: it first
submits an object that breaks a rule, then a corrected one. The loop, the
validation, and the logging are the same code the real samples use.

Usage: python scripts/demo_validation_failure.py [--out DIR]
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import run_samples  # noqa: E402
from src.config import load_config  # noqa: E402

MODEL_LABEL = "SIMULATED-no-api-call"

CORRECTED = {
    "category": "coverage",
    "missing_fields": ["policy_number"],
    "next_action": "ask",
    "customer_message": "Could you please send us your policy number?",
    "confidence": 0.9,
}
# Breaks a rule: a field is missing, so next_action must be "ask".
BROKEN = {**CORRECTED, "next_action": "draft"}


class ScriptedResponse:
    stop_reason = "tool_use"
    usage = SimpleNamespace(input_tokens=0, output_tokens=0)

    def __init__(self, call: int, proposed: dict):
        self.content = [
            SimpleNamespace(type="tool_use", id=f"simulated_{call}", name="validate_intake", input=proposed)
        ]

    def model_dump(self, mode: str = "json") -> dict:
        return {
            "simulated": True,
            "note": "Scripted by scripts/demo_validation_failure.py. Not a real model response.",
            "model": MODEL_LABEL,
            "stop_reason": self.stop_reason,
            "content": [vars(block) for block in self.content],
        }


class ScriptedClient:
    """Stands in for anthropic.Anthropic and returns the proposals in order."""

    def __init__(self, proposals: list[dict]):
        self._proposals = proposals
        self._calls = 0
        self.messages = self

    def create(self, **_kwargs) -> ScriptedResponse:
        self._calls += 1
        return ScriptedResponse(self._calls, self._proposals[self._calls - 1])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "runs" / "forced-failure-demo"))
    args = parser.parse_args(argv)

    # The runner appends to its log; start fresh so the demo has one entry.
    (Path(args.out) / "log.jsonl").unlink(missing_ok=True)
    config = replace(load_config(), model=MODEL_LABEL, max_model_calls=3)

    print("Forced failure demo: scripted responses, no API call.", file=sys.stderr)
    with tempfile.TemporaryDirectory() as emails:
        shutil.copy(ROOT / "data" / "emails" / "01_priya_specialist.txt", Path(emails) / "forced_failure.txt")
        return run_samples.main(
            ["--emails", emails, "--out", args.out],
            client=ScriptedClient([BROKEN, CORRECTED]),
            config=config,
        )


if __name__ == "__main__":
    raise SystemExit(main())
