"""Build data/index/index.json from the supplied handbook.

Usage: python scripts/ingest.py [--handbook PATH]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.embed import MiniLM  # noqa: E402
from src.ingest import HANDBOOK, INDEX, build_index, chunk_customer_notes, chunk_handbook  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--handbook", type=Path, default=HANDBOOK)
    args = parser.parse_args()

    clauses, notes = chunk_handbook(args.handbook), chunk_customer_notes()
    build_index(clauses + notes, MiniLM())
    replaced = [f"{c.clause_id} -> {c.superseded_by}" for c in clauses if c.superseded_by]
    print(f"{len(clauses)} clauses from {args.handbook.name}, {len(notes)} customer note(s), index: {INDEX.relative_to(ROOT)}")
    print(f"superseded, stored and marked: {', '.join(replaced) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
