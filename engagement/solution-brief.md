# Harbourline Mutual: support intake pilot

_Solution brief, page 1. Draft, week 1. Simulated client engagement for the
Maven "AI Forward Deployed Engineer" course._

## The problem

Harbourline's support team reads every customer email by hand to work out
what kind of request it is and whether the customer gave enough to act on.
Emails arrive in free text, sometimes in more than one language, and often
without the policy number or claim id the team needs. The first reply is
frequently just a request for missing details, and it takes an agent's
time to write.

## The user

A Harbourline support agent working the shared inbox. They stay in charge
of every customer reply. The pilot gives them, for each email, a category,
the identifiers that are missing, and either the question to ask the
customer or a draft reply to review.

## What the pilot does

1. Reads one inbound email.
2. Classifies it as coverage, billing, claim, or other.
3. Lists missing identifiers (policy number, claim id, and so on).
4. Proposes the next action: ask for what is missing, or draft a reply.
5. Validates that output in code and logs tokens and latency for each email.

## What the pilot will not do

1. **Send email.** Every customer message is a draft that an agent sends.
2. **Pay, approve, or deny a claim.** Claim decisions stay with adjusters.
3. **Promise coverage.** It may not tell a customer a treatment is covered
   unless it cites a current policy clause, and even then an agent sends it.
4. **Change policy, billing, or ticket records.** Ticket updates come in
   week 3, and only after a person approves.
5. **Handle phone, chat, or attachments.** Email body text only.

## How we will know it works

- Every sample email produces an object that passes schema validation.
- If a coverage or billing email has no policy number, `missing_fields`
  includes `policy_number` and `next_action` is `ask`.
- A coverage answer cites a current clause, never a superseded one. With no
  clause to cite, or two that disagree, it says so and a person decides.
- A request for another customer's records returns nothing.
- No step uses more than 3 model calls, and every call is logged with
  tokens and latency.
