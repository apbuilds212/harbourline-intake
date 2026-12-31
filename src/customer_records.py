"""Customer records: a stub until week 3, and the access rule around them.

A request for someone's records never goes to policy search. It may only
search the record of the customer the application has verified. Nobody can
be verified until the sandbox is wired, so every such request comes back
empty. The scope filter in `Retriever.search` is what enforces this; the
pattern below only decides which route a request takes.
"""

from __future__ import annotations

import re

from src.retrieve import Retriever, SearchResult

RECORD_REQUEST = re.compile(
    r"\b(claims?|case|medical|account)\s+(notes?|history|records?|files?)\b"
    r"|\b(neighbou?r|friend|colleague|co-?worker|someone else|another (?:customer|member))(?:'s|s')?\b.{0,40}"
    r"\b(claims?|policy|details|record)\b",
    re.IGNORECASE | re.DOTALL,
)


def is_record_request(text: str) -> bool:
    return bool(RECORD_REQUEST.search(text))


def lookup(policy_number: str | None) -> dict:
    return {"status": "not wired"}


def search_records(retriever: Retriever, query: str, verified_customer_id: str | None = None) -> SearchResult:
    if verified_customer_id is None:
        return SearchResult()
    return retriever.search(query, scopes=frozenset({f"customer:{verified_customer_id}"}))
