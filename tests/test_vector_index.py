"""Unit tests for the hybrid retrieval module (wiki.vector_index).

Covers: query routing, RRF merge, embedding-text construction, the
Workers AI provider (both JsProxy and plain-dict results), the
OpenAI-compatible provider, the Cloudflare Vectorize wrapper, and the
null index.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.test_contract import make_valid_pdf_install_page
from wiki.vector_index import (
    COSINE_FLOOR,
    EMBEDDING_DIMENSIONS,
    VECTOR_TOP_K,
    CloudflareVectorIndex,
    NullVectorIndex,
    OpenAiCompatibleEmbeddingProvider,
    VectorIndexError,
    VectorMatch,
    VectorPageInput,
    VectorRecord,
    WorkersAiEmbeddingProvider,
    build_page_embedding_text,
    classify_query,
    rrf_merge,
)

# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query",
    [
        "CVE-2026-12345",
        "7.4.33",
        "v2.580.3",
        "docker.io/library/nginx",
        '"登录失败"',
        "dnf",
        "epel-release",
        "rocky-linux-9",
        "deadbeef1234",
    ],
)
def test_classify_query_exact(query: str) -> None:
    assert classify_query(query) == "exact"


@pytest.mark.parametrize(
    "query",
    [
        "为什么服务起不来",
        "部署的时候超时怎么办",
        "如何排查网络不通的问题",
        "安装仓库的时候一直提示超时是什么原因",
    ],
)
def test_classify_query_semantic(query: str) -> None:
    assert classify_query(query) == "semantic"


@pytest.mark.parametrize("query", ["登录失败", "网络超时", "安装 EPEL", "服务起不来"])
def test_classify_query_both(query: str) -> None:
    assert classify_query(query) == "both"


def test_rrf_merge_ranks_shared_hits_first() -> None:
    merged = rrf_merge([["a", "b"], ["b", "c"]])
    assert [page_id for page_id, _ in merged] == ["b", "a", "c"]
    assert merged[0][1] > merged[1][1] > merged[2][1]


def test_rrf_merge_empty() -> None:
    assert rrf_merge([[], []]) == []


# ---------------------------------------------------------------------------
# Embedding text
# ---------------------------------------------------------------------------


def test_build_page_embedding_text_keeps_head_fields() -> None:
    page = make_valid_pdf_install_page()
    page["symptoms"] = ["安装后仓库元数据校验失败。[^src-pdf-p7]"]
    text = build_page_embedding_text(page)
    assert "Install EPEL Repository on Rocky Linux 9" in text
    assert "Install epel-release via dnf" in text
    assert "安装后仓库元数据校验失败" in text
    assert "epel" in text


def test_build_page_embedding_text_truncates_long_body() -> None:
    page = make_valid_pdf_install_page()
    page["text_blocks"] = [
        {
            "id": "blk-long",
            "position": 1,
            "role": "正文",
            "text": "长正文" * 5000,
            "source_ids": ["src-pdf-p7"],
        }
    ]
    assert len(build_page_embedding_text(page)) <= 6000


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


class _JsProxyResult:
    """Minimal Pyodide JsProxy stand-in: only to_py() exists."""

    def __init__(self, data: Any) -> None:
        self._data = data

    def to_py(self) -> Any:
        return self._data


class _FakeAiBinding:
    def __init__(self, result: Any) -> None:
        self._result = result
        self.run_calls: list[tuple[str, dict[str, Any]]] = []

    async def run(self, model: str, inputs: dict[str, Any]) -> Any:
        self.run_calls.append((model, inputs))
        return self._result


def _unit_vectors(count: int) -> list[list[float]]:
    return [[1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1) for _ in range(count)]


@pytest.mark.asyncio
async def test_workers_ai_provider_dict_result() -> None:
    binding = _FakeAiBinding({"data": _unit_vectors(2)})
    provider = WorkersAiEmbeddingProvider(binding)
    vectors = await provider.embed(["a", "b"])
    assert len(vectors) == 2
    assert len(vectors[0]) == EMBEDDING_DIMENSIONS
    assert binding.run_calls[0][0] == "@cf/baai/bge-m3"
    assert binding.run_calls[0][1] == {"text": ["a", "b"]}


@pytest.mark.asyncio
async def test_workers_ai_provider_jsproxy_result() -> None:
    binding = _FakeAiBinding(_JsProxyResult({"data": _unit_vectors(1)}))
    provider = WorkersAiEmbeddingProvider(binding)
    assert len(await provider.embed(["a"])) == 1


@pytest.mark.asyncio
async def test_workers_ai_provider_rejects_wrong_dimensions() -> None:
    binding = _FakeAiBinding({"data": [[0.1, 0.2]]})
    provider = WorkersAiEmbeddingProvider(binding)
    with pytest.raises(VectorIndexError, match="dims"):
        await provider.embed(["a"])


@pytest.mark.asyncio
async def test_workers_ai_provider_empty_input() -> None:
    binding = _FakeAiBinding({"data": []})
    assert await WorkersAiEmbeddingProvider(binding).embed([]) == []
    assert binding.run_calls == []


class _ScriptedPoster:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self._status = status
        self._body = body
        self.calls: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    async def post_json(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout_seconds: float
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append((url, headers, payload))
        return self._status, self._body


@pytest.mark.asyncio
async def test_openai_compatible_provider_parses_embeddings() -> None:
    poster = _ScriptedPoster(
        200, {"data": [{"embedding": [0.5, 0.5]}, {"embedding": [0.0, 1.0]}]}
    )
    provider = OpenAiCompatibleEmbeddingProvider(
        "https://gateway.example/v1", "text-embedding-3-small", "secret", poster
    )
    vectors = await provider.embed(["a", "b"])
    assert vectors == [[0.5, 0.5], [0.0, 1.0]]
    url, headers, payload = poster.calls[0]
    assert url == "https://gateway.example/v1/embeddings"
    assert headers["Authorization"] == "Bearer secret"
    assert payload == {"model": "text-embedding-3-small", "input": ["a", "b"]}


@pytest.mark.asyncio
async def test_openai_compatible_provider_rejects_non_200() -> None:
    poster = _ScriptedPoster(401, {"error": "bad key"})
    provider = OpenAiCompatibleEmbeddingProvider(
        "https://gateway.example/v1", "m", "secret", poster
    )
    with pytest.raises(VectorIndexError, match="401"):
        await provider.embed(["a"])


# ---------------------------------------------------------------------------
# Vectorize wrapper
# ---------------------------------------------------------------------------


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class _FakeVectorize:
    """In-memory Vectorize binding: real cosine ranking, call recording."""

    def __init__(self) -> None:
        self.vectors: dict[str, tuple[list[float], dict[str, Any]]] = {}
        self.upsert_calls: list[list[dict[str, Any]]] = []
        self.delete_calls: list[list[str]] = []

    async def upsert(self, items: list[dict[str, Any]]) -> None:
        self.upsert_calls.append(list(items))
        for item in items:
            self.vectors[item["id"]] = (list(item["values"]), dict(item["metadata"]))

    async def query(self, values: list[float], options: dict[str, Any]) -> dict[str, Any]:
        scored = sorted(
            ((_cosine(values, vec), pid, meta) for pid, (vec, meta) in self.vectors.items()),
            key=lambda item: (-item[0], item[1]),
        )
        top_k = int(options.get("topK", VECTOR_TOP_K))
        return {
            "matches": [
                {"id": pid, "score": score, "metadata": meta}
                for score, pid, meta in scored[:top_k]
            ]
        }

    async def getByIds(self, ids: list[str]) -> list[dict[str, Any]]:
        return [
            {"id": pid, "values": vec, "metadata": meta}
            for pid, (vec, meta) in self.vectors.items()
            if pid in ids
        ]

    async def deleteByIds(self, ids: list[str]) -> None:
        self.delete_calls.append(list(ids))
        for pid in ids:
            self.vectors.pop(pid, None)


class _ScriptedProvider:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        # Deterministic unit vectors along distinct axes per text index.
        vectors: list[list[float]] = []
        for i in range(len(texts)):
            vector = [0.0] * EMBEDDING_DIMENSIONS
            vector[i % EMBEDDING_DIMENSIONS] = 1.0
            vectors.append(vector)
        return vectors


def _page_input(page_id: str, revision: int = 1) -> VectorPageInput:
    return VectorPageInput(
        page_id=page_id, title=f"Title {page_id}", revision=revision, page_kind="安装", text=f"text {page_id}"
    )


@pytest.mark.asyncio
async def test_cloudflare_index_batches_embeds_and_upserts() -> None:
    provider = _ScriptedProvider()
    binding = _FakeVectorize()
    index = CloudflareVectorIndex(provider, binding)
    pages = [_page_input(f"p{i:03d}") for i in range(250)]
    failed = await index.index_pages(pages)
    assert failed == []
    assert len(provider.calls) == 3  # 100 + 100 + 50
    assert sum(len(call) for call in provider.calls) == 250
    assert len(binding.vectors) == 250
    assert binding.vectors["p000"][1] == {"title": "Title p000", "revision": 1, "page_kind": "安装"}


@pytest.mark.asyncio
async def test_cloudflare_index_query_ranks_by_cosine() -> None:
    provider = _ScriptedProvider()
    binding = _FakeVectorize()
    index = CloudflareVectorIndex(provider, binding)
    await index.index_pages([_page_input("p-a"), _page_input("p-b")])
    # Query vector equals p-a's stored vector (axis 0).
    matches = await index.query_text("anything")
    assert matches[0].page_id == "p-a"
    assert matches[0].score == pytest.approx(1.0)
    assert matches[0].metadata["revision"] == 1
    assert isinstance(matches[0], VectorMatch)


@pytest.mark.asyncio
async def test_cloudflare_index_get_and_delete_by_ids() -> None:
    index = CloudflareVectorIndex(_ScriptedProvider(), _FakeVectorize())
    await index.index_pages([_page_input("p-a"), _page_input("p-b")])
    records = await index.get_by_ids(["p-a", "p-missing"])
    assert [r.page_id for r in records] == ["p-a"]
    assert isinstance(records[0], VectorRecord)
    await index.delete_by_ids(["p-a"])
    assert [r.page_id for r in await index.get_by_ids(["p-a", "p-b"])] == ["p-b"]


@pytest.mark.asyncio
async def test_cloudflare_index_batch_failure_is_isolated() -> None:
    class _FailingProvider:
        async def embed(self, texts: list[str]) -> list[list[float]]:
            raise RuntimeError("AI down")

    index = CloudflareVectorIndex(_FailingProvider(), _FakeVectorize())
    failed = await index.index_pages([_page_input("p-a"), _page_input("p-b")])
    assert failed == ["p-a", "p-b"]
    with pytest.raises(VectorIndexError):
        await index.index_page(_page_input("p-a"))


@pytest.mark.asyncio
async def test_null_index_is_a_noop() -> None:
    index = NullVectorIndex()
    await index.index_page(_page_input("p-a"))
    assert await index.index_pages([_page_input("p-a")]) == []
    assert await index.query_text("anything") == []
    assert await index.get_by_ids(["p-a"]) == []
    await index.delete_by_ids(["p-a"])
    assert (await index.describe())["enabled"] is False
    assert COSINE_FLOOR == 0.5
