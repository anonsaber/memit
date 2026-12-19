# Structured Data (v1 Horizontal-Vertical Weaving / 连横合纵 37-Field Flat Contract)

This specification defines the `schema_version = 1` converged universal flat Wiki version contract.

## Design Philosophy: Horizontal-Vertical Weaving (连横合纵)

Memit is designed for AI agents and both technical and non-technical knowledge workers (operations, engineering, HR, finance, legal, product, and personal knowledge). Its data model follows two complementary principles called **Horizontal-Vertical Weaving (连横合纵)**, governed by the **flat-first First Principle** (no nested structures unless strictly unavoidable and personally approved):

1. **Horizontal Flattening (连横 — Converged 37-Field Single-Level Plane)**:
   - Every piece of page metadata and structured evidence sits on a single top-level plane registered in `FIELD_REGISTRY` (currently 37 converged, zero-overlap, domain-agnostic required fields (including quality_score)).
   - There are no optional fields, no 2nd-level grouping objects, no 3rd-level polymorphic `blocks[].value` wrappers, and no domain-locked mandatory fields.
   - Adding a new universal mandatory field requires adding one `FieldSpec` line to `FIELD_REGISTRY`, automatically updating JSON Schema validation, `/mcp` auto-discovery, dynamic field counts, citation checks, FTS5 indexing, and health scans.
2. **Vertical Weaving (合纵 — First-Class `tags` Correlation & Graph Weaving)**:
   - `tags` (always plural `tags`) is the core vertical-weaving top-level field: AI agents are free to invent any software, environment, project, business, or topic tag (such as `centos7`, `jenkins`, `jdk`, `rocky-linux-9`, `财务报销`, `入职流程`), provided every tag conforms to one strict canonical slug style (`^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$`, length 1–48, deduplicated, at least 1 tag per page).
   - `tags` simultaneously drives four capabilities: (1) free-style labeling & environment/project context, (2) indexed cross-page lookup (`page_tags` -> `find_pages_by_tags`, `list_wiki_tags`, co-occurring `related_tags`), (3) authorization rules (`AccessRule.tags`), and (4) automatic versioned tag conflict detection during fragment resolution (e.g. `centos7` vs `centos8`, `rocky-linux-9` vs `rocky-linux-10`) plus automatic `shared_tag` edges in `get_wiki_graph`.

## Endpoints and Versioning

- **External MCP (Streamable HTTP, auto-latest)**: `POST /mcp` — stable unversioned entrypoint that always serves and auto-advertises the latest active API version, `schema_version`, dynamic `field_count`, and full contract during `initialize`, `tools/list`, and `get_wiki_contract`.
- **Internal HTTP API (explicitly versioned)**: `/api/v1/*` (including `GET /api/v1/pages/{page_id}?fields=...`, `GET /api/v1/pages/{page_id}/diff?from=1&to=2`, `GET /api/v1/pages/{page_id}/impact`, `GET /api/v1/tags`, `GET /api/v1/tags/pages?tags=jenkins,jdk&match=all`, `GET /api/v1/sources/pages?ref=...&locator=...`, and `GET /api/v1/assets/{asset_id}?page_id=...&locator=page+7&extract_page=true`).
- **Versioned Health Probe**: `GET /v1/health`.
- **Root Discovery Metadata**: `GET /` (for API clients with `Accept: */*`, exposes `api_version`, `schema_version`, `field_count`, deployed `build` commit metadata, and all endpoints; browsers with `Accept: text/html` receive the bilingual landing page).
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

## 2. Subject, discovery, and canonical `tags` (7 flat fields)

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| title | string | Independently recognizable topic title. |
| page_kind | enum[] | Page motives: why the page exists; at least one, several may apply. One of question, requirement, research, evidence, analysis, discussion, draft, conclusion, phenomenon, decision, experience, guide, record, idea, definition, specification, retrospective, hypothesis, archive, troubleshooting, configuration. Chinese motive names are accepted and normalized to these canonical values. |
| language | string | Primary language tag, such as `zh-CN`. |
| summary | string | One to three sentences summarizing the topic, purpose, problem, and conclusion. |
| search_phrases | string array | User-oriented search questions, aliases, and abbreviations (deduplicated, at least one). |
| categories | string array | Registered category identifiers for taxonomy and authorization (empty array allowed). |
| tags | canonical tag array | **Core vertical-weaving field**: at least 1 deduplicated canonical free-style tag covering tools, environments, projects, or business topics (e.g. `centos7`, `jenkins`, `jdk`, `rocky-linux-9`, `财务报销`). Must match `^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$` (length 1–48). Indexed in `page_tags` for cross-page discovery, co-occurrence, `shared_tag` graph edges, and fragment version-conflict detection. |

