"""Hybrid search tests: routing, RRF merge, access filtering, write path, backfill.

The vector channel is a scripted fake index returning canned cosine
scores, so every assertion is about the wiring — routing, merging,
read filtering, and the submit/delete/backfill hooks — not about real
embedding quality.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_contract import make_valid_pdf_install_page
from tests.test_submission_pipeline import ScriptedHttpPoster, _approved_openai_body
from wiki.auth import ANONYMOUS_PRINCIPAL, AccessRule, Action, Principal
from wiki.maintenance import backfill_vector_index, inspect_wiki_health
from wiki.review import OpenAiContentReviewer
from wiki.search_graph import find_similar_wiki_pages, search_wiki_pages
from wiki.storage import SqliteQueryStore, SqliteWikiStorage
from wiki.submission import delete_wiki_page, submit_wiki_version
from wiki.vector_index import VectorMatch, VectorPageInput, VectorRecord

_WRITER = Principal(
    actor_id="agent-writer-1",
    authenticated=True,
    roles=frozenset({"writer"}),
    provider="static-token",
    claims={},
)

_BG_AGENT = Principal(
    actor_id="agent-bg-1",
    authenticated=True,
    roles=frozenset({"background"}),
    provider="static-token",
    claims={},
)


class _ScriptedVectorIndex:
    """VectorIndex returning canned matches per query text; records calls."""

    def __init__(self, matches_by_query: dict[str, list[VectorMatch]] | None = None) -> None:
        self.matches_by_query = matches_by_query or {}
        self.query_calls: list[str] = []
        self.indexed: dict[str, VectorPageInput] = {}
        self.deleted: list[str] = []

    async def index_page(self, page: VectorPageInput) -> None:
        self.indexed[page.page_id] = page

    async def index_pages(self, pages: list[VectorPageInput]) -> list[str]:
        for page in pages:
            self.indexed[page.page_id] = page
        return []

    async def query_text(self, text: str, top_k: int = 20) -> list[VectorMatch]:
        self.query_calls.append(text)
        return list(self.matches_by_query.get(text, []))

    async def get_by_ids(self, page_ids: list[str]) -> list[VectorRecord]:
        return [
            VectorRecord(
                page_id=page_id,
                metadata={
                    "title": page.title,
                    "revision": page.revision,
                    "page_kind": page.page_kind,
                },
            )
            for page_id, page in self.indexed.items()
            if page_id in page_ids
        ]

    async def delete_by_ids(self, page_ids: list[str]) -> None:
        self.deleted.extend(page_ids)
        for page_id in page_ids:
            self.indexed.pop(page_id, None)

    async def describe(self) -> dict[str, Any]:
        return {"enabled": True}


def _make_page(page_id: str, title: str, summary: str, tags: list[str]) -> dict[str, Any]:
    page = make_valid_pdf_install_page()
    page["page_id"] = page_id
    page["title"] = title
    page["summary"] = summary
    page["tags"] = tags
    return page


async def _save(
    storage: SqliteWikiStorage, page: dict[str, Any], read_restricted: bool = False
) -> None:
    await storage.save_version(page, None, read_restricted, frozenset(), "2026-12-05T00:00:00Z")


def _stores() -> tuple[SqliteWikiStorage, SqliteQueryStore]:
    storage = SqliteWikiStorage.in_memory()
    return storage, SqliteQueryStore(storage.connection)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_exact_route_never_touches_vector() -> None:
    storage, query_store = _stores()
    await _save(storage, _make_page("page-epel", "Install EPEL Repository on Rocky Linux 9", "Install epel-release via dnf.", ["epel", "dnf"]))
    index = _ScriptedVectorIndex()
    result = await search_wiki_pages(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "dnf", 10, vector_index=index
    )
    assert index.query_calls == []
    assert [r["page_id"] for r in result["results"]] == ["page-epel"]
    assert result["results"][0]["matched_fields"] != ["semantic"]


@pytest.mark.asyncio
async def test_search_semantic_route_surfaces_vector_only_match() -> None:
    storage, query_store = _stores()
    await _save(
        storage,
        _make_page(
            "page-service",
            "服务启动失败排查",
            "服务启动后立即停止，日志显示端口被占用。",
            ["service"],
        ),
    )
    index = _ScriptedVectorIndex(
        {"为什么服务起不来": [VectorMatch("page-service", 0.87, {"title": "服务启动失败排查"})]}
    )
    result = await search_wiki_pages(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "为什么服务起不来", 10, vector_index=index
    )
    assert index.query_calls == ["为什么服务起不来"]
    assert [r["page_id"] for r in result["results"]] == ["page-service"]
    assert result["results"][0]["matched_fields"] == ["semantic"]
    assert result["results"][0]["score"] == pytest.approx(0.87)


@pytest.mark.asyncio
async def test_search_semantic_route_falls_back_to_fts_when_vector_empty() -> None:
    storage, query_store = _stores()
    await _save(storage, _make_page("page-epel", "Install EPEL Repository on Rocky Linux 9", "Install epel-release via dnf.", ["epel", "dnf"]))
    index = _ScriptedVectorIndex({"为什么安装失败": []})
    result = await search_wiki_pages(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "为什么安装失败", 10, vector_index=index
    )
    # The vector channel is empty, so the FTS fallback runs: "安装" matches
    # the page's search phrase, and the hit is a plain FTS hit.
    assert [r["page_id"] for r in result["results"]] == ["page-epel"]
    assert "semantic" not in result["results"][0]["matched_fields"]


@pytest.mark.asyncio
async def test_search_both_route_merges_fts_and_vector() -> None:
    storage, query_store = _stores()
    await _save(
        storage,
        _make_page("page-login", "登录失败排查", "登录时提示密码错误。", ["login"]),
    )
    await _save(
        storage,
        _make_page("page-token", "Token 失效后重新认证", "认证令牌过期，重新获取令牌。", ["auth"]),
    )
    index = _ScriptedVectorIndex(
        {"登录失败": [VectorMatch("page-token", 0.85, {"title": "Token 失效后重新认证"})]}
    )
    result = await search_wiki_pages(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "登录失败", 10, vector_index=index
    )
    by_id = {r["page_id"]: r for r in result["results"]}
    assert set(by_id) == {"page-login", "page-token"}
    assert "semantic" in by_id["page-token"]["matched_fields"]
    assert "semantic" not in by_id["page-login"]["matched_fields"]


@pytest.mark.asyncio
async def test_search_vector_failure_degrades_to_fts() -> None:
    storage, query_store = _stores()
    await _save(storage, _make_page("page-epel", "Install EPEL Repository on Rocky Linux 9", "Install epel-release via dnf.", ["epel", "dnf"]))

    class _BrokenIndex(_ScriptedVectorIndex):
        async def query_text(self, text: str, top_k: int = 20) -> list[VectorMatch]:
            raise RuntimeError("Vectorize down")

    index = _BrokenIndex()
    result = await search_wiki_pages(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "登录失败", 10, vector_index=index
    )
    # FTS finds nothing for "登录失败" either, but the call must not raise.
    assert result["count"] == 0
    result = await search_wiki_pages(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "dnf", 10, vector_index=index
    )
    assert [r["page_id"] for r in result["results"]] == ["page-epel"]


@pytest.mark.asyncio
async def test_search_vector_match_hides_read_restricted_page() -> None:
    storage, query_store = _stores()
    await _save(
        storage,
        _make_page("page-public", "服务启动失败排查", "服务启动后立即停止。", ["service"]),
    )
    await _save(
        storage,
        _make_page("page-secret", "内部服务启动排查", "内部服务启动后立即停止。", ["service"]),
        read_restricted=True,
    )
    index = _ScriptedVectorIndex(
        {
            "为什么服务起不来": [
                VectorMatch("page-secret", 0.95, {}),
                VectorMatch("page-public", 0.87, {}),
            ]
        }
    )
    result = await search_wiki_pages(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "为什么服务起不来", 10, vector_index=index
    )
    assert [r["page_id"] for r in result["results"]] == ["page-public"]


# ---------------------------------------------------------------------------
# find_similar
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_find_similar_surfaces_vector_only_match() -> None:
    storage, query_store = _stores()
    await _save(
        storage,
        _make_page(
            "page-service",
            "服务启动失败排查",
            "服务启动后立即停止，日志显示端口被占用。",
            ["service"],
        ),
    )
    index = _ScriptedVectorIndex(
        {
            "应用起不来\n一运行就闪退\n应用闪退": [
                VectorMatch("page-service", 0.82, {"title": "服务启动失败排查"})
            ]
        }
    )
    result = await find_similar_wiki_pages(
        storage,
        query_store,
        ANONYMOUS_PRINCIPAL,
        None,
        "应用起不来",
        ["一运行就闪退"],
        ["应用闪退"],
        ["app"],
        10,
        vector_index=index,
    )
    assert [p["page_id"] for p in result["similar_pages"]] == ["page-service"]
    assert result["similar_pages"][0]["score"] == pytest.approx(5.0 * (0.82 - 0.6))
    assert any("Semantic similarity: 0.82" in r for r in result["similar_pages"][0]["reasons"])


@pytest.mark.asyncio
async def test_find_similar_boosts_both_channel_match() -> None:
    storage, query_store = _stores()
    await _save(
        storage,
        _make_page(
            "page-service",
            "服务启动失败排查",
            "服务启动后立即停止，日志显示端口被占用。",
            ["service"],
        ),
    )
    index = _ScriptedVectorIndex(
        {"应用起不来\n一运行就闪退\n应用闪退": [VectorMatch("page-service", 0.9, {})]}
    )
    with_vector = await find_similar_wiki_pages(
        storage,
        query_store,
        ANONYMOUS_PRINCIPAL,
        None,
        "应用起不来",
        ["一运行就闪退"],
        ["应用闪退"],
        ["service"],
        10,
        vector_index=index,
    )
    without_vector = await find_similar_wiki_pages(
        storage,
        query_store,
        ANONYMOUS_PRINCIPAL,
        None,
        "应用起不来",
        ["一运行就闪退"],
        ["应用闪退"],
        ["service"],
        10,
    )
    assert with_vector["similar_pages"][0]["score"] > without_vector["similar_pages"][0]["score"]
    assert with_vector["similar_pages"][0]["score"] == pytest.approx(2.0 + 5.0 * (0.9 - 0.6))


# ---------------------------------------------------------------------------
# Write path: submit indexes, delete removes
# ---------------------------------------------------------------------------


async def _allow_create_and_delete(storage: SqliteWikiStorage) -> None:
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="writer-create",
            effect="allow",
            actions=frozenset({Action.CREATE}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({"agent-writer-1"}),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=True,
        ),
        "2026-12-05T00:00:00Z",
    )
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="bg-delete",
            effect="allow",
            actions=frozenset({Action.DELETE}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({"agent-bg-1"}),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=True,
        ),
        "2026-12-05T00:00:00Z",
    )


@pytest.mark.asyncio
async def test_submit_indexes_vector_and_delete_removes_it() -> None:
    storage, _ = _stores()
    await _allow_create_and_delete(storage)
    poster = ScriptedHttpPoster([_approved_openai_body("Looks good.")])
    reviewer = OpenAiContentReviewer(
        base_url="https://llm.example.com/v1",
        model="free-power",
        api_key="test-key",
        poster=poster,
        max_retries=1,
        timeout_seconds=10.0,
    )
    index = _ScriptedVectorIndex()
    page = make_valid_pdf_install_page()
    result = await submit_wiki_version(
        storage=storage,
        reviewer=reviewer,
        principal=_WRITER,
        source_ip=None,
        page=page,
        base_revision=None,
        requested_read_restricted=None,
        vector_index=index,
    )
    assert result.ok is True
    assert "page-epel-install" in index.indexed
    assert index.indexed["page-epel-install"].revision == 1

    deleted = await delete_wiki_page(
        storage, _BG_AGENT, None, "page-epel-install", vector_index=index
    )
    assert deleted.ok is True
    assert index.deleted == ["page-epel-install"]


@pytest.mark.asyncio
async def test_submit_succeeds_when_vector_indexing_fails() -> None:
    storage, _ = _stores()
    await _allow_create_and_delete(storage)
    poster = ScriptedHttpPoster([_approved_openai_body("Looks good.")])
    reviewer = OpenAiContentReviewer(
        base_url="https://llm.example.com/v1",
        model="free-power",
        api_key="test-key",
        poster=poster,
        max_retries=1,
        timeout_seconds=10.0,
    )

    class _BrokenIndex(_ScriptedVectorIndex):
        async def index_page(self, page: VectorPageInput) -> None:
            raise RuntimeError("Vectorize down")

    result = await submit_wiki_version(
        storage=storage,
        reviewer=reviewer,
        principal=_WRITER,
        source_ip=None,
        page=make_valid_pdf_install_page(),
        base_revision=None,
        requested_read_restricted=None,
        vector_index=_BrokenIndex(),
    )
    assert result.ok is True


# ---------------------------------------------------------------------------
# Backfill + health coverage
# ---------------------------------------------------------------------------


_ADMIN = Principal(
    actor_id="admin-1",
    authenticated=True,
    roles=frozenset({"admin"}),
    provider="static-token",
    claims={},
)


@pytest.mark.asyncio
async def test_backfill_indexes_all_active_pages() -> None:
    storage, query_store = _stores()
    await _save(storage, _make_page("page-a", "Title A", "Summary A.", ["a"]))
    await _save(storage, _make_page("page-b", "Title B", "Summary B.", ["b"]))
    index = _ScriptedVectorIndex()
    result = await backfill_vector_index(
        storage, query_store, index, _ADMIN, None, limit=100
    )
    assert result == {"ok": True, "status": "backfilled", "scanned": 2, "indexed": 2, "failed": []}
    assert set(index.indexed) == {"page-a", "page-b"}


@pytest.mark.asyncio
async def test_backfill_requires_authentication() -> None:
    storage, query_store = _stores()
    index = _ScriptedVectorIndex()
    result = await backfill_vector_index(
        storage, query_store, index, ANONYMOUS_PRINCIPAL, None
    )
    assert result["ok"] is False
    assert result["status"] == "unauthenticated"


@pytest.mark.asyncio
async def test_backfill_requires_admin_role() -> None:
    storage, query_store = _stores()
    index = _ScriptedVectorIndex()
    result = await backfill_vector_index(storage, query_store, index, _WRITER, None)
    assert result["ok"] is False
    assert result["status"] == "forbidden"


@pytest.mark.asyncio
async def test_health_scan_repairs_missing_vector() -> None:
    storage, query_store = _stores()
    await _save(storage, _make_page("page-a", "Title A", "Summary A.", ["a"]))
    await _save(storage, _make_page("page-b", "Title B", "Summary B.", ["b"]))
    index = _ScriptedVectorIndex()
    await index.index_page(
        VectorPageInput(page_id="page-a", title="Title A", revision=1, page_kind="安装", text="x")
    )
    report = await inspect_wiki_health(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, None, vector_index=index
    )
    assert report["vector_coverage"] == {
        "enabled": True,
        "scanned": 2,
        "indexed": 1,
        "repaired": 1,
        "failed": [],
    }
    assert set(index.indexed) == {"page-a", "page-b"}


@pytest.mark.asyncio
async def test_health_scan_without_vector_reports_disabled() -> None:
    storage, query_store = _stores()
    await _save(storage, _make_page("page-a", "Title A", "Summary A.", ["a"]))
    report = await inspect_wiki_health(storage, query_store, ANONYMOUS_PRINCIPAL, None, None)
    assert report["vector_coverage"] == {"enabled": False}
