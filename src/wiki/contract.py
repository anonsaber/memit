"""Wiki v1 Horizontal-Vertical Weaving (连横合纵) universal flat contract shared by MCP & API.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from jsonschema import Draft202012Validator, FormatChecker

Schema = dict[str, Any]
ValidationIssue = dict[str, str]

API_VERSION = "v1"
SCHEMA_VERSION = 1

PAGE_KINDS: tuple[str, ...] = ("安装", "排障", "配置", "决策", "参考", "项目记录", "流程", "指南", "规范")
UPDATE_REASONS: tuple[str, ...] = ("建页", "新资料", "纠错", "环境变化", "关系整理", "元数据维护")
SOURCE_KINDS: tuple[str, ...] = ("email", "file", "web", "observation", "wiki_revision")
EXECUTION_RECORD_SOURCE_KINDS: frozenset[str] = frozenset({"observation", "file", "email"})
BLOCK_ROLES: tuple[str, ...] = ("原文", "摘要", "观察", "推断")
CLAIM_BASES: tuple[str, ...] = ("引文", "观察", "推断")
VERIFICATION_STATUSES: tuple[str, ...] = ("documented", "passed", "failed")
CONFLICT_STATUSES: tuple[str, ...] = ("open", "resolved")
CANONICAL_TAG_PATTERN = r"^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$"
TAG_MAX_LENGTH = 48
_CANONICAL_TAG_RE = re.compile(CANONICAL_TAG_PATTERN)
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

BLOCK_ARRAY_KINDS: tuple[tuple[str, str], ...] = (
    ("text_blocks", "text"),
    ("code_blocks", "code"),
    ("asset_blocks", "asset"),
    ("inclusion_blocks", "inclusion"),
)

FieldKind = Literal[
    "scalar_str",
    "positive_int",
    "const_int",
    "timestamp",
    "date",
    "enum",
    "str_list",
    "tag_list",
    "cited_str",
    "cited_list",
    "anchored_step_list",
    "verification_list",
    "claim_list",
    "conflict_list",
    "relation_list",
    "entity_list",
]


@dataclass(frozen=True)
class FieldSpec:
    """Declarative specification for a single mandatory top-level Wiki v1 field.

    Add one FieldSpec entry to FIELD_REGISTRY to introduce a new mandatory field across
    JSON Schema validation, MCP tool discovery, citation checks, and FTS5 indexing.
    """

    name: str
    kind: FieldKind
    description: str
    allow_unknown: bool
    allow_empty: bool
    unique_items: bool
    enum_values: tuple[str, ...]
    schema_override: Schema | None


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

_CITED_TAIL_RE = re.compile(r"^(?P<body>.+?)\s*\[\^(?P<refs>[^\]]+)\]\s*$", re.DOTALL)
_ANCHOR_PREFIX_RE = re.compile(r"^#(?P<block_id>[A-Za-z0-9_.:-]+)\s+(?P<rest>.+)$", re.DOTALL)
_BRACKET_PREFIX_RE = re.compile(r"^\[(?P<tag>[^\]]+)\]\s+(?P<rest>.+)$", re.DOTALL)
_UNKNOWN_PREFIX_RE = re.compile(r"^unknown\s*:\s*(?P<detail>.+)$", re.IGNORECASE | re.DOTALL)
_RELATION_RE = re.compile(r"^(?P<rel_type>[a-z_]+):(?P<page_id>\S+)$")


def record(**fields: Schema) -> Schema:
    """Build a strict 1-level JSON Schema object requiring every declared property."""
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

_SOURCES_SCHEMA = sequence(
    record(id=text, kind=choices(SOURCE_KINDS), ref=text, locator=text), 1, False
)
_ATTACHMENTS_SCHEMA = sequence(
    record(asset_id=text, media_type=text, caption=text), 0, False
)
_TEXT_BLOCKS_SCHEMA = sequence(
    record(id=text, position=positive, role=choices(BLOCK_ROLES), text=text, source_ids=refs),
    0,
    False,
)
_CODE_BLOCKS_SCHEMA = sequence(
    record(id=text, position=positive, language=text, code=text, source_ids=refs),
    0,
    False,
)
_ASSET_BLOCKS_SCHEMA = sequence(
    record(id=text, position=positive, asset_id=text, source_ids=refs),
    0,
    False,
)
_INCLUSION_BLOCKS_SCHEMA = sequence(
    record(
        id=text,
        position=positive,
        target_page_id=text,
        target_block_id=text,
        target_revision=positive,
        source_ids=refs,
    ),
    0,
    False,
)


def _f(
    name: str,
    kind: FieldKind,
    description: str,
    allow_unknown: bool,
    allow_empty: bool,
    unique_items: bool,
    enum_values: tuple[str, ...],
    schema_override: Schema | None,
) -> FieldSpec:
    return FieldSpec(
        name=name,
        kind=kind,
        description=description,
        allow_unknown=allow_unknown,
        allow_empty=allow_empty,
        unique_items=unique_items,
        enum_values=enum_values,
        schema_override=schema_override,
    )


# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
FIELD_REGISTRY: tuple[FieldSpec, ...] = (
    # 1. Version and permissions (7)
    _f("schema_version", "const_int", "Contract schema version (1).", False, False, False, (), None),
    _f("page_id", "scalar_str", "Stable page identifier across renames and revisions.", False, False, False, (), None),
    _f("revision", "positive_int", "Per-page positive version number starting at 1.", False, False, False, (), None),
    _f("recorded_at", "timestamp", "UTC ISO-8601 timestamp (Z or +00:00).", False, False, False, (), None),
    _f("actor_id", "scalar_str", "Authenticated submitter stable identifier.", False, False, False, (), None),
    _f("policy_ref", "scalar_str", "Authorization policy reference.", False, False, False, (), None),
    _f("change_note", "scalar_str", "Change summary and rationale or creation reason.", False, False, False, (), None),
    # 2. Subject, discovery, and special vertical-weaving tags (10)
    _f("title", "scalar_str", "Independently recognizable topic title.", False, False, False, (), None),
    _f("page_kind", "enum", "Primary page purpose (technical or general knowledge).", False, False, False, PAGE_KINDS, None),
    _f("language", "scalar_str", "Primary language tag (e.g. zh-CN).", False, False, False, (), None),
    _f("purpose", "scalar_str", "Problem addressed or reason for recording.", False, False, False, (), None),
    _f("summary", "scalar_str", "One to three sentences summarizing topic, problem, or conclusion.", False, False, False, (), None),
    _f("aliases", "str_list", "Previous names, abbreviations, and documented alternatives.", False, True, False, (), None),
    _f("search_phrases", "str_list", "User-oriented search questions (at least one, deduplicated).", False, False, True, (), None),
    _f("projects", "str_list", "Applicable or affected projects or initiatives.", False, True, False, (), None),
    _f("categories", "str_list", "Registered category identifiers.", False, True, False, (), None),
    _f("tags", "tag_list", "Special canonical free-style tags (at least 1, deduplicated, lowercase/CJK hyphenated e.g. centos7, jenkins, jdk, 财务报销) indexed for cross-page correlation.", False, False, True, (), None),
    # 3. Universal applicability and context conditions (4)
    _f("applicability_status", "enum", "Overall applicability certainty: known or unknown.", True, False, False, ("known", "unknown"), None),
    _f("applicability_description", "scalar_str", "Scope description, or checked material, location, and why unknown.", True, False, False, (), None),
    _f("applicability_source_ids", "str_list", "Source IDs backing applicability_status and description.", False, False, True, (), None),
    _f("context_conditions", "cited_list", "Self-evident scope/context conditions ending with [^src-id] (e.g. 'centos7 [^s1]', 'Rocky Linux 9 [^s1]', '正式员工 [^s1]'; no 'key: value' prefix needed).", False, True, False, (), None),
    # 4. Flat cited evidence and analysis arrays (18)
    _f("symptoms", "cited_list", "Observable phenomena, issue cues, or triggers ending with [^src-id].", False, True, False, (), None),
    _f("error_messages", "cited_list", "Verbatim searchable error text, status codes, or reference clauses ending with [^src-id].", False, True, False, (), None),
    _f("components", "cited_list", "Involved systems, tools, packages, roles, teams, or entities ending with [^src-id].", False, True, False, (), None),
    _f("prerequisites", "cited_list", "Conditions required before acting ending with [^src-id].", False, True, False, (), None),
    _f("dependencies", "cited_list", "Dependencies, versions, or required input materials ending with [^src-id].", False, True, False, (), None),
    _f("required_access", "cited_list", "Permissions, accounts, approvals, or credentials needed ending with [^src-id].", False, True, False, (), None),
    _f("steps", "anchored_step_list", "Ordered operation steps: '#<block_id> <purpose> [^src-id]'.", False, True, False, (), None),
    _f("configuration", "cited_list", "Key settings, parameters, policy rules, or thresholds ending with [^src-id].", False, True, False, (), None),
    _f("verification", "verification_list", "Checks: '[documented|passed|failed] <method> => <expected> [^src-id]'.", False, True, False, (), None),
    _f("rollback", "anchored_step_list", "Ordered recovery/undo steps: '#<block_id> <purpose> [^src-id]'.", False, True, False, (), None),
    _f("failure_modes", "cited_list", "Common pitfalls, failure conditions, and edge cases ending with [^src-id].", False, True, False, (), None),
    _f("constraints", "cited_list", "Explicit restrictions, exclusions, and unsupported combinations ending with [^src-id].", False, True, False, (), None),
    _f("claims", "claim_list", "Verifiable claims: '[引文|观察|推断] #<block_id> <statement> [^src-id]'.", False, True, False, (), None),
    _f("decisions", "cited_list", "Chosen approaches/policies and rationale ending with [^src-id].", False, True, False, (), None),
    _f("alternatives", "cited_list", "Considered alternatives and tradeoffs ending with [^src-id].", False, True, False, (), None),
    _f("conflicts", "conflict_list", "Source disagreements: '[open|resolved] <description> [^s1,s2]'.", False, True, False, (), None),
    _f("open_questions", "cited_list", "Specific unanswered questions from material ending with [^src-id].", False, True, False, (), None),
    _f("review_triggers", "cited_list", "Events or upstream/policy changes prompting re-verification ending with [^src-id].", False, True, False, (), None),
    # 5. Relationships and maintenance (6)
    _f("relations", "relation_list", "Flat explicit graph relations '<registered_type>:<target_page_id>' (deduplicated).", False, True, True, REGISTERED_RELATION_TYPES, None),
    _f("changed_blocks", "str_list", "Added, modified, or removed block IDs (deduplicated; revision=1 lists all).", False, True, True, (), None),
    _f("update_reason", "enum", "Primary reason for this version.", False, False, False, UPDATE_REASONS, None),
    _f("affected_pages", "str_list", "Page IDs affected by this change.", False, True, False, (), None),
    _f("review_by", "date", "Estimated validity date (YYYY-MM-DD).", False, False, False, (), None),
    _f("review_basis", "scalar_str", "Basis for review_by validity estimate.", False, False, False, (), None),
    # 6. Strictly 1-level flat core entities (6)
    _f("sources", "entity_list", "At least one citable source {id, kind, ref, locator}.", False, False, False, (), _SOURCES_SCHEMA),
    _f("attachments", "entity_list", "Retained originals {asset_id, media_type, caption}.", False, True, False, (), _ATTACHMENTS_SCHEMA),
    _f("text_blocks", "entity_list", "Flat text blocks {id, position, role, text, source_ids}.", False, True, False, (), _TEXT_BLOCKS_SCHEMA),
    _f("code_blocks", "entity_list", "Flat code blocks {id, position, language, code, source_ids}.", False, True, False, (), _CODE_BLOCKS_SCHEMA),
    _f("asset_blocks", "entity_list", "Flat attachment blocks {id, position, asset_id, source_ids}.", False, True, False, (), _ASSET_BLOCKS_SCHEMA),
    _f("inclusion_blocks", "entity_list", "Flat cross-page fragment blocks {id, position, target_page_id, target_block_id, target_revision, source_ids}.", False, True, False, (), _INCLUSION_BLOCKS_SCHEMA),
)

FIELD_SPECS_BY_NAME: dict[str, FieldSpec] = {spec.name: spec for spec in FIELD_REGISTRY}
FIELD_COUNT = len(FIELD_REGISTRY)


def _schema_for_spec(spec: FieldSpec) -> Schema:
    """Compile a declarative FieldSpec into a strict JSON Schema property definition."""
    if spec.schema_override is not None:
        return {**spec.schema_override, "description": spec.description}
    if spec.kind == "const_int":
        return {"type": "integer", "const": SCHEMA_VERSION, "description": spec.description}
    if spec.kind == "positive_int":
        return {**positive, "description": spec.description}
    if spec.kind == "timestamp":
        return {
            "type": "string",
            "format": "date-time",
            "pattern": r"(Z|\+00:00)$",
            "description": spec.description,
        }
    if spec.kind == "date":
        return {"type": "string", "format": "date", "description": spec.description}
    if spec.kind == "enum":
        return {**choices(spec.enum_values), "description": spec.description}
    if spec.kind in {"scalar_str", "cited_str"}:
        return {**text, "description": spec.description}
    if spec.kind == "tag_list":
        tag_item: Schema = {
            "type": "string",
            "minLength": 1,
            "maxLength": TAG_MAX_LENGTH,
            "pattern": CANONICAL_TAG_PATTERN,
        }
        min_items = 0 if spec.allow_empty else 1
        return {**sequence(tag_item, min_items, spec.unique_items), "description": spec.description}
    if spec.kind in {
        "str_list",
        "cited_list",
        "anchored_step_list",
        "verification_list",
        "claim_list",
        "conflict_list",
        "relation_list",
    }:
        min_items = 0 if spec.allow_empty else 1
        return {**sequence(text, min_items, spec.unique_items), "description": spec.description}
    raise ValueError(f"Unsupported FieldSpec kind: {spec.kind!r}")


def is_canonical_tag(raw: str) -> bool:
    """Return True when a tag conforms to the canonical lowercase/CJK hyphenated slug style."""
    return 1 <= len(raw) <= TAG_MAX_LENGTH and bool(_CANONICAL_TAG_RE.match(raw))


def build_mcp_instructions(registry: Sequence[FieldSpec]) -> str:
    """Generate dynamic MCP contract instructions matching the active FIELD_REGISTRY."""
    return (
        f"Submit all {len(registry)} top-level fields defined in the active Horizontal-Vertical "
        "Weaving (连横合纵) flat v1 contract. Provide at least 1 canonical lowercase/CJK "
        "hyphenated tag (e.g. centos7, jenkins, jdk, 财务报销; call list_wiki_tags to reuse "
        "existing tags for cross-page correlation). Use source-backed facts with trailing "
        "[^source_id] citations. Use empty arrays or evidence-backed unknown only where the "
        "contract permits. Missing or extra fields, malformed tags, dangling references, "
        "fabricated facts or sources, and filler cause the entire submission to be rejected "
        "without creating a formal version. Correct the returned paths and reasons and resubmit."
    )


def build_page_schema(registry: Sequence[FieldSpec]) -> Schema:
    """Build the authoritative JSON Schema directly from FIELD_REGISTRY."""
    props = {spec.name: _schema_for_spec(spec) for spec in registry}
    schema = record(**props)
    schema["description"] = build_mcp_instructions(registry)
    return schema


MCP_CONTRACT_INSTRUCTIONS = build_mcp_instructions(FIELD_REGISTRY)
PAGE_SCHEMA: Schema = build_page_schema(FIELD_REGISTRY)
UNKNOWN_ALLOWED_FIELDS: tuple[str, ...] = tuple(
    spec.name for spec in FIELD_REGISTRY if spec.allow_unknown
)
EMPTY_ALLOWED_ARRAY_FIELDS: tuple[str, ...] = tuple(
    spec.name
    for spec in FIELD_REGISTRY
    if spec.allow_empty
    and spec.kind
    in {
        "str_list",
        "cited_list",
        "anchored_step_list",
        "verification_list",
        "claim_list",
        "conflict_list",
        "relation_list",
        "entity_list",
    }
)

validator = Draft202012Validator(PAGE_SCHEMA, format_checker=FormatChecker())


def _is_bare_placeholder(value: str) -> bool:
    """Return True when text is a bare unsupported unknown or filler placeholder."""
    normalized = " ".join(value.strip().lower().split())
    return normalized in _PLACEHOLDER_TOKENS


def _issue(path: str, reason: str) -> ValidationIssue:
    return {"path": path, "reason": reason}


def parse_cited_entry(raw: str) -> tuple[str, tuple[str, ...]] | None:
    """Parse '<body text> [^src-1,src-2]' into (body, unique_source_ids), or None if malformed."""
    match = _CITED_TAIL_RE.match(raw.strip())
    if not match:
        return None
    body = match.group("body").strip()
    refs_raw = [r.strip() for r in match.group("refs").split(",") if r.strip()]
    if not body or not refs_raw or len(refs_raw) != len(set(refs_raw)):
        return None
    return body, tuple(refs_raw)


def parse_anchored_step(raw: str) -> tuple[str, str, tuple[str, ...]] | None:
    """Parse '#<block_id> <purpose> [^src-id]' into (block_id, purpose, source_ids)."""
    cited = parse_cited_entry(raw)
    if cited is None:
        return None
    body, src_ids = cited
    match = _ANCHOR_PREFIX_RE.match(body)
    if not match:
        return None
    purpose = match.group("rest").strip()
    if not purpose:
        return None
    return match.group("block_id"), purpose, src_ids


def parse_verification_entry(raw: str) -> tuple[str, str, tuple[str, ...]] | None:
    """Parse '[documented|passed|failed] <method> => <expected> [^src-id]'."""
    cited = parse_cited_entry(raw)
    if cited is None:
        return None
    body, src_ids = cited
    match = _BRACKET_PREFIX_RE.match(body)
    if not match:
        return None
    status = match.group("tag").strip()
    detail = match.group("rest").strip()
    if status not in VERIFICATION_STATUSES or "=>" not in detail:
        return None
    left, right = detail.split("=>", 1)
    if not left.strip() or not right.strip():
        return None
    return status, detail, src_ids


def parse_claim_entry(raw: str) -> tuple[str, tuple[str, ...], str, tuple[str, ...]] | None:
    """Parse '[引文|观察|推断] #<blk-1> [#<blk-2> ...] <statement> [^src-id]'."""
    cited = parse_cited_entry(raw)
    if cited is None:
        return None
    body, src_ids = cited
    match = _BRACKET_PREFIX_RE.match(body)
    if not match:
        return None
    basis = match.group("tag").strip()
    if basis not in CLAIM_BASES:
        return None
    rest = match.group("rest").strip()
    block_ids: list[str] = []
    while rest.startswith("#"):
        m = _ANCHOR_PREFIX_RE.match(rest)
        if not m:
            break
        block_ids.append(m.group("block_id"))
        rest = m.group("rest").strip()
    if not block_ids or not rest or len(block_ids) != len(set(block_ids)):
        return None
    return basis, tuple(block_ids), rest, src_ids


def parse_conflict_entry(raw: str) -> tuple[str, str, tuple[str, ...]] | None:
    """Parse '[open|resolved] <description> [^s1,s2]' requiring >=2 unique sources."""
    cited = parse_cited_entry(raw)
    if cited is None:
        return None
    body, src_ids = cited
    if len(src_ids) < 2:
        return None
    match = _BRACKET_PREFIX_RE.match(body)
    if not match:
        return None
    status = match.group("tag").strip()
    desc = match.group("rest").strip()
    if status not in CONFLICT_STATUSES or not desc:
        return None
    return status, desc, src_ids


def parse_relation_entry(raw: str) -> tuple[str, str] | None:
    """Parse flat relation string '<registered_type>:<target_page_id>'."""
    match = _RELATION_RE.match(raw.strip())
    if not match:
        return None
    rel_type = match.group("rel_type")
    target_id = match.group("page_id")
    if rel_type not in REGISTERED_RELATION_TYPES or not target_id:
        return None
    return rel_type, target_id


def iter_all_blocks(page: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return all flat blocks across the 4 typed arrays sorted by position without mutation."""
    unified: list[dict[str, Any]] = []
    for field_name, kind in BLOCK_ARRAY_KINDS:
        for blk in page.get(field_name, []):
            unified.append({"kind": kind, **dict(blk)})
    unified.sort(key=lambda b: (int(b.get("position", 0)), str(b.get("id", ""))))
    return unified


