"""Shared authorized submission and page-lifecycle pipeline for MCP and internal API.

# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
# [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from wiki.auth import (
    AccessRule,
    Action,
    PageAccessContext,
    Principal,
    build_author_access_rule,
    evaluate_access,
    evaluate_visibility_management,
    find_page_owner_actor_ids,
    is_email_verified_principal,
    resolve_page_policy_state,
    unverified_email_message,
    visibility_changed_by_metadata,
)
from wiki.contract import (
    BLOCK_ARRAY_KINDS,
    FIELD_SPECS_BY_NAME,
    extract_all_block_ids,
    iter_all_blocks,
    validate_page,
    validate_page_transition,
)
from wiki.fragments import resolve_page_inclusions
from wiki.review import ContentReviewer
from wiki.search_graph import find_similar_wiki_pages, split_similar_matches
from wiki.storage import (
    QueryStore,
    ReviewLogEntry,
    StoredPageState,
    VersionConflictError,
    WikiStorage,
)
from wiki.vector_index import VectorIndex, VectorPageInput, build_page_embedding_text

logger = logging.getLogger(__name__)

SIMILAR_PAGE_GUIDANCE = (
    "A strongly similar page already exists (see similar_pages). Do not create a "
    "duplicate under a new page_id. Instead: read_wiki_page the existing page, "
    "merge in whatever is missing or outdated (fill gaps, correct stale facts), "
    "and submit the update with page_id set to the existing page and base_revision "
    "set to its current revision. Only if this is genuinely a different topic, "
    "resubmit the new page with confirm_new_page=true."
)

VERSION_CONFLICT_GUIDANCE = (
    "The page already exists; this usually means an earlier submission already "
    "saved. Do not rename page_id and create a duplicate. Instead: read_wiki_page "
    "the existing page, merge in whatever is missing or outdated, and resubmit "
    "with base_revision set to the current revision."
)

SubmissionStatus = Literal[
    "saved",
    "unauthenticated",
    "forbidden",
    "validation_failed",
    "version_conflict",
    "similar_page_exists",
    "page_locked",
    "page_deleted",
    "review_rejected",
    "review_unavailable",
]


@dataclass(frozen=True)
class SubmissionResult:
    """Structured result returned by both MCP and the internal HTTP API."""

    ok: bool
    status: SubmissionStatus
    http_status: int
    message: str
    page_id: str | None
    revision: int | None
    read_restricted: bool | None
    review_by: str | None
    issues: tuple[dict[str, str], ...]
    review: dict[str, Any] | None
    similar_pages: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize into a JSON-compatible dictionary."""
        return {
            "ok": self.ok,
            "status": self.status,
            "message": self.message,
            "page_id": self.page_id,
            "revision": self.revision,
            "read_restricted": self.read_restricted,
            "review_by": self.review_by,
            "issues": list(self.issues),
            "review": self.review,
            "similar_pages": list(self.similar_pages),
        }


