"""Stable fragment reference resolution and historical source-version preservation.

# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
# [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from wiki.auth import AccessRule, Action, PageAccessContext, Principal, evaluate_access
from wiki.contract import iter_all_blocks, parse_cited_entry
from wiki.storage import WikiStorage

_VERSION_SUFFIX_RE = re.compile(r"[\s_-]*v?[0-9]+(?:\.[0-9x]+)*", re.IGNORECASE)


def _strip_citation_body(raw: str) -> str:
    """Return the normalized text body of a cited flat string without trailing [^...]."""
    parsed = parse_cited_entry(raw)
    body = parsed[0] if parsed is not None else raw.strip()
    return body.strip().lower()


def _condition_bodies(page: Mapping[str, Any]) -> set[str]:
    """Return normalized self-evident context condition strings (without [^src-id])."""
    result: set[str] = set()
    for entry in page.get("context_conditions", []):
        body = _strip_citation_body(str(entry))
        if body and not body.startswith("unknown:"):
            result.add(body)
    return result


def _group_by_family(conditions: set[str]) -> dict[str, set[str]]:
    """Group versioned conditions by their base family (e.g. 'centos7' -> 'centos')."""
    families: dict[str, set[str]] = {}
    for cond in conditions:
        family = " ".join(_VERSION_SUFFIX_RE.sub("", cond).split())
        if family and family != cond:
            families.setdefault(family, set()).add(cond)
    return families


def detect_applicability_conflicts(
    citing_page: Mapping[str, Any],
    target_page: Mapping[str, Any],
) -> list[str]:
    """Compare self-evident context_conditions and applicability between citing and target pages."""
    conflicts: list[str] = []
    citing_conds = _condition_bodies(citing_page)
    target_conds = _condition_bodies(target_page)

    if citing_conds and target_conds:
        citing_families = _group_by_family(citing_conds)
        target_families = _group_by_family(target_conds)
        for family in sorted(set(citing_families) & set(target_families)):
            if citing_families[family].isdisjoint(target_families[family]):
                conflicts.append(
                    f"Context condition mismatch on {family!r}: citing page specifies "
                    f"{sorted(citing_families[family])}, target revision specifies "
                    f"{sorted(target_families[family])}."
                )

        if not conflicts and citing_conds.isdisjoint(target_conds):
            conflicts.append(
                f"Context conditions mismatch: citing page specifies {sorted(citing_conds)}, "
                f"target revision specifies {sorted(target_conds)}."
            )

    if (
        citing_page.get("applicability_status") == "known"
        and target_page.get("applicability_status") == "unknown"
    ):
        conflicts.append(
            "Target source applicability_status is 'unknown' while citing page asserts 'known'."
        )
    return conflicts


def _find_block(page: Mapping[str, Any], block_id: str) -> dict[str, Any] | None:
    """Locate a block across the 4 flat block arrays by its stable anchor ID."""
    for blk in iter_all_blocks(page):
        if blk.get("id") == block_id:
            return dict(blk)
    return None


async def resolve_page_inclusions(
    storage: WikiStorage,
    rules: Sequence[AccessRule],
    principal: Principal,
    source_ip: str | None,
    page: Mapping[str, Any],
    is_historical_view: bool,
) -> list[dict[str, Any]]:
    """Resolve all inclusion blocks for a current or historical Wiki page view.

    - Current views follow the target page's latest revision (reporting missing anchors or
      applicability conflicts rather than silently substituting unrelated content).
    - Historical views preserve the exact referenced historical target revision.
    - Every referenced target page enforces Action.READ permissions.
    # [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
    """
    resolved_list: list[dict[str, Any]] = []
    for blk in page.get("inclusion_blocks", []):
        target_page_id = str(blk["target_page_id"])
        target_block_id = str(blk["target_block_id"])
        pinned_revision = int(blk["target_revision"])

        target_state = await storage.get_page_state(target_page_id)
        if target_state is None or target_state.deleted_at is not None:
            resolved_list.append(
                {
                    "inclusion_block_id": blk["id"],
                    "status": "missing_target_page",
                    "target_page_id": target_page_id,
                    "target_block_id": target_block_id,
                    "pinned_revision": pinned_revision,
                    "resolved_revision": None,
                    "reason": f"Referenced page {target_page_id!r} does not exist or was deleted.",
                }
            )
            continue

        # Enforce read permission on referenced source material.
        target_ctx = PageAccessContext(
            page_id=target_state.page_id,
            policy_ref=target_state.policy_ref,
            categories=frozenset(str(c) for c in target_state.latest_payload["categories"]),
            tags=frozenset(str(t) for t in target_state.latest_payload["tags"]),
            read_restricted=target_state.read_restricted,
        )
        decision = evaluate_access(rules, principal, Action.READ, target_ctx, source_ip)
        if not decision.allowed:
            resolved_list.append(
                {
                    "inclusion_block_id": blk["id"],
                    "status": "forbidden",
                    "target_page_id": target_page_id,
                    "target_block_id": target_block_id,
                    "pinned_revision": pinned_revision,
                    "resolved_revision": None,
                    "reason": f"Read permission denied for referenced page {target_page_id!r}.",
                }
            )
            continue

        effective_revision = pinned_revision if is_historical_view else target_state.current_revision
        target_payload = await storage.get_revision(target_page_id, effective_revision)
        if target_payload is None:
            resolved_list.append(
                {
                    "inclusion_block_id": blk["id"],
                    "status": "missing_target_revision",
                    "target_page_id": target_page_id,
                    "target_block_id": target_block_id,
                    "pinned_revision": pinned_revision,
                    "resolved_revision": effective_revision,
                    "reason": (
                        f"Referenced revision {effective_revision} of page {target_page_id!r} "
                        "not found."
                    ),
                }
            )
            continue

        target_block = _find_block(target_payload, target_block_id)
        if target_block is None:
            resolved_list.append(
                {
                    "inclusion_block_id": blk["id"],
                    "status": "missing_anchor",
                    "target_page_id": target_page_id,
                    "target_block_id": target_block_id,
                    "pinned_revision": pinned_revision,
                    "resolved_revision": effective_revision,
                    "reason": (
                        f"Stable anchor {target_block_id!r} is missing in "
                        f"{target_page_id!r} revision {effective_revision}."
                    ),
                }
            )
            continue

        conflicts = (
            [] if is_historical_view else detect_applicability_conflicts(page, target_payload)
        )
        resolved_list.append(
            {
                "inclusion_block_id": blk["id"],
                "status": "applicability_conflict" if conflicts else "resolved",
                "target_page_id": target_page_id,
                "target_block_id": target_block_id,
                "pinned_revision": pinned_revision,
                "resolved_revision": effective_revision,
                "conflicts": conflicts,
                "resolved_block": target_block,
                "target_applicability": {
                    "status": target_payload["applicability_status"],
                    "description": target_payload["applicability_description"],
                    "source_ids": list(target_payload["applicability_source_ids"]),
                },
            }
        )

    return resolved_list
