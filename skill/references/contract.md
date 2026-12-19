# Memit v1 contract (condensed reference)

> Mirror of `docs/default-en/STRUCTURED_DATA.md` in the Memit repository
> (`schema_version = 1`, 37 fields). The live contract returned by the
> `get_wiki_contract` MCP tool always wins over this file. If the field
> count there is larger than 37, the contract has grown: read the new
> fields from the tool output, do not guess them.

## Design: Horizontal-Vertical Weaving (连横合纵)

- **连横 (horizontal):** all page metadata and structured evidence lie flat
  on one top level. 37 required fields, zero semantic overlap, no optional
  fields, no second-level grouping objects, no third-level polymorphic
  `blocks[].value`. A new mandatory field is one added `FieldSpec` row in
  `FIELD_REGISTRY`; it then flows automatically into JSON Schema
  validation, `/mcp` contract discovery, FTS5 indexing, and health checks.
- **合纵 (vertical):** the plural `tags` field is the single vertical
  thread. It carries free classification, cross-page lookup (via the
  `page_tags` index), permission matching, version-tag conflict detection
  (e.g. `centos7` vs `centos8`), and graph edges (`shared_tag`).

## The 37 fields

### 1. Version and permission (7 scalars)

| Field | Type | Notes |
| --- | --- | --- |
| `schema_version` | integer | Contract version, fixed `1` for v1. |
| `page_id` | string | Stable page identifier; survives renames. |
| `revision` | positive integer | Starts at 1, increments per update. |
| `recorded_at` | timestamp | UTC (`Z` or `+00:00`), declared by the agent. |
| `actor_id` | string | Submitter id; must match the authenticated identity. |
| `policy_ref` | string | Permission-policy reference; enforced on reads, history, references, and tag queries. |
| `change_note` | string | What changed and on what basis; on creation, why the page exists. |

### 2. Topic, retrieval, canonical tags (7 flat fields)

| Field | Type | Notes |
| --- | --- | --- |
| `title` | string | Self-identifying topic title. |
| `page_kind` | enum[] | Page motives, at least one, several may apply: `question` / `requirement` / `research` / `evidence` / `analysis` / `discussion` / `draft` / `conclusion` / `phenomenon` / `decision` / `experience` / `guide` / `record` / `idea` / `definition` / `specification` / `retrospective` / `hypothesis` / `archive` / `troubleshooting` / `configuration`. Chinese motive names are accepted and normalized server-side. |
| `language` | string | Primary language tag, e.g. `zh-CN`. |
| `summary` | string | 1-3 sentences: topic, purpose, problem, and conclusion. This is where "why this was saved" and "what problem it solves" live. |
| `search_phrases` | string[] | User-facing search questions, aliases, abbreviations. Deduplicated, at least 1. |
| `categories` | string[] | Classification labels, also used by permission policy. May be `[]`. |
| `tags` | tag[] | **Core vertical field.** At least 1 deduplicated canonical free tag: lowercase ASCII/digits/Chinese, single `-` separators, length 1-48, pattern `^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$`. Examples: `centos7`, `jenkins`, `jdk`, `rocky-linux-9`, `财务报销`. |

### 3. Applicability (3 flat fields)

| Field | Type | `unknown` allowed | Notes |
| --- | --- | --- | --- |
| `applicability_status` | enum | yes (`unknown`) | `known` or `unknown`. |
| `applicability_description` | string | with evidence | When `known`: the applicability boundary. When `unknown`: which materials were checked, their exact locations, and why no judgement is possible. |
| `applicability_source_ids` | string[] | - | At least 1 deduplicated id from this version's `sources`. |

### 4. Evidence-cited fact arrays (8 pure string arrays)

Every string must end with a trailing citation `[^src-id]` or
`[^src-1,src-2]` referencing an entry in this version's `sources`. Empty
arrays `[]` are allowed where the material has no record.

