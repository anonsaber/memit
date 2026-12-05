"""Hybrid retrieval: Workers AI embeddings + Cloudflare Vectorize.

Precise lookup stays on FTS5 (tags, sources, CVE numbers, error codes,
commands). Semantic recall goes through one vector per page in Vectorize.
The two channels are merged with reciprocal rank fusion; when the vector
channel is unavailable (no bindings, local dev) every caller falls back
to pure FTS5 with zero extra cost.

Performance notes (性能优先):
- The router is pure computation, no I/O: exact queries never touch the
  embedding API at all.
- Read-path vector matches resolve display fields from PageSummary (no
  payload loads); the extra D1 query only runs when the vector channel
  actually runs.
- Write-path indexing is best-effort and never fails a save: a failed
  upsert is logged and repaired later by the daily health scan.
- Backfill embeds up to 100 texts per API call and upserts in one call.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from wiki.review import HttpJsonPoster
from wiki.storage.base import build_fts_row

logger = logging.getLogger(__name__)

# bge-m3: 1024 dims, multilingual (incl. Chinese), 8192-token context.
EMBEDDING_MODEL = "@cf/baai/bge-m3"
EMBEDDING_DIMENSIONS = 1024

# One vector per page; batch limits match the Vectorize/Workers AI docs.
MAX_EMBED_TEXTS_PER_CALL = 100
MAX_GET_BY_IDS = 20
VECTOR_TOP_K = 20
RRF_K = 60

# Similarity floors: below this a vector match is noise, not signal.
COSINE_FLOOR = 0.5
SIMILAR_COSINE_FLOOR = 0.6
# find_similar adds 5.0 * (cosine - floor) to the token score, so a
# 0.80-cosine semantic match is worth about one shared title term.
SIMILAR_VECTOR_WEIGHT = 5.0

# Embed text is truncated to keep the worst case (dense CJK, ~1 token per
# char) inside the model's 8192-token context window. Title/summary/
# symptoms come first, so truncation only drops long body text.
_MAX_EMBED_CHARS = 6000

# --- Query routing -------------------------------------------------------

_EXACT_CVE_RE = re.compile(r"CVE-\d{4}-\d+", re.IGNORECASE)
_EXACT_VERSION_RE = re.compile(r"\d+\.\d+(?:\.\d+)?")
_EXACT_PATH_RE = re.compile(r"[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-/]+")
_EXACT_HEX_ID_RE = re.compile(r"\b[a-f0-9]{8,}\b")
_EXACT_SINGLE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
_SEMANTIC_QUESTION_RE = re.compile(r"怎么|如何|为什么|怎么办|怎样|什么|哪|是否|为何")
_SEMANTIC_PARTICLE_RE = re.compile(r"[的了是在和与]")
_ASCII_TECH_TOKEN_RE = re.compile(r"[A-Za-z0-9_.\-]{2,}")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def classify_query(query: str) -> Literal["exact", "semantic", "both"]:
    """Route a query to the FTS5 channel, the vector channel, or both.

    Exact: quoted strings, CVE numbers, version numbers, paths, hex ids,
    or a single ASCII token (command / name / tag). These are lookups,
    not questions — embedding them would only add latency and noise.
    Semantic: a question word, or a longer Chinese description that reads
    like a sentence. Both: everything in between (short symptom phrases
    like "登录失败"), where either channel may have the answer.
    """
    q = query.strip()
    if not q:
        return "exact"
    if len(q) >= 2 and q.startswith('"') and q.endswith('"'):
        return "exact"
    if (
        _EXACT_CVE_RE.search(q)
        or _EXACT_VERSION_RE.search(q)
        or _EXACT_PATH_RE.search(q)
        or _EXACT_HEX_ID_RE.search(q)
    ):
        return "exact"
    if len(q) <= 32 and _EXACT_SINGLE_TOKEN_RE.match(q):
        return "exact"
    if _SEMANTIC_QUESTION_RE.search(q):
        # Question containing ASCII technical terms (e.g. "如何排查 OOMKilled") benefits from
        # both FTS5 exact term recall and semantic similarity.
        if _ASCII_TECH_TOKEN_RE.search(q):
            return "both"
        return "semantic"
    if len(q) >= 10 and _CJK_RE.search(q) and (
        " " in q or _SEMANTIC_PARTICLE_RE.search(q)
    ):
        return "semantic"
    return "both"


def rrf_merge(
    ranked_lists: list[list[str]], k: int = RRF_K
) -> list[tuple[str, float]]:
    """Reciprocal rank fusion over ranked page-id lists.

    score = sum(1 / (k + rank)) over every list containing the page.
    Returns (page_id, score) sorted by score descending. No I/O.
    """
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, page_id in enumerate(ranked):
            scores[page_id] = scores.get(page_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


# --- Embedding text ------------------------------------------------------


def build_page_embedding_text(page: dict[str, Any]) -> str:
    """Build the single text embedded per page.

    Mirrors the FTS5 row fields (title, summary, search phrases, symptoms,
    tags, body). The head fields carry the most signal, so truncation only
    ever drops body text.
    """
    _row = build_fts_row(page)
    body_text = _row[9]
    parts = [
        str(page.get("title") or ""),
        str(page.get("summary") or ""),
        " ".join(str(x) for x in page.get("search_phrases", [])),
        " ".join(str(item) for item in page.get("symptoms", [])),
        " ".join(str(x) for x in page.get("tags", [])),
        body_text,
    ]
    text = "\n".join(part for part in parts if part.strip())
    if len(text) > _MAX_EMBED_CHARS:
        text = text[:_MAX_EMBED_CHARS]
    return text


# --- JS interop ----------------------------------------------------------


def _to_py(value: Any) -> Any:
    """Convert a Pyodide JsProxy result into plain Python primitives safely."""
    if value is None:
        return None
    if hasattr(value, "to_py"):
        return value.to_py()
    return value


class VectorIndexError(RuntimeError):
    """Raised when an embedding or Vectorize call fails or returns garbage."""


# --- Embedding providers -------------------------------------------------


class EmbeddingProvider(Protocol):
    """Turn texts into embedding vectors. One call may embed a batch."""

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class WorkersAiEmbeddingProvider:
    """Embeddings via the Workers AI binding (bge-m3 by default).

    The binding is swappable: this is the default provider, not the only
    one. Call shape follows the D1 store in this codebase — await the
    binding method, then convert the JsProxy result with _to_py.
    """

    def __init__(self, ai_binding: Any, model: str = EMBEDDING_MODEL) -> None:
        self._ai = ai_binding
        self._model = model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        result = await self._ai.run(self._model, {"text": texts})
        converted = _to_py(result)
        if isinstance(converted, dict):
            data = converted.get("data")
        else:
            data = getattr(converted, "data", None)
        data = _to_py(data)
        if not isinstance(data, list) or len(data) != len(texts):
            raise VectorIndexError(
                f"Workers AI {self._model} returned {len(data) if isinstance(data, list) else type(data).__name__} "
                f"vectors for {len(texts)} texts."
            )
        vectors: list[list[float]] = []
        for vector in data:
            vector = _to_py(vector)
            if not isinstance(vector, list) or len(vector) != EMBEDDING_DIMENSIONS:
                raise VectorIndexError(
                    f"Workers AI {self._model} returned a vector of "
                    f"{len(vector) if isinstance(vector, list) else 'non-list'} dims; "
                    f"expected {EMBEDDING_DIMENSIONS}."
                )
            try:
                vectors.append([float(x) for x in vector])
            except (TypeError, ValueError) as exc:
                raise VectorIndexError(
                    f"Workers AI {self._model} returned non-numeric vector elements."
                ) from exc
        return vectors


class OpenAiCompatibleEmbeddingProvider:
    """Embeddings via any OpenAI-compatible /embeddings endpoint.

    Implemented but NOT wired into entry.py: there is no configured
    embedding endpoint yet (the configured review gateway offers no embeddings model today).
    Wire it only once a real endpoint exists to test against.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        poster: HttpJsonPoster,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key
        self._poster = poster
        self._timeout_seconds = timeout_seconds

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        status, body = await self._poster.post_json(
            f"{self._base_url}/embeddings",
            {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
            {"model": self._model, "input": texts},
            self._timeout_seconds,
        )
        if status != 200:
            raise VectorIndexError(
                f"Embedding endpoint returned HTTP {status}: {str(body)[:200]}"
            )
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list) or len(data) != len(texts):
            raise VectorIndexError(
                f"Embedding endpoint returned {len(data) if isinstance(data, list) else 'no'} "
                f"vectors for {len(texts)} texts."
            )
        vectors: list[list[float]] = []
        for item in data:
            embedding = item.get("embedding") if isinstance(item, dict) else None
            if not isinstance(embedding, list):
                raise VectorIndexError("Embedding endpoint returned a vector without values.")
            vectors.append([float(x) for x in embedding])
        return vectors