@dataclass(frozen=True)
class OperationResult:
    """Structured outcome for read, list, lock, unlock, and delete operations."""

    ok: bool
    status: str
    http_status: int
    message: str
    data: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Serialize into a JSON-compatible dictionary."""
        return {
            "ok": self.ok,
            "status": self.status,
            "message": self.message,
            **self.data,
        }


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _context_from_payload(payload: dict[str, Any], read_restricted: bool) -> PageAccessContext:
    """Build a PageAccessContext from a validated flat v1 Wiki version payload."""
    return PageAccessContext(
        page_id=str(payload["page_id"]),
        policy_ref=str(payload["policy_ref"]),
        categories=frozenset(str(c) for c in payload["categories"]),
        tags=frozenset(str(t) for t in payload["tags"]),
        read_restricted=read_restricted,
    )


def _context_from_state(state: StoredPageState) -> PageAccessContext:
    """Build a PageAccessContext from a persisted StoredPageState."""
    return _context_from_payload(state.latest_payload, state.read_restricted)


def page_access_context(state: StoredPageState) -> PageAccessContext:
    """Build a PageAccessContext from a persisted StoredPageState."""
    return _context_from_state(state)


def _reject_submission(
    status: SubmissionStatus,
    http_status: int,
    message: str,
    page_id: str | None,
    issues: list[dict[str, str]],
    review: dict[str, Any] | None,
    similar_pages: Sequence[dict[str, Any]] = (),
) -> SubmissionResult:
    """Construct a rejection SubmissionResult without creating a formal version."""
    return SubmissionResult(
        ok=False,
        status=status,
        http_status=http_status,
        message=message,
        page_id=page_id,
        revision=None,
        read_restricted=None,
        review_by=None,
        issues=tuple(issues),
        review=review,
        similar_pages=tuple(similar_pages),
    )


async def _validate_submission_inclusions(
    storage: WikiStorage,
    rules: tuple[Any, ...],
    principal: Principal,
    source_ip: str | None,
    page: dict[str, Any],
) -> SubmissionResult | None:
    """Verify every inclusion block references an existing, readable target page and anchor.

    # [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    forbidden_issues: list[dict[str, str]] = []
    missing_issues: list[dict[str, str]] = []

    for idx, blk in enumerate(page.get("inclusion_blocks", [])):
        target_page_id = str(blk["target_page_id"])
        target_block_id = str(blk["target_block_id"])
        target_rev = int(blk["target_revision"])
        path = f"$.inclusion_blocks[{idx}]"

        target_state = await storage.get_page_state(target_page_id)
        if target_state is None or target_state.deleted_at is not None:
            missing_issues.append(
                {
                    "path": path,
                    "reason": f"Inclusion target page {target_page_id!r} does not exist or was deleted.",
                }
            )
            continue

        target_ctx = _context_from_state(target_state)
        read_decision = evaluate_access(rules, principal, Action.READ, target_ctx, source_ip)
        if not read_decision.allowed:
            forbidden_issues.append(
                {
                    "path": path,
                    "reason": (
                        f"Read permission denied for inclusion target page {target_page_id!r}: "
                        f"{read_decision.reason}"
                    ),
                }
            )
            continue

        target_payload = await storage.get_revision(target_page_id, target_rev)
        if target_payload is None:
            missing_issues.append(
                {
                    "path": path,
                    "reason": (
                        f"Inclusion target revision {target_rev} not found on page {target_page_id!r}."
                    ),
                }
            )
            continue

        if target_block_id not in extract_all_block_ids(target_payload):
            missing_issues.append(
                {
                    "path": path,
                    "reason": (
                        f"Inclusion target anchor {target_block_id!r} not found in "
                        f"{target_page_id!r} revision {target_rev}."
                    ),
                }
            )

    if forbidden_issues:
        return _reject_submission(
            "forbidden",
            403,
            "Forbidden: inclusion references target page(s) without read permission.",
            str(page["page_id"]),
            forbidden_issues + missing_issues,
            None,
        )
    if missing_issues:
        return _reject_submission(
            "validation_failed",
            422,
            f"Inclusion target validation failed ({len(missing_issues)} error(s)).",
            str(page["page_id"]),
            missing_issues,
            None,
        )
    return None


