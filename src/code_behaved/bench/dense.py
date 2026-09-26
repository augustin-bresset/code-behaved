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
# Units are cut at ~512 tokens: on a CPU, encoding the 178k distinct units of
# SWE-bench Verified takes hours; 512 rather than 1024 is 1.2x faster, and
# changes the vectors little (mean cosine 0.9994 on a Django sample).
MAX_CHARS = 2000
MAX_TOKENS = 512
CHUNK = 1024  # units encoded, then cached, at a time: an interrupted run keeps its work


class Encoder(Protocol):
    name: str

    def encode(self, texts: Sequence[str], *, query: bool) -> Sequence[Sequence[float]]:
        """One normalized vector per text (an array of shape (len(texts), dim))."""
        ...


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
        self.model.max_seq_length = MAX_TOKENS

    def encode(self, texts: Sequence[str], *, query: bool) -> Sequence[Sequence[float]]:
        if query:
            texts = [QUERY_PREFIX + t for t in texts]
        return self.model.encode(list(texts), batch_size=16, normalize_embeddings=True)


class EmbeddingCache:
    """Unit vectors by (model, text hash), in SQLite, shared by all workspaces.

    Vectors stay float32 arrays: a corpus of 40k units as Python lists of
    floats would take a gigabyte.
    """

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS vectors(model TEXT, key TEXT, vec BLOB, "
            "PRIMARY KEY(model, key)) WITHOUT ROWID"
        )

    def get(self, model: str, keys: list[str]) -> dict:
        import numpy

        found = {}
        for i in range(0, len(keys), 500):
            chunk = keys[i : i + 500]
            marks = ",".join("?" * len(chunk))
            query = f"SELECT key, vec FROM vectors WHERE model = ? AND key IN ({marks})"
            for key, blob in self.conn.execute(query, [model, *chunk]):
                found[key] = numpy.frombuffer(blob, dtype=numpy.float32)
        return found

    def put(self, model: str, vectors: dict) -> None:
        import numpy

        with self.conn:
            self.conn.executemany(
                "INSERT OR REPLACE INTO vectors VALUES (?, ?, ?)",
                [(model, k, numpy.asarray(v, numpy.float32).tobytes()) for k, v in vectors.items()],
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
        missing = list(
            dict.fromkeys((k, t) for k, t in zip(keys, texts, strict=True) if k not in known)
        )
        for i in range(0, len(missing), CHUNK):
            chunk = missing[i : i + CHUNK]
            vectors = encoder.encode([t for _, t in chunk], query=False)
            fresh = {k: v for (k, _), v in zip(chunk, vectors, strict=True)}
            cache.put(encoder.name, fresh)
            known.update(cache.get(encoder.name, list(fresh)))
        import numpy

        dim = len(next(iter(known.values()))) if known else 0
        self.matrix = numpy.zeros((len(keys), dim), dtype=numpy.float32)
        for row, key in enumerate(keys):
            self.matrix[row] = known[key]
        self.encoder = encoder

    def scores(self, query: str) -> dict[str, float]:
        import numpy

        if not self.ids:
            return {}
        [q] = self.encoder.encode([query], query=True)
        sims = self.matrix @ numpy.asarray(q, dtype=numpy.float32)
        return {uid: float(s) for uid, s in zip(self.ids, sims, strict=True) if s > 0}