# --- Vector index --------------------------------------------------------


@dataclass(frozen=True)
class VectorMatch:
    """One Vectorize query hit: page id, cosine score, stored metadata."""

    page_id: str
    score: float
    metadata: dict[str, Any]


@dataclass(frozen=True)
class VectorRecord:
    """One stored vector as returned by get_by_ids (values optional)."""

    page_id: str
    metadata: dict[str, Any]
    values: list[float] | None = None


@dataclass(frozen=True)
class VectorPageInput:
    """One page to index: id, display metadata, and the text to embed."""

    page_id: str
    title: str
    revision: int
    page_kind: str
    text: str


class VectorIndex(Protocol):
    """One vector per page, with read access enforced by the caller.

    Metadata carries only {title, revision, page_kind} — no ACL and no
    content. Readability is always filtered in code from D1 (the source
    of truth), exactly like the FTS5 path.
    """

    async def index_page(self, page: VectorPageInput) -> None: ...

    async def index_pages(self, pages: list[VectorPageInput]) -> list[str]:
        """Batch-index pages; returns the page_ids that failed."""
        ...

    async def query_text(self, text: str, top_k: int = VECTOR_TOP_K) -> list[VectorMatch]: ...

    async def get_by_ids(self, page_ids: list[str]) -> list[VectorRecord]: ...

    async def delete_by_ids(self, page_ids: list[str]) -> None: ...

    async def describe(self) -> dict[str, Any]: ...


