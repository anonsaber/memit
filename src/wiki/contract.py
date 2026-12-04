"""Wiki v1 submission contract shared by MCP and the internal API.

# [PLANS]: 2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
# [ACCEPTANCE]: 1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

Schema = dict[str, Any]
ValidationIssue = dict[str, str]

SCHEMA_VERSION = 1

# [ACCEPTANCE]: 1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
MCP_CONTRACT_INSTRUCTIONS = (
    "Submit all 46 top-level fields and every required nested key. "
    "Use source-backed facts. Use empty arrays or evidence-backed unknown only where "
    "the contract permits. Missing or extra fields, fabricated facts or sources, and "
    "filler cause the entire submission to be rejected without creating a formal version. "
    "Correct the returned paths and reasons and resubmit."
)

PAGE_KINDS: tuple[str, ...] = ("安装", "排障", "配置", "决策", "参考", "项目记录")
UPDATE_REASONS: tuple[str, ...] = ("建页", "新资料", "纠错", "环境变化", "关系整理", "元数据维护")
SOURCE_KINDS: tuple[str, ...] = ("email", "file", "web", "observation", "wiki_revision")
EXECUTION_RECORD_SOURCE_KINDS: frozenset[str] = frozenset({"observation", "file", "email"})
BLOCK_ROLES: tuple[str, ...] = ("原文", "摘要", "观察", "推断")
CLAIM_BASES: tuple[str, ...] = ("引文", "观察", "推断")
VERIFICATION_STATUSES: tuple[str, ...] = ("documented", "passed", "failed")
CONFLICT_STATUSES: tuple[str, ...] = ("open", "resolved")
REGISTERED_RELATION_TYPES: tuple[str, ...] = (
    "depends_on",
    "supersedes",
    "relates_to",
    "part_of",
    "conflicts_with",
    "duplicates",
    "references",
    "causes",
    "mitigates",
)

TEXT_SCALAR_FIELDS: tuple[str, ...] = (
    "page_id",
    "actor_id",
    "policy_ref",
    "change_note",
    "title",
    "language",
    "purpose",
    "summary",
    "review_basis",
)

STRING_ARRAY_FIELDS: tuple[str, ...] = (
    "aliases",
    "projects",
    "categories",
    "tags",
    "changed_blocks",
    "affected_pages",
)

EVIDENCE_ARRAY_FIELDS: tuple[str, ...] = (
    "symptoms",
    "error_messages",
    "components",
    "prerequisites",
    "dependencies",
    "required_access",
    "configuration",
    "failure_modes",
    "constraints",
    "alternatives",
    "open_questions",
    "review_triggers",
)

EMPTY_ALLOWED_ARRAY_FIELDS: tuple[str, ...] = (
    "aliases",
    "projects",
    "categories",
    "tags",
    "affected_pages",
    "symptoms",
    "error_messages",
    "components",
    "environments",
    "prerequisites",
    "dependencies",
    "required_access",
    "steps",
    "configuration",
    "verification",
    "rollback",
    "failure_modes",
    "constraints",
    "attachments",
    "claims",
    "decisions",
    "alternatives",
    "conflicts",
    "open_questions",
    "relations",
    "changed_blocks",
    "review_triggers",
)

_PLACEHOLDER_TOKENS: frozenset[str] = frozenset(
    {
        "unknown",
        "n/a",
        "na",
        "none",
        "null",
        "tbd",
        "todo",
        "not found",
        "unknown.",
        "未知",
        "无",
        "暂无",
        "待定",
        "未找到",
        "不清楚",
    }
)


def record(**fields: Schema) -> Schema:
    """Build a strict JSON Schema object requiring every declared property."""
    return dict(
        type="object",
        properties=fields,
        required=list(fields),
        additionalProperties=False,
    )


def sequence(item: Schema, minimum: int, unique_items: bool) -> Schema:
    """Build a JSON Schema array with explicit lower bound and uniqueness rules."""
    schema: Schema = dict(type="array", items=item, minItems=minimum)
    if unique_items:
        schema["uniqueItems"] = True
    return schema


def choices(values: Iterable[str]) -> Schema:
    """Build a JSON Schema string enum from an iterable of permitted values."""
    return dict(type="string", enum=list(values))


text: Schema = dict(type="string", pattern=r"\S")
positive: Schema = dict(type="integer", minimum=1)
refs: Schema = sequence(text, 1, True)
evidence: Schema = sequence(record(text=text, source_ids=refs), 0, False)
steps: Schema = sequence(record(block_id=text, purpose=text, source_ids=refs), 0, False)

block_values: dict[str, Schema] = {
    "text": record(role=choices(BLOCK_ROLES), text=text),
    "code": record(language=text, code=text),
    "asset": record(asset_id=text),
    "inclusion": record(page_id=text, block_id=text, revision=positive),
}
block: Schema = record(
    id=text,
    kind=choices(block_values.keys()),
    source_ids=refs,
    value={},
)
block["allOf"] = [
    {"if": {"properties": {"kind": {"const": kind}}}, "then": {"properties": {"value": value}}}
    for kind, value in block_values.items()
]

fields: dict[str, Schema] = dict.fromkeys(TEXT_SCALAR_FIELDS, text)
fields.update(dict.fromkeys(STRING_ARRAY_FIELDS, sequence(text, 0, False)))
fields["tags"] = sequence(text, 0, True)
fields["changed_blocks"] = sequence(text, 0, True)
fields.update(dict.fromkeys(EVIDENCE_ARRAY_FIELDS, evidence))
fields.update(
    schema_version={"type": "integer", "const": SCHEMA_VERSION},
    revision=positive,
    recorded_at={"type": "string", "format": "date-time", "pattern": r"(Z|\+00:00)$"},
    review_by={"type": "string", "format": "date"},
    page_kind=choices(PAGE_KINDS),
    search_phrases=sequence(text, 1, True),
    applicability=record(status=choices(("known", "unknown")), description=text, source_ids=refs),
    environments=sequence(record(dimension=text, value=text, source_ids=refs), 0, False),
    steps=steps,
    rollback=steps,
    verification=sequence(
        record(
            method=text,
            expected=text,
            status=choices(VERIFICATION_STATUSES),
            source_ids=refs,
        ),
        0,
        False,
    ),
    blocks=sequence(block, 1, False),
    sources=sequence(
        record(id=text, kind=choices(SOURCE_KINDS), ref=text, locator=text),
        1,
        False,
    ),
    attachments=sequence(record(asset_id=text, media_type=text, caption=text), 0, False),
    claims=sequence(
        record(statement=text, basis=choices(CLAIM_BASES), block_ids=refs, source_ids=refs),
        0,
        False,
    ),
    decisions=sequence(record(choice=text, reason=text, source_ids=refs), 0, False),
    conflicts=sequence(
        record(
            description=text,
            status=choices(CONFLICT_STATUSES),
            source_ids=sequence(text, 2, True),
        ),
        0,
        False,
    ),
    relations=sequence(
        record(type=choices(REGISTERED_RELATION_TYPES), page_id=text),
        0,
        False,
    ),
    update_reason=choices(UPDATE_REASONS),
)

PAGE_SCHEMA: Schema = record(**fields)
PAGE_SCHEMA["description"] = MCP_CONTRACT_INSTRUCTIONS

validator = Draft202012Validator(PAGE_SCHEMA, format_checker=FormatChecker())


def _is_bare_placeholder(value: str) -> bool:
    """Return True when text is a bare unsupported unknown or filler placeholder."""
    normalized = " ".join(value.strip().lower().split())
    return normalized in _PLACEHOLDER_TOKENS


def _issue(path: str, reason: str) -> ValidationIssue:
    """Build a uniform validation issue record."""
    return {"path": path, "reason": reason}


def _index_unique_items(
    items: list[dict[str, Any]],
    key_name: str,
    array_path: str,
    label: str,
) -> tuple[dict[str, dict[str, Any]], list[ValidationIssue]]:
    """Index array objects by a unique key and report duplicate identifiers."""
    indexed: dict[str, dict[str, Any]] = {}
    issues: list[ValidationIssue] = []
    for idx, item in enumerate(items):
        ident = item[key_name]
        if ident in indexed:
            issues.append(
                _issue(
                    f"{array_path}[{idx}].{key_name}",
                    f"Duplicate {label} identifier {ident!r}.",
                )
            )
        else:
            indexed[ident] = item
    return indexed, issues


def _check_source_refs(
    source_ids: list[str],
    known_sources: Mapping[str, dict[str, Any]],
    path_prefix: str,
) -> list[ValidationIssue]:
    """Verify every source_id references a declared source in this version."""
    return [
        _issue(
            f"{path_prefix}[{idx}]",
            f"Dangling source_id {source_id!r}: not defined in $.sources.",
        )
        for idx, source_id in enumerate(source_ids)
        if source_id not in known_sources
    ]


def _check_block_ref(
    block_id: str,
    known_blocks: Mapping[str, dict[str, Any]],
    path: str,
) -> list[ValidationIssue]:
    """Verify a block_id references a declared block in this version."""
    if block_id in known_blocks:
        return []
    return [_issue(path, f"Dangling block_id {block_id!r}: not defined in $.blocks.")]


def _check_no_unsupported_unknown(value: str, path: str) -> list[ValidationIssue]:
    """Reject bare unknown or filler strings outside applicability."""
    if _is_bare_placeholder(value):
        return [
            _issue(
                path,
                (
                    f"Unsupported placeholder/unknown value {value!r}. "
                    "Only $.applicability permits an evidence-backed structured unknown."
                ),
            )
        ]
    return []


def _validate_cross_references(page: Mapping[str, Any]) -> list[ValidationIssue]:
    """Validate cross-references, uniqueness, unknown rules, and semantic constraints.

    # [PLANS]: 2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
    # [ACCEPTANCE]: 1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
    """
    issues: list[ValidationIssue] = []

    sources_by_id, src_issues = _index_unique_items(page["sources"], "id", "$.sources", "source")
    issues.extend(src_issues)

    blocks_by_id, blk_issues = _index_unique_items(page["blocks"], "id", "$.blocks", "block")
    issues.extend(blk_issues)

    attachments_by_id, att_issues = _index_unique_items(
        page["attachments"], "asset_id", "$.attachments", "attachment"
    )
    issues.extend(att_issues)

    # Check scalar fields for bare unsupported unknown values.
    for field_name in TEXT_SCALAR_FIELDS:
        issues.extend(_check_no_unsupported_unknown(page[field_name], f"$.{field_name}"))

    # Check applicability source refs and unknown explanation requirement.
    applicability = page["applicability"]
    issues.extend(
        _check_source_refs(applicability["source_ids"], sources_by_id, "$.applicability.source_ids")
    )
    if applicability["status"] == "unknown" and _is_bare_placeholder(applicability["description"]):
        issues.append(
            _issue(
                "$.applicability.description",
                (
                    "applicability.status='unknown' requires identifying checked material, "
                    "source location, and why the scope cannot be established."
                ),
            )
        )
    elif applicability["status"] == "known":
        issues.extend(
            _check_no_unsupported_unknown(
                applicability["description"], "$.applicability.description"
            )
        )

    # Check all 12 evidence-item arrays.
    for field_name in EVIDENCE_ARRAY_FIELDS:
        for idx, item in enumerate(page[field_name]):
            issues.extend(
                _check_source_refs(
                    item["source_ids"], sources_by_id, f"$.{field_name}[{idx}].source_ids"
                )
            )
            issues.extend(_check_no_unsupported_unknown(item["text"], f"$.{field_name}[{idx}].text"))

    # Check environments.
    for idx, env_item in enumerate(page["environments"]):
        issues.extend(
            _check_source_refs(
                env_item["source_ids"], sources_by_id, f"$.environments[{idx}].source_ids"
            )
        )
        issues.extend(
            _check_no_unsupported_unknown(env_item["dimension"], f"$.environments[{idx}].dimension")
        )
        issues.extend(
            _check_no_unsupported_unknown(env_item["value"], f"$.environments[{idx}].value")
        )

    # Check steps and rollback block_id + source_ids.
    for field_name in ("steps", "rollback"):
        for idx, step in enumerate(page[field_name]):
            issues.extend(
                _check_block_ref(step["block_id"], blocks_by_id, f"$.{field_name}[{idx}].block_id")
            )
            issues.extend(
                _check_source_refs(
                    step["source_ids"], sources_by_id, f"$.{field_name}[{idx}].source_ids"
                )
            )
            issues.extend(
                _check_no_unsupported_unknown(step["purpose"], f"$.{field_name}[{idx}].purpose")
            )

    # Check verification source_ids and execution-record rule for passed/failed.
    for idx, check in enumerate(page["verification"]):
        src_errs = _check_source_refs(
            check["source_ids"], sources_by_id, f"$.verification[{idx}].source_ids"
        )
        issues.extend(src_errs)
        issues.extend(
            _check_no_unsupported_unknown(check["method"], f"$.verification[{idx}].method")
        )
        issues.extend(
            _check_no_unsupported_unknown(check["expected"], f"$.verification[{idx}].expected")
        )
        if check["status"] in {"passed", "failed"} and not src_errs:
            has_execution_source = any(
                sources_by_id[sid]["kind"] in EXECUTION_RECORD_SOURCE_KINDS
                for sid in check["source_ids"]
            )
            if not has_execution_source:
                issues.append(
                    _issue(
                        f"$.verification[{idx}].source_ids",
                        (
                            f"Verification status {check['status']!r} must reference at least one "
                            "actual execution record source (observation, file, or email)."
                        ),
                    )
                )

    # Check blocks: source_ids, asset_id, self-inclusion, and text/code placeholders.
    for idx, blk in enumerate(page["blocks"]):
        issues.extend(
            _check_source_refs(blk["source_ids"], sources_by_id, f"$.blocks[{idx}].source_ids")
        )
        kind = blk["kind"]
        value = blk["value"]
        if kind == "text":
            issues.extend(
                _check_no_unsupported_unknown(value["text"], f"$.blocks[{idx}].value.text")
            )
        elif kind == "asset":
            asset_id = value["asset_id"]
            if asset_id not in attachments_by_id:
                issues.append(
                    _issue(
                        f"$.blocks[{idx}].value.asset_id",
                        f"Dangling asset_id {asset_id!r}: not defined in $.attachments.",
                    )
                )
        elif kind == "inclusion" and (
            value["page_id"] == page["page_id"] and value["revision"] == page["revision"]
        ):
            issues.append(
                _issue(
                    f"$.blocks[{idx}].value",
                    "Inclusion block cannot reference the same page_id and revision being submitted.",
                )
            )

    # Check claims: block_ids and source_ids.
    for idx, claim in enumerate(page["claims"]):
        for b_idx, blk_id in enumerate(claim["block_ids"]):
            issues.extend(
                _check_block_ref(blk_id, blocks_by_id, f"$.claims[{idx}].block_ids[{b_idx}]")
            )
        issues.extend(
            _check_source_refs(claim["source_ids"], sources_by_id, f"$.claims[{idx}].source_ids")
        )
        issues.extend(
            _check_no_unsupported_unknown(claim["statement"], f"$.claims[{idx}].statement")
        )

    # Check decisions.
    for idx, decision in enumerate(page["decisions"]):
        issues.extend(
            _check_source_refs(
                decision["source_ids"], sources_by_id, f"$.decisions[{idx}].source_ids"
            )
        )
        issues.extend(
            _check_no_unsupported_unknown(decision["choice"], f"$.decisions[{idx}].choice")
        )
        issues.extend(
            _check_no_unsupported_unknown(decision["reason"], f"$.decisions[{idx}].reason")
        )

    # Check conflicts: >=2 distinct locatable sources.
    for idx, conflict in enumerate(page["conflicts"]):
        src_errs = _check_source_refs(
            conflict["source_ids"], sources_by_id, f"$.conflicts[{idx}].source_ids"
        )
        issues.extend(src_errs)
        issues.extend(
            _check_no_unsupported_unknown(conflict["description"], f"$.conflicts[{idx}].description")
        )
        if not src_errs:
            distinct_locations = {
                (
                    sources_by_id[sid]["kind"],
                    sources_by_id[sid]["ref"],
                    sources_by_id[sid]["locator"],
                )
                for sid in conflict["source_ids"]
            }
            if len(distinct_locations) < 2:
                issues.append(
                    _issue(
                        f"$.conflicts[{idx}].source_ids",
                        "Conflict must cite at least two distinct locatable sources.",
                    )
                )

    # Check relations: no self-relation and no duplicate (type, page_id).
    seen_relations: set[tuple[str, str]] = set()
    for idx, rel in enumerate(page["relations"]):
        if rel["page_id"] == page["page_id"]:
            issues.append(
                _issue(
                    f"$.relations[{idx}].page_id",
                    "Relation cannot target the page itself.",
                )
            )
        pair = (rel["type"], rel["page_id"])
        if pair in seen_relations:
            issues.append(
                _issue(
                    f"$.relations[{idx}]",
                    f"Duplicate relation ({rel['type']!r}, {rel['page_id']!r}).",
                )
            )
        else:
            seen_relations.add(pair)

    # Check initial revision changed_blocks rule.
    if page["revision"] == 1:
        expected_ids = set(blocks_by_id.keys())
        declared_ids = set(page["changed_blocks"])
        missing_from_changed = sorted(expected_ids - declared_ids)
        unknown_in_changed = sorted(declared_ids - expected_ids)
        if missing_from_changed:
            issues.append(
                _issue(
                    "$.changed_blocks",
                    (
                        "Initial revision (revision=1) must list all block IDs in changed_blocks; "
                        f"missing: {missing_from_changed}."
                    ),
                )
            )
        if unknown_in_changed:
            issues.append(
                _issue(
                    "$.changed_blocks",
                    (
                        "Initial revision changed_blocks contains block IDs not present in $.blocks: "
                        f"{unknown_in_changed}."
                    ),
                )
            )

    return issues


def validate_page(page: Any) -> list[ValidationIssue]:
    """Collect structural and cross-reference errors for a single Wiki version payload.

    # [PLANS]: 2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
    # [ACCEPTANCE]: 1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
    """
    schema_errors = [
        _issue(error.json_path, error.message) for error in validator.iter_errors(page)
    ]
    if schema_errors:
        return schema_errors
    return _validate_cross_references(page)


def validate_page_transition(
    page: Mapping[str, Any],
    previous_page: Mapping[str, Any],
    retired_block_ids: frozenset[str],
) -> list[ValidationIssue]:
    """Validate version sequence, changed_blocks deletion rules, and retired block ID immutability.

    # [PLANS]: 2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
    # [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
    """
    issues = validate_page(page)
    if issues:
        return issues

    transition_issues: list[ValidationIssue] = []
    if page["page_id"] != previous_page["page_id"]:
        transition_issues.append(
            _issue(
                "$.page_id",
                (
                    f"page_id {page['page_id']!r} does not match previous version "
                    f"page_id {previous_page['page_id']!r}."
                ),
            )
        )

    expected_revision = int(previous_page["revision"]) + 1
    if page["revision"] != expected_revision:
        transition_issues.append(
            _issue(
                "$.revision",
                (
                    f"Expected revision {expected_revision} based on previous revision "
                    f"{previous_page['revision']}, got {page['revision']}."
                ),
            )
        )

    current_ids = {blk["id"] for blk in page["blocks"]}
    previous_ids = {blk["id"] for blk in previous_page["blocks"]}
    declared_changed = set(page["changed_blocks"])

    # Deleted changed_blocks IDs must exist in the previous version.
    valid_changed_universe = current_ids | previous_ids
    invalid_changed = sorted(declared_changed - valid_changed_universe)
    if invalid_changed:
        transition_issues.append(
            _issue(
                "$.changed_blocks",
                (
                    "changed_blocks contains IDs absent from both current and previous versions: "
                    f"{invalid_changed}."
                ),
            )
        )

    # Every added or removed block ID must be recorded in changed_blocks.
    added_ids = current_ids - previous_ids
    removed_ids = previous_ids - current_ids
    unrecorded_changes = sorted((added_ids | removed_ids) - declared_changed)
    if unrecorded_changes:
        transition_issues.append(
            _issue(
                "$.changed_blocks",
                f"Added or removed block IDs must appear in changed_blocks: {unrecorded_changes}.",
            )
        )

    # Previously removed block IDs cannot be reused.
    reused_ids = sorted(current_ids & retired_block_ids)
    if reused_ids:
        transition_issues.append(
            _issue(
                "$.blocks",
                f"Removed block IDs cannot be reused: {reused_ids}.",
            )
        )

    return transition_issues


def build_contract_document() -> dict[str, Any]:
    """Return the complete versioned contract metadata published by MCP discovery.

    # [PLANS]: 2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
    # [ACCEPTANCE]: 1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
    """
    return {
        "schema_version": SCHEMA_VERSION,
        "field_count": len(PAGE_SCHEMA["properties"]),
        "instructions": MCP_CONTRACT_INSTRUCTIONS,
        "rejection_consequences": (
            "Missing or extra fields, dangling references, duplicate canonical IDs, "
            "unsupported unknown/filler values, or fabricated facts cause rejection of "
            "the entire submission without creating a formal version."
        ),
        "unknown_allowed_fields": ["applicability"],
        "empty_array_allowed_fields": list(EMPTY_ALLOWED_ARRAY_FIELDS),
        "non_empty_array_fields": ["search_phrases", "blocks", "sources"],
        "registered_relation_types": list(REGISTERED_RELATION_TYPES),
        "execution_record_source_kinds": sorted(EXECUTION_RECORD_SOURCE_KINDS),
        "read_output_distinction": {
            "text_block_roles": list(BLOCK_ROLES),
            "claim_bases": list(CLAIM_BASES),
            "source_kinds": list(SOURCE_KINDS),
            "original_retrieval": (
                "Sources cite retrievable originals via kind, ref, and locator; "
                "attachments expose retained asset_id and media_type."
            ),
        },
        "schema": PAGE_SCHEMA,
    }