async def submit_wiki_version(
    storage: WikiStorage,
    reviewer: ContentReviewer,
    principal: Principal,
    source_ip: str | None,
    page: dict[str, Any],
    base_revision: int | None,
    requested_read_restricted: bool | None,
    vector_index: VectorIndex | None = None,
    owner_actor_id: str | None = None,
    query_store: QueryStore | None = None,
    confirm_new_page: bool = False,
) -> SubmissionResult:
    """Execute the complete authorized submission pipeline shared by MCP and internal API.

    Enforces authentication, actor_id match, structural/cross-ref validation, optimistic
    concurrency and lock checks, independent CREATE/MODIFY/MANAGE_PERMISSIONS authorization,
    and automated server-side LLM review before atomically saving a formal version.
    The author-access rule for a new page is built for owner_actor_id when given,
    else the submitting principal. When query_store is given, creating a page
    that strongly resembles an existing readable page is rejected with
    similar_page_exists plus merge guidance, unless confirm_new_page is set;
    weaker matches are returned as hints on the saved result.
    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    # [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
    """
    raw_page_id = str(page.get("page_id")) if isinstance(page, dict) and page.get("page_id") else None

    # 1. Require authenticated caller.
    if not principal.authenticated or not principal.actor_id:
        return _reject_submission(
            "unauthenticated",
            401,
            "Authentication is required to submit a formal Wiki version.",
            raw_page_id,
            [{"path": "$", "reason": "Caller is not authenticated."}],
            None,
        )
    if not is_email_verified_principal(principal):
        msg = unverified_email_message(principal, "writing")
        return _reject_submission(
            "forbidden",
            403,
            msg,
            raw_page_id,
            [{"path": "$", "reason": msg}],
            None,
        )

    # 2. Structural and single-version cross-reference validation (collect all issues together).
    structural_issues = validate_page(page)
    if structural_issues:
        return _reject_submission(
            "validation_failed",
            422,
            f"Submission rejected: {len(structural_issues)} structural/contract error(s).",
            raw_page_id,
            structural_issues,
            None,
        )

    page_id = str(page["page_id"])
    revision = int(page["revision"])

    # 3. Authenticated identity must match actor_id declared in the submission.
    if page["actor_id"] != principal.actor_id:
        return _reject_submission(
            "forbidden",
            403,
            (
                f"actor_id {page['actor_id']!r} does not match authenticated identity "
                f"{principal.actor_id!r}."
            ),
            page_id,
            [
                {
                    "path": "$.actor_id",
                    "reason": (
                        f"Declared actor_id {page['actor_id']!r} must match authenticated "
                        f"caller {principal.actor_id!r}."
                    ),
                }
            ],
            None,
        )

    existing = await storage.get_page_state(page_id)
    rules = await storage.list_access_rules()
    weak_similar_hints: tuple[dict[str, Any], ...] = ()

    if existing is None:
        if base_revision is not None or revision != 1:
            return _reject_submission(
                "version_conflict",
                409,
                "Initial page creation requires revision=1 and base_revision=None.",
                page_id,
                [
                    {
                        "path": "$.revision",
                        "reason": (
                            f"Page {page_id!r} does not exist yet; expected revision=1 and "
                            f"base_revision=None, got revision={revision}, base_revision={base_revision}."
                        ),
                    }
                ],
                None,
            )

        _, effective_restricted = resolve_page_policy_state(
            existing_policy_ref=None,
            existing_read_restricted=None,
            requested_policy_ref=page["policy_ref"],
            requested_read_restricted=requested_read_restricted,
            default_policy_ref=page["policy_ref"],
        )
        target_ctx = _context_from_payload(page, effective_restricted)
        decision = evaluate_access(rules, principal, Action.CREATE, target_ctx, source_ip)
        if not decision.allowed:
            return _reject_submission(
                "forbidden",
                403,
                f"Forbidden (create): {decision.reason}",
                page_id,
                [{"path": "$", "reason": decision.reason}],
                None,
            )

        if query_store is not None and not confirm_new_page:
            # Degrade, never block creation, when the similar check itself
            # fails (e.g. resource pressure): a missed duplicate warning is
            # recoverable, a dead submission is not.
            try:
                similar = await find_similar_wiki_pages(
                    storage,
                    query_store,
                    principal,
                    source_ip,
                    str(page["title"]),
                    [str(item) for item in page["symptoms"]],
                    [str(item) for item in page["search_phrases"]],
                    [str(item) for item in page["tags"]],
                    5,
                    vector_index=vector_index,
                )
            except Exception as exc:  # noqa: BLE001 - degrade to no similar hints
                logger.warning("Similar-page check failed, proceeding: %s", exc)
                similar = {"similar_pages": []}
            strong, weak = split_similar_matches(similar["similar_pages"])
            weak_similar_hints = tuple(weak[:3])
            if strong:
                top = strong[0]
                return _reject_submission(
                    "similar_page_exists",
                    409,
                    (
                        f"Creation blocked: {len(strong)} strongly similar page(s) "
                        f"already exist, closest is {top['page_id']!r} "
                        f"(revision {top['revision']}). {SIMILAR_PAGE_GUIDANCE}"
                    ),
                    page_id,
                    [
                        {
                            "path": "$.page_id",
                            "reason": (
                                f"Similar page {m['page_id']!r} (revision "
                                f"{m['revision']}, score {m['score']}): "
                                + "; ".join(m["reasons"])
                            ),
                        }
                        for m in strong
                    ],
                    None,
                    similar_pages=strong,
                )

        # Defer writing the author rule until LLM review passes and save_version
        # runs atomically, so rejected or conflicting creates leave no orphan rule.
        # The rule owner defaults to the submitting principal; callers (for
        # example pending-email processing) may pass owner_actor_id to attribute
        # the new page to someone else, such as the registered email sender.
        pending_author_rule: AccessRule | None = None
        rule_owner = owner_actor_id if owner_actor_id is not None else principal.actor_id
        if rule_owner is not None and not find_page_owner_actor_ids(rules, page_id):
            pending_author_rule = build_author_access_rule(page_id, rule_owner)

        previous_payload: dict[str, Any] | None = None
        newly_retired: frozenset[str] = frozenset()
    else:
        if existing.deleted_at is not None:
            return _reject_submission(
                "page_deleted",
                410,
                f"Page {page_id!r} has been deleted and cannot be updated.",
                page_id,
                [{"path": "$.page_id", "reason": "Target page is deleted."}],
                None,
            )

        if existing.locked_by is not None:
            return _reject_submission(
                "page_locked",
                423,
                f"Page {page_id!r} is locked by {existing.locked_by!r}; unlock before modifying.",
                page_id,
                [{"path": "$.page_id", "reason": f"Page is locked by {existing.locked_by!r}."}],
                None,
            )

        if base_revision != existing.current_revision:
            return _reject_submission(
                "version_conflict",
                409,
                (
                    f"Version conflict on {page_id!r}: current revision is "
                    f"{existing.current_revision}, received base_revision={base_revision}. "
                    + VERSION_CONFLICT_GUIDANCE
                ),
                page_id,
                [
                    {
                        "path": "$.revision",
                        "reason": (
                            f"Base revision mismatch: expected {existing.current_revision}, "
                            f"got {base_revision}."
                        ),
                    }
                ],
                None,
            )

        transition_issues = validate_page_transition(
            page, existing.latest_payload, existing.retired_block_ids
        )
        if transition_issues:
            return _reject_submission(
                "validation_failed",
                422,
                f"Revision transition rejected: {len(transition_issues)} error(s).",
                page_id,
                transition_issues,
                None,
            )

        owner_actor_ids = find_page_owner_actor_ids(rules, page_id)
        pending_author_rule = None
        existing_ctx = _context_from_state(existing)
        modify_decision = evaluate_access(rules, principal, Action.MODIFY, existing_ctx, source_ip)
        if not modify_decision.allowed:
            return _reject_submission(
                "forbidden",
                403,
                f"Forbidden (modify): {modify_decision.reason}",
                page_id,
                [{"path": "$", "reason": modify_decision.reason}],
                None,
            )

        _, effective_restricted = resolve_page_policy_state(
            existing_policy_ref=existing.policy_ref,
            existing_read_restricted=existing.read_restricted,
            requested_policy_ref=page["policy_ref"],
            requested_read_restricted=requested_read_restricted,
            default_policy_ref=existing.policy_ref,
        )
        after_ctx = _context_from_payload(page, effective_restricted)

        # Changing read restriction or altering tag/category visibility requires
        # the page owner or manage_permissions.
        visibility_altered = (
            effective_restricted != existing.read_restricted
            or visibility_changed_by_metadata(existing_ctx, after_ctx, rules, (principal,), (source_ip,))
        )
        if visibility_altered:
            perm_decision = evaluate_visibility_management(
                rules, principal, existing_ctx, source_ip, owner_actor_ids
            )
            if not perm_decision.allowed:
                return _reject_submission(
                    "forbidden",
                    403,
                    (
                        "Forbidden: updating tags, categories, or policy in a way that alters "
                        "read visibility requires the page owner or manage_permissions "
                        f"({perm_decision.reason})."
                    ),
                    page_id,
                    [{"path": "$.policy_ref", "reason": perm_decision.reason}],
                    None,
                )

        previous_payload = existing.latest_payload
        prev_block_ids = extract_all_block_ids(existing.latest_payload)
        curr_block_ids = extract_all_block_ids(page)
        newly_retired = frozenset(prev_block_ids - curr_block_ids)

    # 3b. Validate all inclusion block targets exist and are readable by the submitter.
    inclusion_error = await _validate_submission_inclusions(
        storage, rules, principal, source_ip, page
    )
    if inclusion_error is not None:
        return inclusion_error

    # 4. Invoke automated server-side LLM content review and log the result.
    outcome = await reviewer.review(page, previous_payload)
    now_iso = _utc_now_iso()
    serialized_review_issues = tuple(
        {
            "path": item.path,
            "reason": item.reason,
            "needed_material": item.needed_material,
        }
        for item in outcome.issues
    )
    review_id = f"revlog-{uuid.uuid4().hex[:16]}"
    await storage.record_review_log(
        ReviewLogEntry(
            review_id=review_id,
            page_id=page_id,
            revision=revision,
            actor_id=principal.actor_id,
            status=outcome.status,
            model=outcome.model,
            latency_ms=outcome.latency_ms,
            prompt_tokens=outcome.usage.prompt_tokens,
            completion_tokens=outcome.usage.completion_tokens,
            issues=serialized_review_issues,
            created_at=now_iso,
        )
    )
    review_meta = {
        "review_id": review_id,
        "status": outcome.status,
        "model": outcome.model,
        "latency_ms": outcome.latency_ms,
        "summary": outcome.summary,
        "usage": {
            "prompt_tokens": outcome.usage.prompt_tokens,
            "completion_tokens": outcome.usage.completion_tokens,
            "total_tokens": outcome.usage.total_tokens,
        },
    }

    if outcome.status == "rejected":
        return _reject_submission(
            "review_rejected",
            422,
            f"Automated content review rejected submission: {outcome.summary}",
            page_id,
            list(serialized_review_issues),
            review_meta,
        )

    if outcome.status == "unavailable":
        return _reject_submission(
            "review_unavailable",
            503,
            f"Automated content review unavailable (retryable): {outcome.summary}",
            page_id,
            list(serialized_review_issues),
            review_meta,
        )

    # 5. Atomically save the formal version (and author rule on creation).
    try:
        saved = await storage.save_version(
            page=page,
            base_revision=base_revision,
            read_restricted=effective_restricted,
            newly_retired_block_ids=newly_retired,
            saved_at=now_iso,
            author_rule=pending_author_rule,
        )
    except VersionConflictError as exc:
        return _reject_submission(
            "version_conflict",
            409,
            f"{exc} {VERSION_CONFLICT_GUIDANCE}",
            page_id,
            [{"path": "$.revision", "reason": str(exc)}],
            review_meta,
        )

    # 6. Best-effort vector indexing, AFTER the save. A failed upsert must
    # never fail the submission: the daily health scan re-embeds any page
    # whose vector is missing or stale.
    if vector_index is not None:
        try:
            await vector_index.index_page(
                VectorPageInput(
                    page_id=saved.page_id,
                    title=saved.title,
                    revision=saved.current_revision,
                    page_kind=saved.page_kind,
                    text=build_page_embedding_text(page),
                )
            )
        except Exception as exc:  # noqa: BLE001 - see step 6 comment
            logger.warning("Vector indexing failed for page %s: %s", saved.page_id, exc)

    return SubmissionResult(
        ok=True,
        status="saved",
        http_status=201 if base_revision is None else 200,
        message=(
            f"Saved formal version {saved.page_id} revision {saved.current_revision}."
            + (
                " Note: similar existing pages were found (see similar_pages); "
                "consider merging into them next time instead of creating new pages."
                if weak_similar_hints
                else ""
            )
        ),
        page_id=saved.page_id,
        revision=saved.current_revision,
        read_restricted=saved.read_restricted,
        review_by=str(page["review_by"]),
        issues=(),
        review=review_meta,
        similar_pages=weak_similar_hints,
    )


