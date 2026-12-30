"""Run the intake on every email in data/emails and record the results.

Usage: python scripts/run_samples.py [--emails DIR] [--out DIR]

Prints one JSON object per email, then writes:
  <out>/<email>.json               the validated intake object
  <out>/<email>.attempt<N>.raw.json raw model response for any failed attempt
  <out>/log.jsonl                  one line per email: outcome, calls, tokens, latency, errors
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import load_config  # noqa: E402
from src.intake import run_traced  # noqa: E402


def main(argv: list[str] | None = None, client=None, config=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--emails", default=str(ROOT / "data" / "emails"))
    parser.add_argument("--out", default=str(ROOT / "runs" / "week-1"))
    args = parser.parse_args(argv)

    config = config or load_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "log.jsonl"
    emails = sorted(Path(args.emails).glob("*.txt"))
    if not emails:
        print(f"no emails found in {args.emails}", file=sys.stderr)
        return 1

    valid = 0
    with log_path.open("a", encoding="utf-8") as log:
        for path in emails:
            result = run_traced(path.read_text(encoding="utf-8"), client=client, config=config)

            for attempt in result.validation_failures:
                raw_path = out / f"{path.stem}.attempt{attempt.call}.raw.json"
                raw_path.write_text(json.dumps(attempt.raw_response, indent=2, ensure_ascii=False), encoding="utf-8")

            entry = {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "email": path.name,
                "model": config.model,
                "prompt": config.prompt_path.name,
                "outcome": "valid" if result.intake else "invalid",
                "stopped_by": result.stopped_by,
                "model_calls": result.model_calls,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "latency_ms": result.latency_ms,
                "validation_failures": [
                    {"call": a.call, "error": a.error} for a in result.validation_failures
                ],
            }
            log.write(json.dumps(entry, ensure_ascii=False) + "\n")

            if result.intake:
                valid += 1
                obj = result.intake.model_dump()
                (out / f"{path.stem}.json").write_text(
                    json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
                )
                print(json.dumps({"email": path.name, **obj}, ensure_ascii=False))
            else:
                print(json.dumps({"email": path.name, "outcome": "invalid"}), file=sys.stderr)
            print(
                f"  calls={result.model_calls} tokens_in={result.input_tokens} "
                f"tokens_out={result.output_tokens} latency_ms={result.latency_ms} "
                f"stopped_by={result.stopped_by} validation_failures={len(result.validation_failures)}",
                file=sys.stderr,
            )

    print(f"{valid}/{len(emails)} valid. Log: {log_path}", file=sys.stderr)
    return 0 if valid == len(emails) else 2


if __name__ == "__main__":
    raise SystemExit(main())
