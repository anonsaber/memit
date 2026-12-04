"""Regression tests for the 2026-12-05 performance pass.

Covers: access-rule caching, single-query page state, multi-row D1 batch
inserts, payload-free similarity/tag summaries, and the reviewer diff payload.
"""

from __future__ import annotations

import copy
import json
import sqlite3
from typing import Any

import pytest

from tests.test_contract import make_valid_pdf_install_page
from wiki.auth import ANONYMOUS_PRINCIPAL, AccessRule, Action, Principal
from wiki.review import OpenAiContentReviewer, build_previous_version_diff
from wiki.search_graph import find_similar_wiki_pages, list_wiki_tags
from wiki.storage import D1WikiStorage, SqliteQueryStore, SqliteWikiStorage

_WRITER = Principal(
    actor_id="agent-writer-1",
    authenticated=True,
    roles=frozenset({"writer"}),
    provider="static-token",
    claims={},
)


# ---------------------------------------------------------------------------
# Minimal D1 double backed by a real in-memory SQLite database (D1 is SQLite).
# ---------------------------------------------------------------------------


class _FakeD1Result:
    def __init__(self, changes: int) -> None:
        self.meta = {"changes": changes}


class _FakeD1Statement:
    def __init__(self, conn: sqlite3.Connection, sql: str) -> None:
        self._conn = conn
        self._sql = sql
        self._params: tuple[Any, ...] = ()

    def bind(self, *args: Any) -> _FakeD1Statement:
        self._params = args
        return self

    async def run(self) -> _FakeD1Result:
        cursor = self._conn.execute(self._sql, self._params)
        self._conn.commit()
        return _FakeD1Result(cursor.rowcount)

    async def all(self) -> dict[str, Any]:
        cursor = self._conn.execute(self._sql, self._params)
        columns = [d[0] for d in cursor.description or []]
        return {"results": [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]}

    async def first(self) -> dict[str, Any] | None:
        cursor = self._conn.execute(self._sql, self._params)
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [d[0] for d in cursor.description or []]
        return dict(zip(columns, row, strict=True))


