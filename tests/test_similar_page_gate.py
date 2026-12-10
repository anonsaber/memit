"""Server-side similar-page gate on page creation: block duplicates, hint neighbours.

# [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests.test_contract import make_valid_pdf_install_page
from tests.test_submission_pipeline import ScriptedHttpPoster, _approved_openai_body
from wiki.auth import AccessRule, Action, Principal
from wiki.review import OpenAiContentReviewer
from wiki.search_graph import is_strong_similar, split_similar_matches
from wiki.storage import SqliteQueryStore, SqliteWikiStorage
from wiki.submission import submit_wiki_version

_WRITER = Principal(
    actor_id="agent-writer-1",
    authenticated=True,
    roles=frozenset({"writer"}),
    provider="static-token",
    claims={},
)


def _reviewer(approvals: int) -> OpenAiContentReviewer:
    return OpenAiContentReviewer(
        base_url="https://llm.example.com/v1",
        model="free-power",
        api_key="test-key",
        poster=ScriptedHttpPoster([_approved_openai_body("Looks good.")] * approvals),
        max_retries=1,
        timeout_seconds=10.0,
    )


async def _setup() -> tuple[SqliteWikiStorage, SqliteQueryStore]:
    storage = SqliteWikiStorage.in_memory()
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
        "2026-12-10T00:00:00Z",
    )
    return storage, SqliteQueryStore(storage.connection)


async def _submit(
    storage: SqliteWikiStorage,
    query_store: SqliteQueryStore,
    reviewer: OpenAiContentReviewer,
    page: dict[str, Any],
    base_revision: int | None = None,
    confirm_new_page: bool = False,
) -> Any:
    return await submit_wiki_version(
        storage=storage,
        reviewer=reviewer,
        principal=_WRITER,
        source_ip=None,
        page=page,
        base_revision=base_revision,
        requested_read_restricted=None,
        query_store=query_store,
        confirm_new_page=confirm_new_page,
    )


def test_strong_similar_threshold_boundaries() -> None:
    assert is_strong_similar({"score": 35.0, "semantic_score": None})
    assert not is_strong_similar({"score": 34.9, "semantic_score": None})
    assert is_strong_similar({"score": 1.0, "semantic_score": 0.85})
    assert not is_strong_similar({"score": 1.0, "semantic_score": 0.84})
    strong, weak = split_similar_matches(
        [
            {"page_id": "a", "score": 40.0, "semantic_score": None},
            {"page_id": "b", "score": 12.0, "semantic_score": None},
            {"page_id": "c", "score": 11.9, "semantic_score": None},
        ]
    )
    assert [m["page_id"] for m in strong] == ["a"]
    assert [m["page_id"] for m in weak] == ["b"]


@pytest.mark.asyncio
async def test_strongly_similar_new_page_is_blocked_with_guidance() -> None:
    storage, query_store = await _setup()
    reviewer = _reviewer(1)
    first = await _submit(storage, query_store, reviewer, make_valid_pdf_install_page())
    assert first.ok is True

    duplicate = make_valid_pdf_install_page()
    duplicate["page_id"] = "page-epel-install-copy"
    blocked = await _submit(storage, query_store, reviewer, duplicate)
    assert blocked.ok is False
    assert blocked.status == "similar_page_exists"
    assert blocked.http_status == 409
    assert blocked.similar_pages
    assert blocked.similar_pages[0]["page_id"] == "page-epel-install"
    assert blocked.similar_pages[0]["revision"] == 1
    assert blocked.similar_pages[0]["reasons"]
    assert "read_wiki_page" in blocked.message
    assert "base_revision" in blocked.message
    assert "confirm_new_page=true" in blocked.message
    assert await storage.get_page_state("page-epel-install-copy") is None


@pytest.mark.asyncio
async def test_confirm_new_page_allows_creation() -> None:
    storage, query_store = await _setup()
    reviewer = _reviewer(2)
    assert (await _submit(storage, query_store, reviewer, make_valid_pdf_install_page())).ok
    duplicate = make_valid_pdf_install_page()
    duplicate["page_id"] = "page-epel-install-copy"
    saved = await _submit(
        storage, query_store, reviewer, duplicate, confirm_new_page=True
    )
    assert saved.ok is True
    assert saved.page_id == "page-epel-install-copy"


@pytest.mark.asyncio
async def test_unrelated_new_page_is_not_blocked() -> None:
    storage, query_store = await _setup()
    reviewer = _reviewer(2)
    assert (await _submit(storage, query_store, reviewer, make_valid_pdf_install_page())).ok
    other = make_valid_pdf_install_page()
    other["page_id"] = "page-ceph-osd-replace"
    other["title"] = "Replace a failed Ceph OSD disk"
    other["summary"] = "Drain, purge and recreate a Ceph OSD on a new disk."
    other["search_phrases"] = ["ceph osd replace disk", "osd purge recreate"]
    other["tags"] = ["ceph", "osd", "storage"]
    other["categories"] = ["storage"]
    saved = await _submit(storage, query_store, reviewer, other)
    assert saved.ok is True


@pytest.mark.asyncio
async def test_weak_similarity_saves_with_hint() -> None:
    storage, query_store = await _setup()
    reviewer = _reviewer(2)
    assert (await _submit(storage, query_store, reviewer, make_valid_pdf_install_page())).ok
    neighbour = make_valid_pdf_install_page()
    neighbour["page_id"] = "page-dnf-mirror-tuning"
    neighbour["title"] = "Tune dnf mirror selection on Rocky Linux"
    neighbour["summary"] = "Pick fast dnf mirrors and set timeouts."
    neighbour["search_phrases"] = ["dnf fastestmirror rocky"]
    saved = await _submit(storage, query_store, reviewer, neighbour)
    assert saved.ok is True
    assert saved.similar_pages
    assert saved.similar_pages[0]["page_id"] == "page-epel-install"
    assert "similar existing pages" in saved.message


@pytest.mark.asyncio
async def test_update_of_existing_page_is_unaffected() -> None:
    storage, query_store = await _setup()
    reviewer = _reviewer(2)
    assert (await _submit(storage, query_store, reviewer, make_valid_pdf_install_page())).ok
    update = make_valid_pdf_install_page()
    update["revision"] = 2
    update["change_note"] = "Clarify verification step."
    saved = await _submit(storage, query_store, reviewer, update, base_revision=1)
    assert saved.ok is True
    assert saved.revision == 2


@pytest.mark.asyncio
async def test_version_conflict_tells_agent_to_merge_not_rename() -> None:
    storage, query_store = await _setup()
    reviewer = _reviewer(1)
    assert (await _submit(storage, query_store, reviewer, make_valid_pdf_install_page())).ok
    retry = copy.deepcopy(make_valid_pdf_install_page())
    conflict = await _submit(storage, query_store, reviewer, retry, base_revision=None)
    assert conflict.ok is False
    assert conflict.status == "version_conflict"
    assert "Do not rename page_id" in conflict.message
    assert "read_wiki_page" in conflict.message


@pytest.mark.asyncio
async def test_similar_check_failure_degrades_instead_of_blocking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failing similar check (resource pressure) must not kill creation."""
    import wiki.submission as submission_module

    async def _boom(*args: Any, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("resource pressure")

    monkeypatch.setattr(submission_module, "find_similar_wiki_pages", _boom)
    storage, query_store = await _setup()
    saved = await _submit(storage, query_store, _reviewer(1), make_valid_pdf_install_page())
    assert saved.ok is True