## 3. Applicability (3 flat fields)

| Field | Type | Unknown allowed | Purpose and constraints |
| --- | --- | --- | --- |
| applicability_status | enum | yes (`unknown`) | `known` or `unknown`. |
| applicability_description | string | with evidence | Scope boundary description when `known`; when `unknown`, must identify checked material, source location and why scope cannot be established. |
| applicability_source_ids | string array | - | At least one unique source ID declared in `sources`. |

## 4. Flat cited evidence and analysis arrays (8 flat string arrays)

Every entry in these 8 converged, domain-agnostic top-level `string[]` fields MUST end with one or more declared source citations `[^src-id]` or `[^src-1,src-2]`. Empty arrays `[]` mean the source material records no items in that category.

- **Standard cited facts (4 fields)**:
  - `symptoms`: Observable phenomena, triggering cues, and verbatim error text, codes, or reference clauses.
  - `prerequisites`: Conditions required before acting, dependencies, involved objects/roles, and required permissions or approvals.
  - `constraints`: Explicit restrictions, exclusions, unsupported combinations, pitfalls, and failure modes.
  - `decisions`: Chosen approaches/policies, considered alternatives, tradeoffs, and rationale.
- **Anchored steps (1 field)**:
  - `steps`: Ordered execution, configuration, or recovery steps — format `#<block_id> <purpose> [^src-id]`, where `<block_id>` must exist in the version's block arrays.
- **Verification checks (1 field)**:
  - `verification`: Format `[documented|passed|failed] <method> => <expected> [^src-id]`. `passed` and `failed` must cite at least one execution-record source (`observation`, `file`, or `email`).
- **Claims (1 field)**:
  - `claims`: Format `[quote|observation|inference] #<block_id> <statement> [^src-id]`, referencing at least one block ID in this version.
- **Conflicts (1 field)**:
  - `conflicts`: Format `[open|resolved] <description> [^src-1,src-2]`, requiring at least two distinct locatable sources.

## 5. Relationships and maintenance (6 flat fields)

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| relations | string array | Flat explicit relation strings `"<registered_type>:<target_page_id>"` (e.g. `"depends_on:page-rocky9-crb"`). Deduplicated; self-relation forbidden. |
| changed_blocks | string array | Added, changed or removed block IDs (deduplicated). Initial submission (`revision=1`) lists all block IDs; deleted IDs must exist in the previous version. |
| update_reason | enum | One of create, new_material, correction, environment_change, relation_maintenance or metadata_maintenance. Chinese values are accepted and normalized. |
| review_by | date | Estimated validity date (`YYYY-MM-DD`) presented to readers without requiring reminders. |
| review_basis | string | Basis for `review_by` and triggers/events requiring re-verification. |
| quality_score | number | Evidence & quality score: a finite decimal in `[0, 100]`, or `-1`. Clients typically submit `-1` as the required placeholder; the server-side scorer overwrites it with the real score whenever available (`-1` remains only when the Decisions API is unavailable). |

## 6. Flat 1-level core entities (6 arrays, zero multi-level nesting)

- `sources` (at least 1): `{ id, kind, ref, locator }` — `kind` in `email|file|web|observation|wiki_revision`; unique `id`; use `"全文"` for an entire record.
- `attachments` (empty allowed): `{ asset_id, media_type, caption }` — unique `asset_id`.
- `text_blocks`: `{ id, position, role, text, source_ids }` — `role` in `source|summary|observation|inference` (Chinese role names accepted and normalized).
- `code_blocks`: `{ id, position, language, code, source_ids }`.
- `asset_blocks`: `{ id, position, asset_id, source_ids }` — `asset_id` must exist in `attachments`.
- `inclusion_blocks`: `{ id, position, target_page_id, target_block_id, target_revision, source_ids }` — server checks target existence, anchor existence, and caller read permission on both submit and read.

Across `text_blocks`, `code_blocks`, `asset_blocks`, and `inclusion_blocks`:
- At least 1 block total is required.
- Block `id` values are globally unique across all four arrays; a moved block retains its `id`, and a removed `id` cannot be reused.
- Block `position` values are positive integers unique within the version, defining reading order.

## MCP auto-discovery before the first submission

Connecting to `/mcp` dynamically publishes the latest active API/schema version, `FIELD_REGISTRY` field count (`37`), canonical `tags` style rules (`centos7`, `jenkins`, `jdk`, etc.), flat citation syntax, allowed `unknown` fields, allowed empty arrays, and rejection consequences.