def extract_all_block_ids(page: Mapping[str, Any]) -> set[str]:
    """Return the set of all stable block IDs declared across the 4 flat block arrays."""
    return {str(blk["id"]) for blk in iter_all_blocks(page)}


def extract_all_relations(page: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Return parsed (relation_type, target_page_id) tuples from flat relation strings."""
    parsed: list[tuple[str, str]] = []
    for raw in page.get("relations", []):
        pair = parse_relation_entry(str(raw))
        if pair is not None:
            parsed.append(pair)
    return parsed


def _check_source_ids(
    source_ids: Sequence[str],
    sources_by_id: Mapping[str, dict[str, Any]],
    path: str,
) -> list[ValidationIssue]:
    return [
        _issue(path, f"Dangling source_id {sid!r}: not defined in $.sources.")
        for sid in source_ids
        if sid not in sources_by_id
    ]


def _check_cited_body(body: str, allow_unknown: bool, path: str) -> list[ValidationIssue]:
    """Enforce unknown/placeholder policy on the text portion of a cited string."""
    unknown_match = _UNKNOWN_PREFIX_RE.match(body)
    if unknown_match:
        if not allow_unknown:
            return [
                _issue(
                    path,
                    f"Field at {path} does not permit 'unknown: ...'; only {list(UNKNOWN_ALLOWED_FIELDS)} allow unknown.",
                )
            ]
        detail = unknown_match.group("detail").strip()
        if not detail or _is_bare_placeholder(detail):
            return [
                _issue(
                    path,
                    "Evidence-backed 'unknown: <detail> [^src-id]' must explain checked material and why value is unknown.",
                )
            ]
        return []
    if _is_bare_placeholder(body):
        return [
            _issue(
                path,
                (
                    f"Unsupported bare placeholder/unknown value {body!r}. "
                    "Use 'unknown: <checked material and reason> [^src-id]' where permitted."
                ),
            )
        ]
    return []


def _validate_cross_references(page: Mapping[str, Any]) -> list[ValidationIssue]:
    """Validate flat citations, cross-references, uniqueness, unknown rules, and block order."""
    issues: list[ValidationIssue] = []

    # 1. Index sources & attachments with duplicate detection.
    sources_by_id: dict[str, dict[str, Any]] = {}
    for idx, src in enumerate(page["sources"]):
        sid = src["id"]
        if sid in sources_by_id:
            issues.append(_issue(f"$.sources[{idx}].id", f"Duplicate source id {sid!r}."))
        else:
            sources_by_id[sid] = src

    attachments_by_id: dict[str, dict[str, Any]] = {}
    for idx, att in enumerate(page["attachments"]):
        aid = att["asset_id"]
        if aid in attachments_by_id:
            issues.append(_issue(f"$.attachments[{idx}].asset_id", f"Duplicate attachment asset_id {aid!r}."))
        else:
            attachments_by_id[aid] = att

    # 2. Validate all 4 flat block arrays: >=1 total, global unique ID, unique position, refs.
    blocks_by_id: dict[str, dict[str, Any]] = {}
    seen_positions: set[int] = set()
    total_blocks = 0
    for field_name, kind in BLOCK_ARRAY_KINDS:
        for idx, blk in enumerate(page[field_name]):
            total_blocks += 1
            bid = blk["id"]
            pos = int(blk["position"])
            if bid in blocks_by_id:
                issues.append(_issue(f"$.{field_name}[{idx}].id", f"Duplicate block id {bid!r} across block arrays."))
            else:
                blocks_by_id[bid] = {"kind": kind, **blk}
            if pos in seen_positions:
                issues.append(_issue(f"$.{field_name}[{idx}].position", f"Duplicate block position {pos}."))
            else:
                seen_positions.add(pos)

            issues.extend(
                _check_source_ids(blk["source_ids"], sources_by_id, f"$.{field_name}[{idx}].source_ids")
            )
            if kind == "text" and _is_bare_placeholder(blk["text"]):
                issues.append(_issue(f"$.{field_name}[{idx}].text", f"Unsupported placeholder text {blk['text']!r}."))
            elif kind == "asset" and blk["asset_id"] not in attachments_by_id:
                issues.append(
                    _issue(
                        f"$.{field_name}[{idx}].asset_id",
                        f"Dangling asset_id {blk['asset_id']!r}: not defined in $.attachments.",
                    )
                )
            elif kind == "inclusion" and (
                blk["target_page_id"] == page["page_id"] and blk["target_revision"] == page["revision"]
            ):
                issues.append(
                    _issue(
                        f"$.{field_name}[{idx}]",
                        "Inclusion block cannot reference the same page_id and revision being submitted.",
                    )
                )

    if total_blocks < 1:
        issues.append(
            _issue(
                "$.text_blocks",
                "At least one block is required across text_blocks, code_blocks, asset_blocks, and inclusion_blocks.",
            )
        )

    # 3. Validate applicability flattened fields.
    issues.extend(
        _check_source_ids(page["applicability_source_ids"], sources_by_id, "$.applicability_source_ids")
    )
    if page["applicability_status"] == "unknown" and _is_bare_placeholder(page["applicability_description"]):
        issues.append(
            _issue(
                "$.applicability_description",
                "applicability_status='unknown' requires identifying checked material, source location, and reason.",
            )
        )
    elif page["applicability_status"] == "known" and _is_bare_placeholder(page["applicability_description"]):
        issues.append(
            _issue(
                "$.applicability_description",
                f"Unsupported bare placeholder {page['applicability_description']!r} when applicability_status='known'.",
            )
        )

    # 4. Validate every declarative FieldSpec dynamically.
    for spec in FIELD_REGISTRY:
        val = page[spec.name]
        if spec.kind == "scalar_str" and spec.name != "applicability_description":
            if _is_bare_placeholder(val):
                issues.append(
                    _issue(
                        f"$.{spec.name}",
                        f"Unsupported placeholder/unknown value {val!r} on $.{spec.name}.",
                    )
                )
        elif spec.kind == "tag_list":
            for idx, item in enumerate(val):
                if not is_canonical_tag(item) or _is_bare_placeholder(item):
                    issues.append(
                        _issue(
                            f"$.{spec.name}[{idx}]",
                            (
                                f"Invalid canonical tag {item!r}: must match {CANONICAL_TAG_PATTERN} "
                                f"(lowercase ASCII/digits/CJK, single hyphens, max {TAG_MAX_LENGTH} chars)."
                            ),
                        )
                    )
        elif spec.kind == "cited_str":
            parsed = parse_cited_entry(val)
            if parsed is None:
                issues.append(
                    _issue(
                        f"$.{spec.name}",
                        f"Field $.{spec.name} must end with unique source citation(s) '[^src-id]'.",
                    )
                )
            else:
                body, src_ids = parsed
                issues.extend(_check_cited_body(body, spec.allow_unknown, f"$.{spec.name}"))
                issues.extend(_check_source_ids(src_ids, sources_by_id, f"$.{spec.name}"))
        elif spec.kind == "cited_list":
            for idx, item in enumerate(val):
                parsed = parse_cited_entry(item)
                if parsed is None:
                    issues.append(
                        _issue(
                            f"$.{spec.name}[{idx}]",
                            "Cited fact must end with unique source citation(s) '[^src-id]'.",
                        )
                    )
                else:
                    body, src_ids = parsed
                    issues.extend(_check_cited_body(body, spec.allow_unknown, f"$.{spec.name}[{idx}]"))
                    issues.extend(_check_source_ids(src_ids, sources_by_id, f"$.{spec.name}[{idx}]"))
        elif spec.kind == "anchored_step_list":
            for idx, item in enumerate(val):
                step = parse_anchored_step(item)
                if step is None:
                    issues.append(
                        _issue(
                            f"$.{spec.name}[{idx}]",
                            "Step must match '#<block_id> <purpose> [^src-id]'.",
                        )
                    )
                else:
                    blk_id, purpose, src_ids = step
                    if blk_id not in blocks_by_id:
                        issues.append(
                            _issue(
                                f"$.{spec.name}[{idx}]",
                                f"Dangling block_id {blk_id!r}: not defined in page block arrays.",
                            )
                        )
                    issues.extend(_check_cited_body(purpose, False, f"$.{spec.name}[{idx}]"))
                    issues.extend(_check_source_ids(src_ids, sources_by_id, f"$.{spec.name}[{idx}]"))
        elif spec.kind == "verification_list":
            for idx, item in enumerate(val):
                chk = parse_verification_entry(item)
                if chk is None:
                    issues.append(
                        _issue(
                            f"$.{spec.name}[{idx}]",
                            "Verification entry must match '[documented|passed|failed] <method> => <expected> [^src-id]'.",
                        )
                    )
                else:
                    status, detail, src_ids = chk
                    issues.extend(_check_cited_body(detail, False, f"$.{spec.name}[{idx}]"))
                    src_errs = _check_source_ids(src_ids, sources_by_id, f"$.{spec.name}[{idx}]")
                    issues.extend(src_errs)
                    if status in {"passed", "failed"} and not src_errs:
                        has_exec = any(
                            sources_by_id[s]["kind"] in EXECUTION_RECORD_SOURCE_KINDS for s in src_ids
                        )
                        if not has_exec:
                            issues.append(
                                _issue(
                                    f"$.{spec.name}[{idx}]",
                                    f"Verification status {status!r} requires at least one execution-record source (observation, file, or email).",
                                )
                            )
        elif spec.kind == "claim_list":
            for idx, item in enumerate(val):
                clm = parse_claim_entry(item)
                if clm is None:
                    issues.append(
                        _issue(
                            f"$.{spec.name}[{idx}]",
                            "Claim must match '[引文|观察|推断] #<block_id> <statement> [^src-id]'.",
                        )
                    )
                else:
                    _, blk_ids, stmt, src_ids = clm
                    for bid in blk_ids:
                        if bid not in blocks_by_id:
                            issues.append(
                                _issue(
                                    f"$.{spec.name}[{idx}]",
                                    f"Dangling claim block_id {bid!r}: not defined in page block arrays.",
                                )
                            )
                    issues.extend(_check_cited_body(stmt, False, f"$.{spec.name}[{idx}]"))
                    issues.extend(_check_source_ids(src_ids, sources_by_id, f"$.{spec.name}[{idx}]"))
        elif spec.kind == "conflict_list":
            for idx, item in enumerate(val):
                cnf = parse_conflict_entry(item)
                if cnf is None:
                    issues.append(
                        _issue(
                            f"$.{spec.name}[{idx}]",
                            "Conflict must match '[open|resolved] <description> [^s1,s2]' with >=2 unique sources.",
                        )
                    )
                else:
                    _, desc, src_ids = cnf
                    issues.extend(_check_cited_body(desc, False, f"$.{spec.name}[{idx}]"))
                    src_errs = _check_source_ids(src_ids, sources_by_id, f"$.{spec.name}[{idx}]")
                    issues.extend(src_errs)
                    if not src_errs:
                        distinct_locs = {
                            (
                                sources_by_id[s]["kind"],
                                sources_by_id[s]["ref"],
                                sources_by_id[s]["locator"],
                            )
                            for s in src_ids
                        }
                        if len(distinct_locs) < 2:
                            issues.append(
                                _issue(
                                    f"$.{spec.name}[{idx}]",
                                    "Conflict must cite at least two distinct locatable sources.",
                                )
                            )
        elif spec.kind == "relation_list":
            for idx, item in enumerate(val):
                rel = parse_relation_entry(item)
                if rel is None:
                    issues.append(
                        _issue(
                            f"$.{spec.name}[{idx}]",
                            f"Relation must match '<registered_type>:<page_id>' with type in {list(REGISTERED_RELATION_TYPES)}.",
                        )
                    )
                else:
                    _, target_id = rel
                    if target_id == page["page_id"]:
                        issues.append(
                            _issue(f"$.{spec.name}[{idx}]", "Relation cannot target the page itself.")
                        )

    # 5. Initial revision changed_blocks rule.
    if page["revision"] == 1:
        expected_ids = set(blocks_by_id.keys())
        declared_ids = set(page["changed_blocks"])
        missing = sorted(expected_ids - declared_ids)
        extra = sorted(declared_ids - expected_ids)
        if missing:
            issues.append(
                _issue(
                    "$.changed_blocks",
                    f"Initial revision (revision=1) must list all block IDs in changed_blocks; missing: {missing}.",
                )
            )
        if extra:
            issues.append(
                _issue(
                    "$.changed_blocks",
                    f"Initial revision changed_blocks contains unknown block IDs: {extra}.",
                )
            )

    return issues


def validate_page(page: Any) -> list[ValidationIssue]:
    """Collect all structural, citation, and cross-reference errors for a flat v1 Wiki payload."""
    schema_errors = [_issue(error.json_path, error.message) for error in validator.iter_errors(page)]
    if schema_errors:
        return schema_errors
    return _validate_cross_references(page)


def validate_page_transition(
    page: Mapping[str, Any],
    previous_page: Mapping[str, Any],
    retired_block_ids: frozenset[str],
) -> list[ValidationIssue]:
    """Validate version sequence, changed_blocks deletion rules, and retired block ID immutability."""
    issues = validate_page(page)
    if issues:
        return issues

    transition_issues: list[ValidationIssue] = []
    if page["page_id"] != previous_page["page_id"]:
        transition_issues.append(
            _issue(
                "$.page_id",
                f"page_id {page['page_id']!r} does not match previous page_id {previous_page['page_id']!r}.",
            )
        )

    expected_revision = int(previous_page["revision"]) + 1
    if page["revision"] != expected_revision:
        transition_issues.append(
            _issue(
                "$.revision",
                f"Expected revision {expected_revision} based on previous {previous_page['revision']}, got {page['revision']}.",
            )
        )

    current_ids = extract_all_block_ids(page)
    previous_ids = extract_all_block_ids(previous_page)
    declared_changed = set(page["changed_blocks"])

    invalid_changed = sorted(declared_changed - (current_ids | previous_ids))
    if invalid_changed:
        transition_issues.append(
            _issue(
                "$.changed_blocks",
                f"changed_blocks contains IDs absent from both current and previous versions: {invalid_changed}.",
            )
        )

    unrecorded = sorted(((current_ids - previous_ids) | (previous_ids - current_ids)) - declared_changed)
    if unrecorded:
        transition_issues.append(
            _issue(
                "$.changed_blocks",
                f"Added or removed block IDs must appear in changed_blocks: {unrecorded}.",
            )
        )

    reused = sorted(current_ids & retired_block_ids)
    if reused:
        transition_issues.append(
            _issue("$.text_blocks", f"Removed block IDs cannot be reused: {reused}.")
        )

    return transition_issues


def build_contract_document() -> dict[str, Any]:
    """Return the active Horizontal-Vertical Weaving (连横合纵) flat v1 contract metadata."""
    return {
        "api_version": API_VERSION,
        "schema_version": SCHEMA_VERSION,
        "design_philosophy": "Horizontal-Vertical Weaving (连横合纵)",
        "field_count": FIELD_COUNT,
        "instructions": MCP_CONTRACT_INSTRUCTIONS,
        "rejection_consequences": (
            "Missing or extra fields, malformed tags, dangling citations or block anchors, "
            "duplicate IDs, unsupported bare unknown/filler values, or fabricated facts cause "
            "rejection of the entire submission without creating a formal version."
        ),
        "unknown_allowed_fields": list(UNKNOWN_ALLOWED_FIELDS),
        "empty_array_allowed_fields": list(EMPTY_ALLOWED_ARRAY_FIELDS),
        "non_empty_array_fields": ["search_phrases", "tags", "applicability_source_ids", "sources"],
        "tag_style_rules": {
            "pattern": CANONICAL_TAG_PATTERN,
            "max_length": TAG_MAX_LENGTH,
            "min_items": 1,
            "examples": ["centos7", "jenkins", "jdk", "rocky-linux-9", "财务报销", "入职流程"],
            "correlation_note": (
                "Every saved page syncs the dedicated page_tags index. Use find_pages_by_tags to "
                "find all pages sharing a tag (e.g. jenkins) and co-occurring tags, and call "
                "list_wiki_tags to reuse existing canonical tags."
            ),
        },
        "registered_relation_types": list(REGISTERED_RELATION_TYPES),
        "execution_record_source_kinds": sorted(EXECUTION_RECORD_SOURCE_KINDS),
        "citation_syntax": {
            "cited_str_and_list": "<fact text> [^src-id] (or [^s1,s2])",
            "context_conditions": "<self-evident condition> [^src-id] (e.g. 'centos7 [^s1]', '正式员工 [^s1]')",
            "evidence_backed_unknown": "unknown: <checked material and reason> [^src-id]",
            "anchored_steps": "#<block_id> <purpose> [^src-id]",
            "verification": "[documented|passed|failed] <method> => <expected> [^src-id]",
            "claims": "[引文|观察|推断] #<block_id> <statement> [^src-id]",
            "conflicts": "[open|resolved] <description> [^s1,s2]",
            "relations": "<registered_type>:<target_page_id>",
        },
        "field_registry": [
            {
                "name": spec.name,
                "kind": spec.kind,
                "allow_unknown": spec.allow_unknown,
                "allow_empty": spec.allow_empty,
                "description": spec.description,
            }
            for spec in FIELD_REGISTRY
        ],
        "schema": PAGE_SCHEMA,
    }
