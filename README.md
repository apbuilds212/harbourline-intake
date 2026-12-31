# Harbourline intake

A simulated forward-deployed engagement with Harbourline Mutual, an
insurance support team, built up week by week.

- **Week 1, intake:** one raw customer email becomes one validated object.
- **Week 2, retrieval:** a coverage question gets an answer that cites a
  handbook clause, or an honest "the evidence is missing, conflicting, or
  stale". See the [retrieval report](docs/retrieval-report.md).

The intake object a support agent acts on:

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

## Week 2: cite the clause or decline

Build the index from the handbook (no API key needed):

```bash
python scripts/ingest.py
```

The first run downloads a small local embedding model (about 80 MB) to
`.cache/`. The built index is committed at `data/index/index.json`.

| Command | API key | Writes |
| --- | --- | --- |
| `python scripts/retrieval_report.py` | no | `runs/week-2/retrieval.json`, and the tables in the report |
| `python scripts/access_test.py` | no | `runs/week-2/access-test.json` |
| `python scripts/run_answers.py` | yes | `runs/week-2/answers.jsonl`: the coverage emails plus four must-behave questions |

**The handbook is a stand-in.** `data/handbook/harbourline_handbook.md` was
written for this repo because the course's supplied file was not available.
Clauses 4.2 and 4.2a follow the course material; the rest is invented,
including the pair that disagrees on purpose (5.3 and 8.2). To use another
handbook, replace that file and re-run the commands above. Each clause
needs a `Clause <id>: <title>` heading and an `Effective:` line, plus
`Superseded by:` if it was replaced. The labels in `evals/` name clause
ids, so they need updating with it.

What each answer adds to the intake:

```json
{
  "evidence": "enough | missing | conflicting | stale",
  "citations": ["4.2a"],
  "customer_message": "Specialists are covered with a referral (clause 4.2a)."
}
```

- **Search runs before the model.** Keyword (BM25) and vector rankings are
  fused, and the top 5 clauses are returned with scores.
- **A superseded clause is dropped** unless the question names it. Even
  then its text is withheld from the model, so it cannot be quoted.
- **Code checks every draft.** A citation that search did not return, a
  clause named in the message but not cited, or repeated superseded
  wording is rejected and sent back, up to 3 calls. Rejected drafts are
  kept in the log.
- **Customer records are filtered in the index.** Every chunk has a scope,
  and the filter runs before scoring. Record lookup returns `not wired`
  until week 3, so nobody is verified and every record request is empty.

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
| Search the handbook | Code | `src/retrieve.py` |
| Draft with citations, or decline | Model | `prompts/answer_v1.md` |
| Check citations and evidence | Code | `src/answer.py` |
| Look up the customer (week 3) | Code | stub in `src/customer_records.py` |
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
`INTAKE_PROMPT`, `ANSWER_PROMPT`. Temperature is not set because current Claude models
reject sampling parameters; `INTAKE_EFFORT` is the knob instead.

## Layout

```
data/emails/            five sample emails
data/handbook/          the policy handbook (stand-in)
data/customer_records/  one simulated claim note, for the access test
data/index/             the built index
prompts/                one file per prompt version
src/                    intake, ingestion, search, answers
scripts/                the commands above
runs/week-1/            committed intake outputs and log
runs/week-2/            retrieval results, access test, answers
runs/forced-failure-demo/  scripted failure, to show how one is logged
docs/retrieval-report.md   what search finds and what it misses
engagement/             client solution brief
evals/                  labelled queries; cases.jsonl grows in week 4
```