- `symptoms` — observable phenomena, trigger context, verbatim error text, error codes, exact reference clauses.
- `prerequisites` — preconditions, dependencies, involved people/roles, required permissions or approvals.
- `constraints` — explicit limits, exclusions, unsupported combinations, common pitfalls and failure modes.
- `decisions` — chosen approach / rule, alternatives considered, trade-offs and reasons.
- `steps` — ordered actions, config, or rollback steps. Format: `#<block_id> <step purpose> [^src-id]`; `<block_id>` must exist in this version's block set.
- `verification` — format: `[documented|passed|failed] <method> => <expected result> [^src-id]`. `passed`/`failed` must cite at least one real execution record (`observation`, `file`, or `email` source).
- `claims` — format: `[quote|observation|inference] #<block_id> <conclusion> [^src-id]`; must cite at least one block id of this version.
- `conflicts` — format: `[open|resolved] <disagreement> [^src-1,src-2]`; must cite at least 2 independently locatable sources.

### 5. Relations and maintenance (6 flat fields)

| Field | Type | Notes |
| --- | --- | --- |
| `relations` | string[] | Flat explicit relations `"<registered-type>:<target-page_id>"`, e.g. `"depends_on:page-rocky9-crb"`. Deduplicated, no self-reference. Registered types: `depends_on`, `supersedes`, `relates_to`, `part_of`, `conflicts_with`, `duplicates`, `references`, `causes`, `mitigates`. |
| `changed_blocks` | string[] | Added/modified/deleted stable block ids (deduplicated). Revision 1 lists all block ids; a deleted id must exist in the previous version. |
| `update_reason` | enum | `create` / `new_material` / `correction` / `environment_change` / `relation_maintenance` / `metadata_maintenance` (Chinese values accepted and normalized) |
| `review_by` | date | Expected shelf-life date (`YYYY-MM-DD`). Shown to readers; no reminders are ever sent. |
| `review_basis` | string | Basis for the shelf-life estimate and the conditions/events that should trigger re-verification. |
| `quality_score` | number | Evidence & quality score: a finite decimal in `[0, 100]`, or `-1`. Clients typically submit `-1` as the required placeholder; the server-side scorer overwrites it with the real score whenever available (`-1` remains only when the Decisions API is unavailable). |

### 6. Single-level entity arrays (6 arrays, no nesting)

- `sources` (at least 1): `{ id, kind, ref, locator }`. `kind` is
  `email` | `file` | `web` | `observation` | `wiki_revision`. `id` unique.
  Use `"全文"` as locator when citing a whole record.
- `attachments` (may be `[]`): `{ asset_id, media_type, caption }`.
  `asset_id` unique.
- `text_blocks`: `{ id, position, role, text, source_ids }`. `role` is
  `source` | `summary` | `observation` | `inference` (Chinese role names accepted and normalized).
- `code_blocks`: `{ id, position, language, code, source_ids }`.
- `asset_blocks`: `{ id, position, asset_id, source_ids }`. `asset_id`
  must exist in `attachments`.
- `inclusion_blocks`: `{ id, position, target_page_id, target_block_id,
  target_revision, source_ids }`. The server verifies at submit and read
  time that the target page exists, the anchor exists, and the reader may
  read it.

Shared block rules: the four block arrays together hold at least 1 block.
Block `id` is globally unique across all four arrays; a moved block keeps
its `id`; a removed `id` is never reused. `position` is a positive integer,
unique within the version, and sets reading order.

## The `unknown` rule (evidence-backed, per field)

`unknown` (and equivalents such as `暂无`, `待定`, `未找到`) is an
explicitly allowed per-field exception, not a free pass. A field carrying
it must explain: which materials were checked, their exact locations, and
why they are insufficient to determine the value. Example: the manual's
compatibility chapter was checked, but it lists supported OS versions and
says nothing about CPU architecture — that supports "the manual does not
state the architecture". Simply claiming "not found", using the same reason
on multiple fields, or fabricating a source is rejected.

## Rejection consequences

Structural validation reports every bad path (missing, extra, invalid,
malformed tag, dangling citation). The LLM review then checks content:
fabricated values, false evidence, or perfunctory placeholder text rejects the
whole submission — no version is created. The response states the fields,
reasons, and materials needed; fix them and resubmit.

## Discovery

After connecting to `/mcp`, the service description and tool discovery
automatically publish the current API/schema version, `field_count`,
canonical tag rules, citation syntax, fields that may be `unknown` or
empty, and the rejection consequences — before any submission.