class _FakeD1:
    """D1 binding surface (prepare/bind/run/all/first/batch) over sqlite3."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self.batch_calls: list[list[_FakeD1Statement]] = []

    def prepare(self, sql: str) -> _FakeD1Statement:
        return _FakeD1Statement(self._conn, sql)

    async def batch(self, statements: list[_FakeD1Statement]) -> None:
        self.batch_calls.append(list(statements))
        for statement in statements:
            await statement.run()


def _make_d1_storage() -> tuple[D1WikiStorage, _FakeD1]:
    sqlite_storage = SqliteWikiStorage.in_memory()
    fake = _FakeD1(sqlite_storage.connection)
    return D1WikiStorage(fake), fake


def _rule(rule_id: str) -> AccessRule:
    return AccessRule(
        rule_id=rule_id,
        effect="allow",
        actions=frozenset({Action.READ}),
        actor_ids=frozenset(),
        roles=frozenset(),
        page_ids=frozenset(),
        categories=frozenset(),
        tags=frozenset(),
        cidrs=(),
        require_authenticated=False,
    )


# ---------------------------------------------------------------------------
# Access-rule cache
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rules_cache_serves_repeated_reads_and_invalidates_on_write() -> None:
    storage = SqliteWikiStorage.in_memory()
    await storage.upsert_access_rule(_rule("r1"), "2026-12-05T00:00:00Z")
    first = await storage.list_access_rules()
    second = await storage.list_access_rules()
    assert first is second  # cached tuple, no second query
    assert [r.rule_id for r in first] == ["r1"]

    await storage.upsert_access_rule(_rule("r2"), "2026-12-05T00:00:01Z")
    third = await storage.list_access_rules()
    assert third is not first  # write invalidated the cache
    assert [r.rule_id for r in third] == ["r1", "r2"]

    await storage.delete_access_rule("r2")
    fourth = await storage.list_access_rules()
    assert [r.rule_id for r in fourth] == ["r1"]


@pytest.mark.asyncio
async def test_rules_cache_expires_after_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    import wiki.storage.sqlite_store as sqlite_store

    monkeypatch.setattr(sqlite_store, "RULES_CACHE_TTL_SECONDS", 0.0)
    storage = SqliteWikiStorage.in_memory()
    await storage.upsert_access_rule(_rule("r1"), "2026-12-05T00:00:00Z")
    first = await storage.list_access_rules()
    second = await storage.list_access_rules()
    assert first is not second  # TTL 0 forces a re-query every call
    assert [r.rule_id for r in second] == ["r1"]


# ---------------------------------------------------------------------------
# D1 single-query page state and multi-row batch inserts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_d1_get_page_state_round_trips_with_retired_blocks() -> None:
    storage, _ = _make_d1_storage()
    page = make_valid_pdf_install_page()
    await storage.save_version(page, None, False, frozenset(), "2026-12-05T00:00:00Z")

    updated = copy.deepcopy(page)
    updated["revision"] = 2
    updated["text_blocks"] = [
        {
            "id": "blk-new",
            "position": 1,
            "role": "摘要",
            "text": "Updated overview text. [^src-pdf-p7]",
            "source_ids": ["src-pdf-p7"],
        }
    ]
    updated["changed_blocks"] = ["blk-new"]
    state = await storage.save_version(
        updated, 1, False, frozenset({"blk-overview"}), "2026-12-05T00:01:00Z"
    )
    assert state.current_revision == 2
    assert state.retired_block_ids == frozenset({"blk-overview"})
    assert state.latest_payload["text_blocks"][0]["id"] == "blk-new"

    reloaded = await storage.get_page_state("page-epel-install")
    assert reloaded is not None
    assert reloaded.retired_block_ids == frozenset({"blk-overview"})
    assert reloaded.latest_payload["revision"] == 2
    assert reloaded.created_at == "2026-12-05T00:00:00Z"


@pytest.mark.asyncio
async def test_d1_save_version_batches_many_blocks_in_few_statements() -> None:
    storage, fake = _make_d1_storage()
    page = make_valid_pdf_install_page()
    page["text_blocks"] = [
        {
            "id": f"blk-{i:03d}",
            "position": i + 1,
            "role": "摘要",
            "text": f"Block {i} text. [^src-pdf-p7]",
            "source_ids": ["src-pdf-p7"],
        }
        for i in range(40)
    ]
    page["changed_blocks"] = [f"blk-{i:03d}" for i in range(40)]
    await storage.save_version(page, None, False, frozenset(), "2026-12-05T00:00:00Z")

    # One statement per block would be 40+ statements; multi-row inserts keep
    # the whole save to a handful (pages + revision + blocks + relations +
    # tags + sources + FTS bookkeeping).
    assert fake.batch_calls, "expected at least one batch call"
    assert len(fake.batch_calls[-1]) <= 12
    state = await storage.get_page_state("page-epel-install")
    assert state is not None
    assert len(state.latest_payload["text_blocks"]) == 40


# ---------------------------------------------------------------------------
# Payload-free summaries: similarity recall and tag counts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_find_similar_keeps_cjk_mid_token_recall_without_payloads() -> None:
    storage = SqliteWikiStorage.in_memory()
    query_store = SqliteQueryStore(storage.connection)
    page = make_valid_pdf_install_page()
    page["page_id"] = "page-timeout"
    page["title"] = "网络超时排查"
    page["symptoms"] = ["网络超时导致连接失败。[^src-pdf-p7]"]
    page["tags"] = ["network", "timeout"]
    await storage.save_version(page, None, False, frozenset(), "2026-12-05T00:00:00Z")

    # "超时" is only a mid-token bigram of the existing "网络超时" run; a
    # naive FTS prefix prefilter would miss this page.
    result = await find_similar_wiki_pages(
        storage,
        query_store,
        ANONYMOUS_PRINCIPAL,
        None,
        title="超时",
        symptoms=["超时"],
        search_phrases=[],
        tags=[],
        limit=5,
    )
    assert result["similar_count"] == 1
    assert result["similar_pages"][0]["page_id"] == "page-timeout"
    assert result["similar_pages"][0]["revision"] == 1


@pytest.mark.asyncio
async def test_list_wiki_tags_counts_from_summaries_and_hides_restricted() -> None:
    storage = SqliteWikiStorage.in_memory()
    query_store = SqliteQueryStore(storage.connection)

    public_page = make_valid_pdf_install_page()
    public_page["page_id"] = "page-public"
    public_page["tags"] = ["dns", "linux"]
    await storage.save_version(public_page, None, False, frozenset(), "2026-12-05T00:00:00Z")

    secret_page = make_valid_pdf_install_page()
    secret_page["page_id"] = "page-secret"
    secret_page["tags"] = ["dns", "secret"]
    await storage.save_version(secret_page, None, True, frozenset(), "2026-12-05T00:00:00Z")

    anon = await list_wiki_tags(storage, query_store, ANONYMOUS_PRINCIPAL, None, None, 10)
    assert {item["tag"]: item["page_count"] for item in anon["tags"]} == {
        "dns": 1,
        "linux": 1,
    }

    prefixed = await list_wiki_tags(storage, query_store, ANONYMOUS_PRINCIPAL, None, "lin", 10)
    assert [item["tag"] for item in prefixed["tags"]] == ["linux"]


# ---------------------------------------------------------------------------
# Reviewer diff payload
# ---------------------------------------------------------------------------


def test_previous_version_diff_sends_only_changes() -> None:
    previous = make_valid_pdf_install_page()
    current = copy.deepcopy(previous)
    current["summary"] = "New summary text."
    current["text_blocks"] = [
        {
            "id": "blk-overview",
            "position": 1,
            "role": "摘要",
            "text": "Reworded overview text.",
            "source_ids": ["src-pdf-p7"],
        }
    ]
    current["sources"] = [dict(previous["sources"][0]), dict(previous["sources"][1])]
    current["sources"][0]["locator"] = "page 8"

    diff = build_previous_version_diff(previous, current)
    assert diff is not None
    assert diff["summary"] == {"previous": previous["summary"]}
    assert diff["text_blocks"]["changed_block_ids"] == ["blk-overview"]
    assert diff["text_blocks"]["added_block_ids"] == []
    assert diff["text_blocks"]["removed_block_ids"] == []
    assert diff["sources"]["changed_source_ids"] == ["src-pdf-p7"]
    # Unchanged fields (title, claims, ...) are absent: the reviewer already
    # has them in the submission.
    assert "title" not in diff
    assert "claims" not in diff


def test_previous_version_diff_is_none_for_new_pages() -> None:
    assert build_previous_version_diff(None, make_valid_pdf_install_page()) is None


@pytest.mark.asyncio
async def test_reviewer_posts_diff_not_full_previous_page() -> None:
    from tests.test_submission_pipeline import ScriptedHttpPoster, _approved_openai_body

    previous = make_valid_pdf_install_page()
    current = copy.deepcopy(previous)
    current["summary"] = "New summary text."
    current["text_blocks"] = [
        {
            "id": "blk-overview",
            "position": 1,
            "role": "摘要",
            "text": "Reworded overview text.",
            "source_ids": ["src-pdf-p7"],
        }
    ]
    poster = ScriptedHttpPoster([_approved_openai_body("Looks good.")])
    reviewer = OpenAiContentReviewer(
        base_url="https://llm.example.test/v1",
        model="free-power",
        api_key="key",
        poster=poster,
        max_retries=1,
        timeout_seconds=10.0,
    )
    outcome = await reviewer.review(current, previous)
    assert outcome.status == "approved"

    user_content = poster.calls[0]["payload"]["messages"][1]["content"]
    user_payload = json.loads(user_content)
    assert "previous_version_diff" in user_payload
    assert "previous_version" not in user_payload
    # The old summary survives only as the diff's old value; the unchanged
    # old block text is not sent at all.
    assert user_payload["previous_version_diff"]["summary"]["previous"] == previous["summary"]
    assert "Vendor guide page 7 specifies installing epel-release with dnf." not in user_content
