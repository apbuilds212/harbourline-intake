# Retrieval report, week 2

**The right clause came back in the top 5 for 8 of 10 labelled queries.**
Two missed: a late-claim question in everyday words, and a question in
Spanish. No superseded clause was returned for any query.

The handbook is a stand-in written for this repo (34 clauses), so these
numbers describe this search on this text, not Harbourline's real policies.
The queries and expected clauses were committed before any search code
existed, and search was not tuned on them afterwards. No model is involved.

## Results


A query with two expected clauses counts as a hit only if both come back.
The number is the clause's position in the results.

## The misses

- **q04, "How long do I have to send you the bill after my appointment?"**
  Clause 6.1 says "claim", "submitted" and "date of service", so keyword
  search finds nothing in it. Vector search ranked it 2nd, but clause 4.2a
  contains the word "appointment", and fusion lifted clauses found by both
  searches above it. Fusion caused this miss.
- **q08, "¿Mi plan paga las gafas graduadas?"** The embedding model is
  English only and the handbook has no Spanish, so neither search had a
  signal. Translating the question before search is the likely fix. The
  bilingual sample email still finds 4.2a, because it repeats itself in
  English.

If the expected clause is not in the top 5, the model cannot cite it. The
safe outcome for both queries is `missing`, and a person checks.

## Is hybrid worth it here?

Only partly. Hybrid and vector each hit 8 of 10, but on different queries:
hybrid recovered q09, which vector missed, and lost q04, which vector had.
Vector also put the expected clause first more often. Ten queries are too
few to pick a winner. Hybrid stays because an exact clause number is a
strong signal, and the next thing to try is reranking the fused list,
measured on new labelled queries as well as these.

## Known limits

- Search almost always returns something. "What is the excess on a
  veterinary plan?" brings back the excess clause for health plans, so
  deciding that the evidence is missing falls to the model, not to a score.
- Whether two current clauses conflict is also the model's call. Code
  checks that both ids are cited and that both were retrieved.

## Access test

A customer asks for a neighbour's claim notes. Nothing comes back: no
chunks, no customer fields, no model call. The index does hold a simulated
note for that neighbour, and it is found once its scope is opened, so the
empty result comes from the filter. See
[`access-test.json`](../runs/week-2/access-test.json).

To reproduce: `python scripts/ingest.py`, then
`python scripts/retrieval_report.py` and `python scripts/access_test.py`.
