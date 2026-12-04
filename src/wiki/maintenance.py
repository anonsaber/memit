"""Unattended background maintenance health scans and policy-checked updates.

# [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
# [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships. Factual changes require evidence and automated review. The validity date is presented to readers without requiring reminders.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from wiki.auth import Action, PageAccessContext, Principal, evaluate_access
from wiki.contract import FIELD_SPECS_BY_NAME, extract_all_relations, parse_conflict_entry
from wiki.fragments import resolve_page_inclusions
from wiki.review import ContentReviewer
from wiki.storage import MaintenanceRunRecord, QueryStore, StoredPageState, WikiStorage
from wiki.submission import SubmissionResult, submit_wiki_version

METADATA_ONLY_FIELDS: frozenset[str] = frozenset(
    {
        "revision",
        "recorded_at",
        "actor_id",
        "change_note",
        "search_phrases",
        "categories",
        "tags",
        "relations",
        "changed_blocks",
        "update_reason",
    }
)


def classify_maintenance_diff(
    previous_page: Mapping[str, Any],
    updated_page: Mapping[str, Any],
) -> tuple[bool, list[str]]:
    """Return (has_factual_changes, changed_field_names) comparing two flat v1 versions."""
    changed_fields = sorted(
        key
        for key in set(previous_page.keys()) | set(updated_page.keys())
        if previous_page.get(key) != updated_page.get(key)
    )
    factual_fields = [field for field in changed_fields if field not in METADATA_ONLY_FIELDS]
    return len(factual_fields) > 0, factual_fields


def _is_readable(
    state: StoredPageState,
    rules: tuple[Any, ...],
    principal: Principal,
    source_ip: str | None,
) -> bool:
    payload = state.latest_payload
    ctx = PageAccessContext(
        page_id=state.page_id,
        policy_ref=state.policy_ref,
        categories=frozenset(str(c) for c in payload["categories"]),
        tags=frozenset(str(t) for t in payload["tags"]),
        read_restricted=state.read_restricted,
    )
    return evaluate_access(rules, principal, Action.READ, ctx, source_ip).allowed


async def inspect_wiki_health(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    as_of_date: str | None,
) -> dict[str, Any]:
    """Run an unattended read-authorized health scan across active Wiki pages.

    Identifies pages past review_by, broken/conflicting fragment anchors, isolated graph nodes,
    inconsistent tag casings, and open source conflicts.
    # [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships. Factual changes require evidence and automated review. The validity date is presented to readers without requiring reminders.
    """
    check_date = as_of_date or datetime.now(UTC).strftime("%Y-%m-%d")
    rules = await storage.list_access_rules()
    readable = [
        state
        for state in await query_store.list_active_pages()
        if _is_readable(state, rules, principal, source_ip)
    ]

    connected_ids: set[str] = set()
    for state in readable:
        for _, target_page_id in extract_all_relations(state.latest_payload):
            connected_ids.add(state.page_id)
            connected_ids.add(target_page_id)

    past_review_by: list[dict[str, Any]] = []
    broken_inclusions: list[dict[str, Any]] = []
    isolated_pages: list[str] = []
    open_conflicts: list[dict[str, Any]] = []
    pages_missing_registry_fields: list[dict[str, Any]] = []
    tag_variants: dict[str, set[str]] = {}
    inclusion_pages: list[StoredPageState] = []

    for state in readable:
        payload = state.latest_payload
        missing_fields = sorted(set(FIELD_SPECS_BY_NAME) - set(payload.keys()))
        if missing_fields:
            pages_missing_registry_fields.append(
                {"page_id": state.page_id, "missing_fields": missing_fields}
            )

        if str(payload["review_by"]) <= check_date:
            past_review_by.append(
                {
                    "page_id": state.page_id,
                    "title": state.title,
                    "review_by": payload["review_by"],
                    "review_basis": payload["review_basis"],
                }
            )

        if state.page_id not in connected_ids:
            isolated_pages.append(state.page_id)

        for tag in payload["tags"]:
            tag_variants.setdefault(str(tag).lower(), set()).add(str(tag))

        open_items = [
            c
            for c in payload["conflicts"]
            if (parsed := parse_conflict_entry(str(c))) is not None and parsed[0] == "open"
        ]
        if open_items:
            open_conflicts.append({"page_id": state.page_id, "open_count": len(open_items)})

        # Pages without inclusion blocks resolve trivially; only pages that
        # actually reference others need a (potentially multi-round-trip) lookup.
        if payload.get("inclusion_blocks"):
            inclusion_pages.append(state)

    # Resolve all inclusions concurrently instead of one page at a time: each
    # resolution is independent and may cost several D1 round trips.
    resolved_lists = await asyncio.gather(
        *(
            resolve_page_inclusions(
                storage,
                rules,
                principal,
                source_ip,
                state.latest_payload,
                is_historical_view=False,
            )
            for state in inclusion_pages
        )
    )
    for state, resolved in zip(inclusion_pages, resolved_lists, strict=True):
        for item in resolved:
            if item["status"] != "resolved":
                broken_inclusions.append({"page_id": state.page_id, **item})

    inconsistent_tags = {
        canonical: sorted(variants)
        for canonical, variants in sorted(tag_variants.items())
        if len(variants) > 1
    }

    return {
        "as_of_date": check_date,
        "scanned_page_count": len(readable),
        "past_review_by_pages": past_review_by,
        "broken_inclusions": broken_inclusions,
        "isolated_pages": sorted(isolated_pages),
        "inconsistent_tags": inconsistent_tags,
        "open_conflicts": open_conflicts,
        "pages_missing_registry_fields": pages_missing_registry_fields,
    }


async def run_and_record_health_scan(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    trigger_source: str,
    as_of_date: str | None,
) -> MaintenanceRunRecord:
    """Execute a health scan and persist an auditable maintenance_runs record."""
    report = await inspect_wiki_health(storage, query_store, principal, source_ip, as_of_date)
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    record = MaintenanceRunRecord(
        run_id=f"maint-{uuid.uuid4().hex[:16]}",
        trigger_source=trigger_source,
        as_of_date=str(report["as_of_date"]),
        scanned_page_count=int(report["scanned_page_count"]),
        past_review_by_count=len(report["past_review_by_pages"]),
        broken_inclusion_count=len(report["broken_inclusions"]),
        isolated_page_count=len(report["isolated_pages"]),
        report=report,
        created_at=now_iso,
    )
    await query_store.record_maintenance_run(record)
    return record


async def run_maintenance_update(
    storage: WikiStorage,
    reviewer: ContentReviewer,
    principal: Principal,
    source_ip: str | None,
    page: dict[str, Any],
    base_revision: int,
    metadata_only: bool,
) -> SubmissionResult:
    """Apply an unattended background maintenance update through the shared review pipeline.

    - Rejects metadata_only=True if factual fields actually changed.
    - Requires new/verifiable sources when factual fields change and enforces automated LLM review.
    - Preserves existing read restrictions and blocks visibility escalation without manage_permissions.
    # [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships. Factual changes require evidence and automated review. The validity date is presented to readers without requiring reminders.
    """
    page_id = str(page.get("page_id") or "")
    existing = await storage.get_page_state(page_id) if page_id else None
    if existing is None or existing.deleted_at is not None:
        return SubmissionResult(
            ok=False,
            status="validation_failed",
            http_status=404,
            message=f"Maintenance target page {page_id!r} does not exist.",
            page_id=page_id or None,
            revision=None,
            read_restricted=None,
            review_by=None,
            issues=({"path": "$.page_id", "reason": "Target page does not exist."},),
            review=None,
        )

    has_factual_changes, factual_fields = classify_maintenance_diff(existing.latest_payload, page)
    if metadata_only and has_factual_changes:
        return SubmissionResult(
            ok=False,
            status="validation_failed",
            http_status=422,
            message=(
                "Maintenance declared metadata_only=True but modified factual fields: "
                f"{factual_fields}."
            ),
            page_id=page_id,
            revision=None,
            read_restricted=None,
            review_by=None,
            issues=(
                {
                    "path": "$",
                    "reason": (
                        f"Factual fields changed ({factual_fields}); submit with "
                        "metadata_only=False, new evidence, and full automated review."
                    ),
                },
            ),
            review=None,
        )

    if has_factual_changes:
        prev_sources = existing.latest_payload.get("sources", [])
        curr_sources = page.get("sources", [])
        if curr_sources == prev_sources:
            return SubmissionResult(
                ok=False,
                status="validation_failed",
                http_status=422,
                message="Automatic factual changes require new evidence in $.sources.",
                page_id=page_id,
                revision=None,
                read_restricted=None,
                review_by=None,
                issues=(
                    {
                        "path": "$.sources",
                        "reason": (
                            f"Factual fields changed ({factual_fields}) without adding or "
                            "updating supporting source evidence."
                        ),
                    },
                ),
                review=None,
            )

    return await submit_wiki_version(
        storage=storage,
        reviewer=reviewer,
        principal=principal,
        source_ip=source_ip,
        page=page,
        base_revision=base_revision,
        requested_read_restricted=None,
    )