async def read_wiki_page(
    storage: WikiStorage,
    principal: Principal,
    source_ip: str | None,
    page_id: str,
    revision: int | None,
    fields: Sequence[str] | None = None,
) -> OperationResult:
    """Read the latest or historical Wiki version with optional flat top-level field projection."""
    selected_fields: list[str] | None = None
    if fields is not None:
        cleaned = list(dict.fromkeys(str(f).strip() for f in fields if str(f).strip()))
        if cleaned:
            invalid = sorted(f for f in cleaned if f not in FIELD_SPECS_BY_NAME)
            if invalid:
                return OperationResult(
                    False,
                    "validation_failed",
                    422,
                    f"Unknown projection field(s): {invalid}.",
                    {"invalid_fields": invalid},
                )
            selected_fields = cleaned

    state = await storage.get_page_state(page_id)
    if state is None or state.deleted_at is not None:
        return OperationResult(False, "not_found", 404, f"Page {page_id!r} not found.", {})

    rules = await storage.list_access_rules()
    decision = evaluate_access(rules, principal, Action.READ, _context_from_state(state), source_ip)
    if not decision.allowed:
        return OperationResult(False, "forbidden", 403, f"Forbidden: {decision.reason}", {})

    target_revision = revision if revision is not None else state.current_revision
    payload = (
        state.latest_payload
        if target_revision == state.current_revision
        else await storage.get_revision(page_id, target_revision)
    )
    if payload is None:
        return OperationResult(
            False,
            "not_found",
            404,
            f"Revision {target_revision} for page {page_id!r} not found.",
            {},
        )

    is_historical_view = revision is not None and target_revision < state.current_revision
    should_resolve_inclusions = (
        selected_fields is None or "inclusion_blocks" in selected_fields
    )
    resolved_inclusions = (
        await resolve_page_inclusions(
            storage=storage,
            rules=rules,
            principal=principal,
            source_ip=source_ip,
            page=payload,
            is_historical_view=is_historical_view,
        )
        if should_resolve_inclusions
        else []
    )
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    projected_page = (
        {k: payload[k] for k in selected_fields if k in payload}
        if selected_fields is not None
        else payload
    )

    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Loaded {page_id} revision {target_revision}.",
        data={
            "page": projected_page,
            "projected_fields": selected_fields,
            "current_revision": state.current_revision,
            "requested_revision": target_revision,
            "is_historical_view": is_historical_view,
            "review_by": payload["review_by"],
            "review_by_reached": str(payload["review_by"]) <= today,
            "read_restricted": state.read_restricted,
            "locked_by": state.locked_by,
            "resolved_inclusions": resolved_inclusions,
        },
    )


