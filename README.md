# Harbourline intake

Week 1 of a simulated forward-deployed engagement with Harbourline Mutual,
an insurance support team. The intake turns one raw customer email into one
validated object that a support agent can act on:

```json
{
  "category": "coverage | billing | claim | other",
  "missing_fields": ["policy_number"],
  "next_action": "ask | draft",
  "customer_message": "the question to ask, or a draft reply for an agent to review",
  "confidence": 0.0
}
```

Nothing is sent to a customer. The output is a draft that a person reviews.

## Setup from a clean checkout

Requires Python 3.10+.

```bash
git clone <this repo> && cd harbourline-intake
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then set ANTHROPIC_API_KEY in .env
```

## The one command

```bash
python scripts/run_samples.py
```

It reads `data/emails/*.txt`, prints one JSON object per email, and writes
to `runs/week-1/`:

- `<email>.json`: the validated intake object
- `log.jsonl`: one line per email with outcome, model calls, input and
  output tokens, latency, and any validation errors
- `<email>.attempt<N>.raw.json`: the raw model response for any attempt
  that failed validation

Offline tests (no API key needed): `python -m pytest -q`

## See a validation failure being logged

All five real samples in `runs/week-1/` passed on the first call, so that
log has no failures in it. `runs/forced-failure-demo/` shows what one looks
like. **It is a forced failure, not a real model response.** To recreate it
(no API key needed):

```bash
python scripts/demo_validation_failure.py
```

The script feeds the real intake loop, validator, and logger a scripted
object that breaks a rule, then a corrected one. The result:

- `log.jsonl`: two calls, with the first call's error in `validation_failures`
- `forced_failure.attempt1.raw.json`: the rejected response, saved in full
- `forced_failure.json`: the corrected object that passed

## How it works

| Step | Owner | Where |
| --- | --- | --- |
| Receive the email | Code | `scripts/run_samples.py` |
| Classify and list missing fields | Model | `prompts/intake_v1.md` |
| Validate the object | Code | `src/schema.py` |
| Look up the policy (week 2) | Code, then model | not built yet |
| Update the ticket (week 3) | Human, then code | not built yet |

`src/intake.py` gives the model one tool, `validate_intake`. The model
proposes an object by calling it; the application validates it with
Pydantic. A failure goes back to the model as an error tool result and is
recorded in the log. The loop stops at the first valid object or after 3
model calls, and the log records which one fired (`stopped_by`).

Validation is stricter than the JSON schema: `next_action` must be `ask`
exactly when `missing_fields` is not empty, and `confidence` must be
between 0 and 1.

## Config

All config comes from the environment (or `.env`): `INTAKE_MODEL`,
`INTAKE_MAX_TOKENS`, `INTAKE_EFFORT`, `INTAKE_MAX_MODEL_CALLS`,
`INTAKE_PROMPT`. Temperature is not set because current Claude models
reject sampling parameters; `INTAKE_EFFORT` is the knob instead.

## Layout

```
data/emails/            five sample emails
prompts/intake_v1.md    the only prompt; new versions get a new file
src/                    config, schema, intake loop
scripts/run_samples.py  the one command
scripts/demo_validation_failure.py  recreates the forced failure
runs/week-1/            committed outputs and log
runs/forced-failure-demo/  scripted failure, to show how one is logged
engagement/             client solution brief
evals/cases.jsonl       empty; grows in week 4
```
