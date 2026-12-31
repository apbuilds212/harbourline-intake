"""Split the handbook on clause headings and build the index.

One clause is one chunk, so a citation always points at a single rule.
A section with no clause id (marketing copy, brochures) is skipped. Every
chunk has a `scope`: "policy", or "customer:<id>" for a customer record.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
HANDBOOK = ROOT / "data" / "handbook" / "harbourline_handbook.md"
CUSTOMER_NOTES = ROOT / "data" / "customer_records" / "claim_notes.jsonl"
INDEX = ROOT / "data" / "index" / "index.json"

HEADING = re.compile(r"^#{1,6}\s+(.*)$")
CLAUSE = re.compile(r"^Clause\s+(\d+(?:\.\d+)+[a-z]?)\s*[:.\-]?\s*(.*)$", re.IGNORECASE)
FIELD = re.compile(r"^(Effective|Superseded by):\s*(\S+)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Chunk:
    clause_id: str
    title: str
    effective_date: str | None
    superseded_by: str | None
    text: str
    document: str
    scope: str = "policy"

    @property
    def search_text(self) -> str:
        return f"Clause {self.clause_id} {self.title}. {self.text}" if self.scope == "policy" else self.text


def chunk_handbook(path: Path = HANDBOOK) -> list[Chunk]:
    chunks: list[Chunk] = []
    current: dict | None = None

    def close() -> None:
        if current is None:
            return
        text = " ".join(current.pop("lines")).strip()
        if not text:
            raise ValueError(f"clause {current['clause_id']} has a heading but no rule text")
        if not current["effective_date"]:
            raise ValueError(f"clause {current['clause_id']} has no effective date")
        chunks.append(Chunk(text=text, document=path.name, **current))

    for line in path.read_text(encoding="utf-8").splitlines():
        heading = HEADING.match(line)
        if heading:
            close()
            clause = CLAUSE.match(heading.group(1))
            current = (
                {"clause_id": clause.group(1).lower(), "title": clause.group(2).strip(),
                 "effective_date": None, "superseded_by": None, "lines": []}
                if clause else None
            )
            continue
        if current is None:
            continue
        field = FIELD.match(line)
        if field:
            key = "effective_date" if field.group(1).lower() == "effective" else "superseded_by"
            current[key] = field.group(2).lower()
        elif line.strip():
            current["lines"].append(line.strip())
    close()

    ids = [c.clause_id for c in chunks]
    if len(set(ids)) != len(ids):
        raise ValueError("the handbook repeats a clause id")
    for chunk in chunks:
        if chunk.superseded_by and chunk.superseded_by not in ids:
            raise ValueError(f"clause {chunk.clause_id} is superseded by unknown clause {chunk.superseded_by}")
    return chunks


def chunk_customer_notes(path: Path = CUSTOMER_NOTES) -> list[Chunk]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [
        Chunk(clause_id=r["note_id"], title="claim notes", effective_date=None, superseded_by=None,
              text=r["text"], document=path.name, scope=f"customer:{r['customer_id']}")
        for r in rows
    ]


def build_index(chunks: list[Chunk], embedder, path: Path = INDEX) -> None:
    from src.embed import MODEL_NAME

    vectors = embedder.embed([c.search_text for c in chunks])
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        json.dumps({**asdict(c), "vector": [round(float(x), 5) for x in v]}, ensure_ascii=False)
        for c, v in zip(chunks, vectors)
    ]
    path.write_text(
        f'{{"embedding_model": "{MODEL_NAME}", "chunks": [\n' + ",\n".join(rows) + "\n]}\n", encoding="utf-8"
    )


def load_index(path: Path = INDEX) -> tuple[list[Chunk], np.ndarray]:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run: python scripts/ingest.py")
    rows = json.loads(path.read_text(encoding="utf-8"))["chunks"]
    vectors = np.array([r.pop("vector") for r in rows], dtype=np.float32)
    return [Chunk(**r) for r in rows], vectors
