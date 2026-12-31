"""Hybrid search over the index. No model writes or picks anything here.

Order of work: scope filter, keyword (BM25) and vector ranking, reciprocal
rank fusion, then drop superseded clauses. The scope filter runs before any
scoring, so a chunk outside the caller's scopes cannot appear at any rank.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from src.ingest import Chunk, load_index

POLICY_SCOPES = frozenset({"policy"})
RRF_K = 60
DEPTH = 10  # how far down each list fusion looks
MIN_SIMILARITY = 0.25  # below this, with no keyword match either, nothing is relevant

TOKEN = re.compile(r"\d+(?:\.\d+)+[a-z]?|\w+")
STOPWORDS = frozenset(
    "a an and any anything are as at be been before but by can clause cover covered did do does for from get "
    "had has have here how i if in into is it its me my no not now of on or our please she so that the them "
    "then there they this to up us was we what when which who will with you your".split()
)


def tokenize(text: str) -> list[str]:
    words = [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


def names_clause(query: str, clause_id: str) -> bool:
    return clause_id in TOKEN.findall(query.lower())


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float
    keyword_rank: int | None
    vector_rank: int | None
    similarity: float


@dataclass
class SearchResult:
    hits: list[Hit] = field(default_factory=list)
    superseded_dropped: list[str] = field(default_factory=list)

    @property
    def ids(self) -> list[str]:
        return [h.chunk.clause_id for h in self.hits]


class Retriever:
    def __init__(self, chunks: list[Chunk], vectors: np.ndarray, embedder):
        self.chunks, self.vectors, self.embedder = chunks, vectors, embedder
        self.tokens = [Counter(tokenize(c.search_text)) for c in chunks]

    @classmethod
    def from_index(cls, embedder=None) -> "Retriever":
        from src.embed import MiniLM

        chunks, vectors = load_index()
        return cls(chunks, vectors, embedder or MiniLM())

    def _bm25(self, query: str, allowed: list[int], k1: float = 1.5, b: float = 0.75) -> dict[int, float]:
        average = sum(sum(self.tokens[i].values()) for i in allowed) / len(allowed)
        scores: dict[int, float] = {}
        for term in set(tokenize(query)):
            containing = [i for i in allowed if term in self.tokens[i]]
            idf = math.log(1 + (len(allowed) - len(containing) + 0.5) / (len(containing) + 0.5))
            for i in containing:
                tf, length = self.tokens[i][term], sum(self.tokens[i].values())
                scores[i] = scores.get(i, 0.0) + idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / average))
        return scores

    def search(self, query: str, k: int = 5, scopes: frozenset[str] = POLICY_SCOPES, mode: str = "hybrid") -> SearchResult:
        """Return the top k current chunks. mode: "hybrid", "keyword" or "vector"."""
        allowed = [i for i, c in enumerate(self.chunks) if c.scope in scopes]
        if not allowed:
            return SearchResult()

        keyword = self._bm25(query, allowed)
        query_vector = self.embedder.embed([query])[0]
        similarity = {i: float(self.vectors[i] @ query_vector) for i in allowed}
        if not keyword and max(similarity.values()) < MIN_SIMILARITY:
            return SearchResult()

        def ranks(scores: dict[int, float]) -> dict[int, int]:
            return {i: r for r, i in enumerate(sorted(scores, key=lambda i: (-scores[i], i)), start=1)}

        keyword_rank, vector_rank = ranks(keyword), ranks(similarity)
        lists = {"hybrid": [keyword_rank, vector_rank], "keyword": [keyword_rank], "vector": [vector_rank]}[mode]
        # In a single-list mode, keep the whole list so the comparison is fair.
        depth = DEPTH if mode == "hybrid" else len(allowed)
        fused: dict[int, float] = {}
        for ranking in lists:
            for i, rank in ranking.items():
                if rank <= depth:
                    fused[i] = fused.get(i, 0.0) + 1 / (RRF_K + rank)

        result = SearchResult()
        for i in sorted(fused, key=lambda i: (-fused[i], i)):
            if len(result.hits) == k:
                break
            chunk = self.chunks[i]
            if chunk.superseded_by and not names_clause(query, chunk.clause_id):
                result.superseded_dropped.append(chunk.clause_id)
                continue
            result.hits.append(
                Hit(chunk, round(fused[i], 5), keyword_rank.get(i), vector_rank.get(i), round(similarity[i], 3))
            )
        return result