async def diff_wiki_revisions(
    storage: WikiStorage,
    principal: Principal,
    source_ip: str | None,
    page_id: str,
    from_revision: int,
    to_revision: int,
) -> OperationResult:
    """Compute a flat top-level field, tag, and block-ID diff between two revisions of a page.

    # [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
    """
    state = await storage.get_page_state(page_id)
    if state is None or state.deleted_at is not None:
        return OperationResult(False, "not_found", 404, f"Page {page_id!r} not found.", {})

    rules = await storage.list_access_rules()
    decision = evaluate_access(rules, principal, Action.READ, _context_from_state(state), source_ip)
    if not decision.allowed:
        return OperationResult(False, "forbidden", 403, f"Forbidden: {decision.reason}", {})

    rev_a = await storage.get_revision(page_id, from_revision)
    rev_b = await storage.get_revision(page_id, to_revision)
    if rev_a is None or rev_b is None:
        missing = from_revision if rev_a is None else to_revision
        return OperationResult(
            False,
            "not_found",
            404,
            f"Revision {missing} for page {page_id!r} not found.",
            {},
        )

    block_array_names = {name for name, _ in BLOCK_ARRAY_KINDS}
    changed_fields = sorted(
        key for key in (set(rev_a) | set(rev_b)) if rev_a.get(key) != rev_b.get(key)
    )
    field_diffs = {
        key: {"before": rev_a.get(key), "after": rev_b.get(key)}
        for key in changed_fields
        if key not in block_array_names
    }

    tags_a = {str(t) for t in rev_a.get("tags", [])}
    tags_b = {str(t) for t in rev_b.get("tags", [])}

    blocks_a = {str(b["id"]): b for b in iter_all_blocks(rev_a)}
    blocks_b = {str(b["id"]): b for b in iter_all_blocks(rev_b)}
    added_blocks = sorted(set(blocks_b) - set(blocks_a))
    removed_blocks = sorted(set(blocks_a) - set(blocks_b))
    modified_blocks = sorted(
        bid for bid in (set(blocks_a) & set(blocks_b)) if blocks_a[bid] != blocks_b[bid]
    )

    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Diffed {page_id} from revision {from_revision} to {to_revision}.",
        data={
            "page_id": page_id,
            "from_revision": from_revision,
            "to_revision": to_revision,
            "from_change_note": rev_a.get("change_note"),
            "to_change_note": rev_b.get("change_note"),
            "to_update_reason": rev_b.get("update_reason"),
            "changed_fields": changed_fields,
            "added_tags": sorted(tags_b - tags_a),
            "removed_tags": sorted(tags_a - tags_b),
            "added_blocks": added_blocks,
            "modified_blocks": modified_blocks,
            "removed_blocks": removed_blocks,
            "field_diffs": field_diffs,
        },
    )


