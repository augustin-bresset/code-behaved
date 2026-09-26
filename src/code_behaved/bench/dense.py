"""Dense retrieval: a code embedding model in place of BM25 as the text signal.

Published localizers (SweRank, ICLR 2026) show dense code retrievers far ahead
of BM25 on SWE-bench; the question for code-behaved is whether graphs and
executions still add something on top of one. Units are embedded once and
cached by content (the base commits of one repository share most of their
code), so a benchmark encodes each distinct function a single time.

Needs the ``dense`` extra (sentence-transformers, CPU torch).
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from .corpus import Corpus

MODEL = "nomic-ai/CodeRankEmbed"
REVISION = "3c4b60807d71f79b43f3c4363786d9493691f8b1"  # its remote code runs: pin it
QUERY_PREFIX = "Represent this query for searching relevant code: "
MAX_CHARS = 4000  # ~1k tokens: enough for most units, cheap on a CPU


class Encoder(Protocol):
    name: str

    def encode(self, texts: Sequence[str], *, query: bool) -> list[list[float]]: ...


class SentenceEncoder:
    """A sentence-transformers code model (default CodeRankEmbed), on CPU."""

    def __init__(
        self, model: str = MODEL, threads: int | None = None, revision: str | None = REVISION
    ) -> None:
        import torch
        from sentence_transformers import SentenceTransformer

        torch.set_num_threads(threads or max(1, (os.cpu_count() or 2) // 2))
        self.name = model
        self.model = SentenceTransformer(
            model,
            trust_remote_code=True,
            revision=revision if model == MODEL else None,
            device="cpu",
        )
        self.model.max_seq_length = 1024

    def encode(self, texts: Sequence[str], *, query: bool) -> list[list[float]]:
        if query:
            texts = [QUERY_PREFIX + t for t in texts]
        vectors = self.model.encode(list(texts), batch_size=16, normalize_embeddings=True)
        return [v.tolist() for v in vectors]


class EmbeddingCache:
    """Unit vectors by (model, text hash), in SQLite, shared by all workspaces."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS vectors(model TEXT, key TEXT, vec BLOB, "
            "PRIMARY KEY(model, key)) WITHOUT ROWID"
        )

    def get(self, model: str, keys: list[str]) -> dict[str, list[float]]:
        import array

        found: dict[str, list[float]] = {}
        for i in range(0, len(keys), 500):
            chunk = keys[i : i + 500]
            marks = ",".join("?" * len(chunk))
            query = f"SELECT key, vec FROM vectors WHERE model = ? AND key IN ({marks})"
            for key, blob in self.conn.execute(query, [model, *chunk]):
                found[key] = array.array("f", blob).tolist()
        return found

    def put(self, model: str, vectors: dict[str, list[float]]) -> None:
        import array

        with self.conn:
            self.conn.executemany(
                "INSERT OR REPLACE INTO vectors VALUES (?, ?, ?)",
                [(model, k, array.array("f", v).tobytes()) for k, v in vectors.items()],
            )


def unit_text(uid: str, file: str, text: str) -> str:
    return f"{file}\n{uid.partition(':')[2]}\n{text}"[:MAX_CHARS]


class DenseIndex:
    """Cosine similarity of a query with every unit of a corpus."""

    def __init__(self, corpus: Corpus, encoder: Encoder, cache: EmbeddingCache) -> None:
        self.ids = list(corpus.units)
        texts = [unit_text(u, corpus.units[u].file, corpus.units[u].text) for u in self.ids]
        keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
        known = cache.get(encoder.name, keys)
        missing = [(k, t) for k, t in zip(keys, texts, strict=True) if k not in known]
        if missing:
            fresh = dict(
                zip(
                    [k for k, _ in missing],
                    encoder.encode([t for _, t in missing], query=False),
                    strict=True,
                )
            )
            cache.put(encoder.name, fresh)
            known.update(fresh)
        import numpy

        self.matrix = numpy.asarray([known[k] for k in keys], dtype=numpy.float32)
        self.encoder = encoder

    def scores(self, query: str) -> dict[str, float]:
        import numpy

        if not self.ids:
            return {}
        [q] = self.encoder.encode([query], query=True)
        sims = self.matrix @ numpy.asarray(q, dtype=numpy.float32)
        return {uid: float(s) for uid, s in zip(self.ids, sims, strict=True) if s > 0}