def _metadata_for(page: VectorPageInput) -> dict[str, Any]:
    return {"title": page.title, "revision": page.revision, "page_kind": page.page_kind}


class CloudflareVectorIndex:
    """VectorIndex over the Vectorize binding + an EmbeddingProvider."""

    def __init__(self, provider: EmbeddingProvider, binding: Any) -> None:
        self._provider = provider
        self._binding = binding

    async def index_page(self, page: VectorPageInput) -> None:
        failed = await self.index_pages([page])
        if failed:
            raise VectorIndexError(f"Failed to index page {page.page_id!r}.")

    async def index_pages(self, pages: list[VectorPageInput]) -> list[str]:
        failed: list[str] = []
        for start in range(0, len(pages), MAX_EMBED_TEXTS_PER_CALL):
            chunk = pages[start : start + MAX_EMBED_TEXTS_PER_CALL]
            try:
                vectors = await self._provider.embed([p.text for p in chunk])
                if len(vectors) != len(chunk):
                    raise VectorIndexError(
                        f"Provider returned {len(vectors)} vectors for {len(chunk)} pages."
                    )
                await self._binding.upsert(
                    [
                        {
                            "id": p.page_id,
                            "values": vectors[i],
                            "metadata": _metadata_for(p),
                        }
                        for i, p in enumerate(chunk)
                    ]
                )
            except Exception as exc:  # noqa: BLE001 - one bad chunk must not stop the rest
                logger.warning("Vector index batch failed for %d pages: %s", len(chunk), exc)
                failed.extend(p.page_id for p in chunk)
        return failed

    async def query_text(self, text: str, top_k: int = VECTOR_TOP_K) -> list[VectorMatch]:
        vectors = await self._provider.embed([text])
        if not vectors:
            raise VectorIndexError("Embedding provider returned no vector for the query.")
        result = await self._binding.query(
            vectors[0],
            {"topK": top_k, "returnMetadata": "all", "returnValues": False},
        )
        converted = _to_py(result)
        if isinstance(converted, dict):
            matches = converted.get("matches") or []
        else:
            matches = _to_py(getattr(converted, "matches", None)) or []
        out: list[VectorMatch] = []
        for match in matches:
            match = _to_py(match)
            if isinstance(match, dict):
                metadata = _to_py(match.get("metadata")) or {}
                out.append(
                    VectorMatch(
                        page_id=str(match.get("id") or ""),
                        score=float(match.get("score") or 0.0),
                        metadata=metadata if isinstance(metadata, dict) else {},
                    )
                )
        return out

    async def get_by_ids(self, page_ids: list[str]) -> list[VectorRecord]:
        records: list[VectorRecord] = []
        for start in range(0, len(page_ids), MAX_GET_BY_IDS):
            chunk = page_ids[start : start + MAX_GET_BY_IDS]
            result = await self._binding.getByIds(chunk)
            converted = _to_py(result)
            items = converted.get("vectors", []) if isinstance(converted, dict) else (converted or [])
            for item in items:
                item = _to_py(item)
                if not isinstance(item, dict):
                    continue
                metadata = _to_py(item.get("metadata")) or {}
                values = _to_py(item.get("values"))
                records.append(
                    VectorRecord(
                        page_id=str(item.get("id") or ""),
                        metadata=metadata if isinstance(metadata, dict) else {},
                        values=[float(x) for x in values] if isinstance(values, list) else None,
                    )
                )
        return records

    async def delete_by_ids(self, page_ids: list[str]) -> None:
        if not page_ids:
            return
        for start in range(0, len(page_ids), MAX_EMBED_TEXTS_PER_CALL):
            await self._binding.deleteByIds(page_ids[start : start + MAX_EMBED_TEXTS_PER_CALL])

    async def describe(self) -> dict[str, Any]:
        return {"enabled": True, "model": EMBEDDING_MODEL, "dimensions": EMBEDDING_DIMENSIONS}


class NullVectorIndex:
    """VectorIndex for local dev and for deployments without the bindings.

    Every call is a no-op; query_text returns no matches, so callers
    degrade to pure FTS5 exactly as before.
    """

    async def index_page(self, page: VectorPageInput) -> None:
        return None

    async def index_pages(self, pages: list[VectorPageInput]) -> list[str]:
        return []

    async def query_text(self, text: str, top_k: int = VECTOR_TOP_K) -> list[VectorMatch]:
        return []

    async def get_by_ids(self, page_ids: list[str]) -> list[VectorRecord]:
        return []

    async def delete_by_ids(self, page_ids: list[str]) -> None:
        return None

    async def describe(self) -> dict[str, Any]:
        return {"enabled": False}