async def list_wiki_revisions(
    storage: WikiStorage,
    principal: Principal,
    source_ip: str | None,
    page_id: str,
) -> OperationResult:
    """List timeline versions for a page while enforcing Action.READ."""
    state = await storage.get_page_state(page_id)
    if state is None or state.deleted_at is not None:
        return OperationResult(False, "not_found", 404, f"Page {page_id!r} not found.", {})

    rules = await storage.list_access_rules()
    decision = evaluate_access(rules, principal, Action.READ, _context_from_state(state), source_ip)
    if not decision.allowed:
        return OperationResult(False, "forbidden", 403, f"Forbidden: {decision.reason}", {})

    revisions = await storage.list_revisions(page_id)
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Found {len(revisions)} revision(s) for {page_id}.",
        data={"page_id": page_id, "revisions": revisions},
    )


async def lock_wiki_page(
    storage: WikiStorage,
    principal: Principal,
    source_ip: str | None,
    page_id: str,
) -> OperationResult:
    """Lock a page against modifications (requires independent Action.LOCK)."""
    if not principal.authenticated or not principal.actor_id:
        return OperationResult(False, "unauthenticated", 401, "Authentication required.", {})
    if not is_email_verified_principal(principal):
        return OperationResult(
            False, "forbidden", 403, unverified_email_message(principal, "writing"), {}
        )

    state = await storage.get_page_state(page_id)
    if state is None or state.deleted_at is not None:
        return OperationResult(False, "not_found", 404, f"Page {page_id!r} not found.", {})

    rules = await storage.list_access_rules()
    decision = evaluate_access(rules, principal, Action.LOCK, _context_from_state(state), source_ip)
    if not decision.allowed:
        return OperationResult(False, "forbidden", 403, f"Forbidden (lock): {decision.reason}", {})

    if state.locked_by is not None and state.locked_by != principal.actor_id:
        return OperationResult(
            False,
            "page_locked",
            423,
            f"Page {page_id!r} is already locked by {state.locked_by!r}.",
            {"page_id": page_id, "locked_by": state.locked_by},
        )

    locked_at = _utc_now_iso()
    await storage.set_lock(page_id, principal.actor_id, locked_at)
    return OperationResult(
        ok=True,
        status="locked",
        http_status=200,
        message=f"Locked {page_id}.",
        data={"page_id": page_id, "locked_by": principal.actor_id, "locked_at": locked_at},
    )


