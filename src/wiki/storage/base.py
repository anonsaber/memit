"""Storage protocol and immutable domain records for Wiki version persistence.

# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from wiki.auth import AccessRule
from wiki.contract import FIELD_REGISTRY, iter_all_blocks

ReviewStatus = Literal["approved", "rejected", "unavailable"]


def build_fts_row(page: Mapping[str, Any]) -> tuple[str, str, str, str, str, str, str, str, str, str]:
    """Extract normalized FTS5 index columns from a validated flat v1 Wiki version."""
    block_chunks = [
        str(b.get("text") or b.get("code") or "")
        for b in iter_all_blocks(page)
        if b.get("kind") in {"text", "code"}
    ]
    extra_cited_chunks: list[str] = []
    for spec in FIELD_REGISTRY:
        if spec.name == "symptoms":
            continue
        if spec.kind == "cited_str":
            extra_cited_chunks.append(str(page.get(spec.name, "")))
        elif spec.kind in {"cited_list", "anchored_step_list", "verification_list", "claim_list"}:
            extra_cited_chunks.extend(str(item) for item in page.get(spec.name, []))
    body_text = " ".join(chunk for chunk in [*block_chunks, *extra_cited_chunks] if chunk)
    return (
        str(page["page_id"]),
        str(page["title"]),
        str(page["summary"]),
        "",
        "",
        " ".join(str(x) for x in page.get("search_phrases", [])),
        " ".join(str(item) for item in page.get("symptoms", [])),
        "",
        " ".join(str(x) for x in page.get("tags", [])),
        body_text,
    )


class VersionConflictError(RuntimeError):
    """Raised when optimistic concurrency validation detects a concurrent revision update."""


@dataclass(frozen=True)
class StoredPageState:
    """Snapshot of a persisted Wiki page's latest metadata, payload, and retired block IDs."""

    page_id: str
    current_revision: int
    title: str
    page_kind: str
    policy_ref: str
    read_restricted: bool
    locked_by: str | None
    locked_at: str | None
    deleted_at: str | None
    created_at: str
    updated_at: str
    latest_payload: dict[str, Any]
    retired_block_ids: frozenset[str]


@dataclass(frozen=True)
class ReviewLogEntry:
    """Auditable record of an automated LLM content review execution."""

    review_id: str
    page_id: str
    revision: int
    actor_id: str
    status: ReviewStatus
    model: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    issues: tuple[dict[str, str], ...]
    created_at: str


class WikiStorage(Protocol):
    """Replaceable async persistence interface shared by SQLite tests and Cloudflare D1."""

    async def get_page_state(self, page_id: str) -> StoredPageState | None:
        """Load the current state and latest payload of a page, or None if absent."""
        ...

    async def get_revision(self, page_id: str, revision: int) -> dict[str, Any] | None:
        """Load an exact historical or current flat v1 revision payload."""
        ...

    async def list_revisions(self, page_id: str) -> list[dict[str, Any]]:
        """List timeline revision summaries for a page ordered ascending by revision."""
        ...

    async def get_page_creator(self, page_id: str) -> str | None:
        """Return the actor_id of a page's first revision (its creator), if any."""
        ...

    async def save_version(
        self,
        page: dict[str, Any],
        base_revision: int | None,
        read_restricted: bool,
        newly_retired_block_ids: frozenset[str],
        saved_at: str,
    ) -> StoredPageState:
        """Atomically persist a new revision with optimistic concurrency checks."""
        ...

    async def set_lock(
        self,
        page_id: str,
        locked_by: str | None,
        locked_at: str | None,
    ) -> bool:
        """Update lock ownership on an existing non-deleted page."""
        ...

    async def soft_delete(self, page_id: str, deleted_at: str) -> bool:
        """Mark an existing page as deleted without destroying historical evidence."""
        ...

    async def list_access_rules(self) -> tuple[AccessRule, ...]:
        """Load all persisted authorization rules."""
        ...

    async def upsert_access_rule(self, rule: AccessRule, updated_at: str) -> None:
        """Insert or update an authorization rule."""
        ...

    async def delete_access_rule(self, rule_id: str) -> bool:
        """Delete an authorization rule by ID."""
        ...

    async def record_review_log(self, entry: ReviewLogEntry) -> None:
        """Persist an automated review audit log entry."""
        ...

    async def list_review_logs(self, page_id: str) -> list[ReviewLogEntry]:
        """List review audit logs for a page."""
        ...
