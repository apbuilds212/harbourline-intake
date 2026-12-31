"""Local sentence embeddings: all-MiniLM-L6-v2 through onnxruntime.

No API key and no per-query cost. The model (about 80 MB) is downloaded
once to .cache/ and its checksum is verified before use.
"""

from __future__ import annotations

import hashlib
import tarfile
from functools import cached_property
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MODEL_NAME = "all-MiniLM-L6-v2"
MODEL_URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
MODEL_SHA256 = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
MAX_TOKENS = 256
CACHE = ROOT / ".cache" / MODEL_NAME


def _model_dir() -> Path:
    target = CACHE / "onnx"
    if (target / "model.onnx").exists():
        return target
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / "onnx.tar.gz"
    print(f"downloading {MODEL_NAME} (about 80 MB, first run only)...", flush=True)
    response = httpx.get(MODEL_URL, timeout=300, follow_redirects=True)
    response.raise_for_status()
    archive.write_bytes(response.content)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != MODEL_SHA256:
        archive.unlink()
        raise RuntimeError("embedding model checksum mismatch; download removed")
    with tarfile.open(archive) as tar:
        tar.extractall(CACHE, filter="data")
    archive.unlink()
    return target


class MiniLM:
    @cached_property
    def _loaded(self):
        import onnxruntime
        from tokenizers import Tokenizer

        folder = _model_dir()
        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        session = onnxruntime.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])
        return tokenizer, session

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return one unit-length row per text."""
        tokenizer, session = self._loaded
        rows = []
        for text in texts:
            encoded = tokenizer.encode(text)
            row = [i for i, keep in zip(encoded.ids, encoded.attention_mask) if keep]
            rows.append(row if len(row) <= MAX_TOKENS else row[: MAX_TOKENS - 1] + row[-1:])  # keep [SEP]
        ids = np.zeros((len(rows), max(map(len, rows))), dtype=np.int64)
        mask = np.zeros_like(ids)
        for n, row in enumerate(rows):
            ids[n, : len(row)] = row
            mask[n, : len(row)] = 1
        hidden = session.run(
            None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        )[0]
        weights = mask[..., None].astype(np.float32)
        pooled = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)
