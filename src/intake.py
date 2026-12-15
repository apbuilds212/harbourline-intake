"""Week 1 intake: one raw email in, one validated Intake object out.

The model proposes an object by calling the `validate_intake` tool. This
code runs the check. On failure the error goes back to the model as the
tool result. The loop stops at the first valid object or after
`max_model_calls` model calls, whichever comes first, and records which.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import anthropic
from pydantic import ValidationError

from src.config import Config, load_config
from src.schema import Intake, tool_input_schema

TOOL_NAME = "validate_intake"


@dataclass
class Attempt:
    call: int
    input_tokens: int
    output_tokens: int
    latency_ms: int
    stop_reason: str | None
    proposed: Any = None
    error: str | None = None
    raw_response: Any = None


@dataclass
class IntakeRun:
    intake: Intake | None
    stopped_by: str  # "valid" or "max_model_calls"
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def model_calls(self) -> int:
        return len(self.attempts)

    @property
    def input_tokens(self) -> int:
        return sum(a.input_tokens for a in self.attempts)

    @property
    def output_tokens(self) -> int:
        return sum(a.output_tokens for a in self.attempts)

    @property
    def latency_ms(self) -> int:
        return sum(a.latency_ms for a in self.attempts)

    @property
    def validation_failures(self) -> list[Attempt]:
        return [a for a in self.attempts if a.error]


class IntakeFailed(RuntimeError):
    def __init__(self, result: IntakeRun):
        super().__init__(f"no valid intake after {result.model_calls} model calls")
        self.result = result


def _tool() -> dict:
    return {
        "name": TOOL_NAME,
        "description": (
            "Submit the intake object for this email. The application validates it "
            "and returns either 'valid' or the validation error to fix."
        ),
        "input_schema": tool_input_schema(),
    }


def _validate(proposed: Any) -> tuple[Intake | None, str | None]:
    try:
        return Intake.model_validate(proposed), None
    except ValidationError as exc:
        return None, str(exc)


def run_traced(email: str, client: anthropic.Anthropic | None = None, config: Config | None = None) -> IntakeRun:
    config = config or load_config()
    client = client or anthropic.Anthropic()
    system_prompt = config.prompt_path.read_text(encoding="utf-8")
    messages: list[dict] = [{"role": "user", "content": f"<email>\n{email.strip()}\n</email>"}]
    result = IntakeRun(intake=None, stopped_by="max_model_calls")

    for call in range(1, config.max_model_calls + 1):
        started = time.perf_counter()
        response = client.messages.create(
            model=config.model,
            max_tokens=config.max_tokens,
            system=system_prompt,
            tools=[_tool()],
            tool_choice={"type": "auto"},
            output_config={"effort": config.effort},
            messages=messages,
        )
        latency_ms = round((time.perf_counter() - started) * 1000)
        attempt = Attempt(
            call=call,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            latency_ms=latency_ms,
            stop_reason=response.stop_reason,
        )
        result.attempts.append(attempt)
        messages.append({"role": "assistant", "content": response.content})

        tool_use = next((b for b in response.content if b.type == "tool_use" and b.name == TOOL_NAME), None)
        if tool_use is None:
            attempt.error = f"no {TOOL_NAME} call (stop_reason={response.stop_reason})"
            attempt.raw_response = response.model_dump(mode="json")
            messages.append({"role": "user", "content": f"Submit the intake object by calling {TOOL_NAME}."})
            continue

        attempt.proposed = tool_use.input
        intake, error = _validate(tool_use.input)
        if intake is not None:
            result.intake = intake
            result.stopped_by = "valid"
            return result

        attempt.error = error
        attempt.raw_response = response.model_dump(mode="json")
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_use.id,
                        "is_error": True,
                        "content": f"Validation failed. Fix the object and call {TOOL_NAME} again.\n{error}",
                    }
                ],
            }
        )

    return result


def run(email: str, client: anthropic.Anthropic | None = None, config: Config | None = None) -> Intake:
    """Return a validated Intake, or raise IntakeFailed with the full trace."""
    result = run_traced(email, client=client, config=config)
    if result.intake is None:
        raise IntakeFailed(result)
    return result.intake
