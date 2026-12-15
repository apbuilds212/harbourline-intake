"""Runtime config, read from the environment (and an optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Config:
    model: str
    max_tokens: int
    effort: str
    max_model_calls: int
    prompt_path: Path


def load_config() -> Config:
    return Config(
        model=os.getenv("INTAKE_MODEL", "claude-opus-5-5"),
        max_tokens=int(os.getenv("INTAKE_MAX_TOKENS", "4000")),
        effort=os.getenv("INTAKE_EFFORT", "low"),
        max_model_calls=int(os.getenv("INTAKE_MAX_MODEL_CALLS", "3")),
        prompt_path=ROOT / os.getenv("INTAKE_PROMPT", "prompts/intake_v1.md"),
    )
