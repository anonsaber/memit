# Structured Data (v1 Horizontal-Vertical Weaving / 连横合纵 Flat Contract)

This specification defines the `schema_version = 1` declarative universal flat Wiki version contract.

## Design Philosophy: Horizontal-Vertical Weaving (连横合纵)

Memit is designed for AI agents and both technical and non-technical knowledge workers (operations, engineering, HR, finance, legal, product, and personal knowledge). Its data model follows two complementary principles called **Horizontal-Vertical Weaving (连横合纵)**:

1. **Horizontal Flattening (连横 — Unified Single-Level Plane)**:
   - Every piece of page metadata and structured evidence sits on a single top-level plane registered in `FIELD_REGISTRY` (currently 51 universal domain-agnostic required fields).
   - There are no optional fields, no 2nd-level grouping objects, no 3rd-level polymorphic `blocks[].value` wrappers, and no domain-locked (e.g. ops-only) mandatory fields.
   - Adding a new universal mandatory field requires adding one `FieldSpec` line to `FIELD_REGISTRY`, automatically updating JSON Schema validation, `/mcp` auto-discovery, dynamic field counts, citation checks, FTS5 indexing, and health scans.
2. **Vertical Weaving (合纵 — Strong Cross-Page Tag & Graph Correlation)**:
   - `tags` is a special mandatory first-class top-level field: AI agents are free to invent any software, system, business, or domain tag (such as `centos7`, `jenkins`, `jdk`, `rocky-linux-9`, `财务报销`, `入职流程`), as long as every tag obeys one strict canonical slug style (`^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$`, length 1–48, deduplicated, at least 1 tag per page).
   - Every saved page atomically syncs a dedicated relational `page_tags` index so any agent or user can retrieve **all readable pages sharing a tag** (e.g. every page that uses `jenkins`), discover **co-occurring related tags** (e.g. `jdk`, `centos7`), browse existing canonical tags before inventing new ones (`list_wiki_tags`), and traverse both explicit typed `relations` and automatic `shared_tag` edges in the knowledge graph (`get_wiki_graph`) alongside stable fragment `inclusion_blocks`.

## Endpoints and Versioning

- **External MCP (Streamable HTTP, auto-latest)**: `POST /mcp` — stable unversioned entrypoint that always serves and auto-advertises the latest active API version, `schema_version`, dynamic `field_count`, and full contract during `initialize`, `tools/list`, and `get_wiki_contract`.
- **Internal HTTP API (explicitly versioned)**: `/api/v1/*` (including `/api/v1/tags` and `/api/v1/tags/pages`).
- **Versioned Health Probe**: `GET /v1/health`.
- **Root Discovery Metadata**: `GET /` (exposes `api_version`, `schema_version`, `field_count`, deployed `build` commit metadata, and all endpoints).
- Every HTTP response carries `X-Memit-API-Version: v1` and `X-Memit-Schema-Version: 1`.

## 1. Version and permissions (7 scalar fields)

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| schema_version | integer | Contract version (`1`), used to interpret history. |
| page_id | string | Stable page identifier retained across renames and revisions. |
| revision | positive integer | Per-page version starting at 1. Updates declare `base_revision` to prevent concurrent overwrites. |
| recorded_at | timestamp | Agent-declared UTC timestamp (`Z` or `+00:00`). |
| actor_id | string | Writer's stable identifier, matching the authenticated identity. |
| policy_ref | string | Reference to the authorized permission policy. Historical views, fragments, and tag queries enforce read permissions. |
| change_note | string | Changes and supporting rationale, or the reason for initial creation. |

## 2. Subject, discovery, and canonical tags (10 flat fields)

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| title | string | Independently recognizable topic title. |
| page_kind | enum | Primary purpose: 安装, 排障, 配置, 决策, 参考, 项目记录, 流程, 指南 or 规范. |
| language | string | Primary language tag, such as `zh-CN`. |
| purpose | string | Problem addressed or reason for recording. |
| summary | string | One to three sentences describing the topic, problem, or conclusion. |
| aliases | string array | Previous names, abbreviations and documented alternatives (empty array allowed). |
| search_phrases | string array | User-oriented search questions (deduplicated, at least one). |
| projects | string array | Applicable or affected projects/initiatives (empty array allowed). |
| categories | string array | Registered category identifiers (empty array allowed). |
| tags | canonical tag array | **Special vertical-weaving field**: at least 1 deduplicated canonical free-style tag (e.g. `centos7`, `jenkins`, `jdk`, `财务报销`). Must match `^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$` (lowercase ASCII/digits/CJK, single hyphen separators, length 1–48, no uppercase/spaces/underscores/`#`). Indexed in `page_tags` for cross-page discovery and co-occurrence correlation. |

## 3. Universal applicability and context conditions (4 flat fields)

These four flat fields work uniformly for technical systems, business workflows, policies, and personal guides without forcing irrelevant domain-specific columns:

| Field | Type | Unknown allowed | Purpose and constraints |
| --- | --- | --- | --- |
| applicability_status | enum | yes (`unknown`) | `known` or `unknown`. |
| applicability_description | string | with evidence | Scope description when `known`; when `unknown`, must identify checked material, source location and why scope cannot be established. |
| applicability_source_ids | string array | - | At least one unique source ID declared in `sources`. |
| context_conditions | cited string array | no | Self-evident applicability/context conditions ending with `[^src-id]` (e.g. `centos7 [^s1]`, `Rocky Linux 9 [^s1]`, `中国大陆正式员工 [^s1]`; write natural values directly without synthetic `<dimension>:` prefixes). Empty array allowed when no specific conditions apply; fragment resolution detects version or condition conflicts automatically. |

## 4. Flat cited evidence and analysis arrays (18 flat string arrays)

Every entry in these 18 universal top-level `string[]` fields MUST end with one or more declared source citations `[^src-id]` or `[^src-1,src-2]`. Empty arrays `[]` mean the source material records no items in that category.

- **Standard cited facts (13 fields)**:
  - `symptoms`: Observable phenomena, issue cues, or triggering conditions.
  - `error_messages`: Verbatim error text, status codes, or exact reference codes/clauses.
  - `components`: Involved systems, tools, packages, roles, teams, or entities.
  - `prerequisites`: Conditions required before execution or action.
  - `dependencies`: Upstream/downstream dependencies, versions, or required input materials.
  - `required_access`: Permissions, accounts, approvals, or credentials required.
  - `configuration`: Key settings, parameters, policy rules, or thresholds and their rationale.
  - `failure_modes`: Common pitfalls, failure modes, and exception behaviors.
  - `constraints`: Explicit limits, exclusions, and unsupported combinations.
  - `decisions`: Chosen approaches/policies and their rationale.
  - `alternatives`: Considered alternatives and tradeoffs.
  - `open_questions`: Specific unanswered questions remaining in the source material.
  - `review_triggers`: Events, policy updates, or upstream changes prompting re-verification.
- **Anchored steps (2 fields)**: `steps`, `rollback` — format `#<block_id> <purpose> [^src-id]`, where `<block_id>` must exist in the version's block arrays.
- **Verification checks (1 field)**: `verification` — format `[documented|passed|failed] <method> => <expected> [^src-id]`. `passed` and `failed` must cite at least one execution-record source (`observation`, `file`, or `email`).
- **Claims (1 field)**: `claims` — format `[引文|观察|推断] #<block_id> <statement> [^src-id]`, referencing at least one block ID in this version.
- **Conflicts (1 field)**: `conflicts` — format `[open|resolved] <description> [^src-1,src-2]`, requiring at least two distinct locatable sources.

## 5. Relationships and maintenance (6 flat fields)

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| relations | string array | Flat explicit relation strings `"<registered_type>:<target_page_id>"` (e.g. `"depends_on:page-rocky9-crb"`). Deduplicated; self-relation forbidden. |
| changed_blocks | string array | Added, changed or removed block IDs (deduplicated). Initial submission (`revision=1`) lists all block IDs; deleted IDs must exist in the previous version. |
| update_reason | enum | One of 建页, 新资料, 纠错, 环境变化, 关系整理 or 元数据维护. |
| affected_pages | string array | Pages known to be affected and needing reference checks. |
| review_by | date | Estimated validity date (`YYYY-MM-DD`) presented to readers without requiring reminders. |
| review_basis | string | Reason for the estimate (release cycle, policy review schedule, etc.). |

## 6. Flat 1-level core entities (6 arrays, zero multi-level nesting)

- `sources` (at least 1): `{ id, kind, ref, locator }` — `kind` in `email|file|web|observation|wiki_revision`; unique `id`; use `"全文"` for an entire record.
- `attachments` (empty allowed): `{ asset_id, media_type, caption }` — unique `asset_id`.
- `text_blocks`: `{ id, position, role, text, source_ids }` — `role` in `原文|摘要|观察|推断`.
- `code_blocks`: `{ id, position, language, code, source_ids }`.
- `asset_blocks`: `{ id, position, asset_id, source_ids }` — `asset_id` must exist in `attachments`.
- `inclusion_blocks`: `{ id, position, target_page_id, target_block_id, target_revision, source_ids }` — server checks target existence, anchor existence, and caller read permission on both submit and read.

Across `text_blocks`, `code_blocks`, `asset_blocks`, and `inclusion_blocks`:
- At least 1 block total is required.
- Block `id` values are globally unique across all four arrays; a moved block retains its `id`, and a removed `id` cannot be reused.
- Block `position` values are positive integers unique within the version, defining reading order.

## MCP auto-discovery before the first submission

Connecting to `/mcp` dynamically publishes the latest active API/schema version, `FIELD_REGISTRY` field count, canonical tag style rules (`centos7`, `jenkins`, `jdk`, etc.), flat citation syntax, allowed `unknown` fields, allowed empty arrays, and rejection consequences:

> “Submit all <N> top-level fields defined in the active Horizontal-Vertical Weaving (连横合纵) flat v1 contract. Use canonical lowercase/CJK hyphenated free-style tags (at least 1, e.g. centos7, jenkins, jdk; check list_wiki_tags to reuse existing tags). Use source-backed facts with trailing `[^source_id]` citations. Use empty arrays or evidence-backed `unknown` only where the contract permits. Missing or extra fields, malformed tags, dangling references, fabricated facts or sources, and filler cause the entire submission to be rejected without creating a formal version. Correct the returned paths and reasons and resubmit.”