async def unlock_wiki_page(
    storage: WikiStorage,
    principal: Principal,
    source_ip: str | None,
    page_id: str,
) -> OperationResult:
    """Unlock a page (requires independent Action.UNLOCK)."""
    if not principal.authenticated or not principal.actor_id:
        return OperationResult(False, "unauthenticated", 401, "Authentication required.", {})
    if not is_email_verified_principal(principal):
        return OperationResult(
            False, "forbidden", 403, unverified_email_message(principal, "writing"), {}
        )

    state = await storage.get_page_state(page_id)
    if state is None or state.deleted_at is not None:
        return OperationResult(False, "not_found", 404, f"Page {page_id!r} not found.", {})

    rules = await storage.list_access_rules()
    decision = evaluate_access(
        rules, principal, Action.UNLOCK, _context_from_state(state), source_ip
    )
    if not decision.allowed:
        return OperationResult(
            False, "forbidden", 403, f"Forbidden (unlock): {decision.reason}", {}
        )

    await storage.set_lock(page_id, None, None)
    return OperationResult(
        ok=True,
        status="unlocked",
        http_status=200,
        message=f"Unlocked {page_id}.",
        data={"page_id": page_id, "locked_by": None},
    )


async def delete_wiki_page(
    storage: WikiStorage,
    principal: Principal,
    source_ip: str | None,
    page_id: str,
    vector_index: VectorIndex | None = None,
) -> OperationResult:
    """Soft-delete a page while retaining historical evidence (requires Action.DELETE)."""
    if not principal.authenticated or not principal.actor_id:
        return OperationResult(False, "unauthenticated", 401, "Authentication required.", {})
    if not is_email_verified_principal(principal):
        return OperationResult(
            False, "forbidden", 403, unverified_email_message(principal, "writing"), {}
        )

    state = await storage.get_page_state(page_id)
    if state is None or state.deleted_at is not None:
        return OperationResult(False, "not_found", 404, f"Page {page_id!r} not found.", {})

    rules = await storage.list_access_rules()
    decision = evaluate_access(
        rules, principal, Action.DELETE, _context_from_state(state), source_ip
    )
    if not decision.allowed:
        return OperationResult(
            False, "forbidden", 403, f"Forbidden (delete): {decision.reason}", {}
        )

    deleted_at = _utc_now_iso()
    await storage.soft_delete(page_id, deleted_at)
    if vector_index is not None:
        try:
            await vector_index.delete_by_ids([page_id])
        except Exception as exc:  # noqa: BLE001 - index cleanup must never fail the delete
            logger.warning("Vector delete failed for page %s: %s", page_id, exc)
    return OperationResult(
        ok=True,
        status="deleted",
        http_status=200,
        message=f"Deleted {page_id}.",
        data={"page_id": page_id, "deleted_at": deleted_at},
    )
