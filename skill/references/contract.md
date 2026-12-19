# Memit v1 contract (anti-prior quick reference)

> The live contract from the `get_wiki_contract` MCP tool is always
> authoritative; this file records only what the tool output alone does not
> tell you. If `field_count` differs from 37, the contract has grown: read
> the new fields from the tool, never guess or reuse a cached list.

## Non-derivable rules (why submissions get rejected)

- **All fields are required; there are no optional fields.** Do not drop a
  field because the material seems silent — the array form `[]` (or a
  documented `unknown`, below) is how "the source records nothing" is
  expressed.
- **`unknown` is an evidence-backed exception, not a free pass.** Where the
  contract allows `unknown` (e.g. `applicability_status`), the field must
  state which materials were checked, their exact locations, and why they
  are insufficient. The manual's compatibility chapter listing OS versions
  but saying nothing about CPU architecture supports "the manual does not
  state the architecture". A bare "not found" (or `暂无` / `待定`),
  the same excuse pasted on several fields, or a fabricated source rejects
  the whole submission.
- **Flat only.** No nested objects, no grouping wrappers, no
  `blocks[].value` polymorphism. New fields arrive as one top-level
  `FieldSpec` row in `FIELD_REGISTRY` and flow automatically into
  validation, `/mcp` discovery, FTS5 indexing, and health checks.
- **Every fact string carries a trailing citation** `[^src-id]` (or
  `[^src-1,src-2]`) referencing an entry in the page's own `sources`
  array. Dangling citations (undeclared source ids) are structural
  rejections.
- **`passed`/`failed` verification entries must cite a real execution
  record** — an `observation`, `file`, or `email` source. A `documented`
  entry alone is not execution evidence.
- **`claims` must reference a block id of this version**; `conflicts`
  must cite at least two independently locatable sources.
- **`steps` reference block ids**: `#<block_id> <purpose> [^src-id]`, and
  the block must exist in this version's block arrays.
- **Tags are canonical free-form slugs**: lowercase ASCII/digits/Chinese,
  single `-` separators, 1-48 chars, deduplicated, at least one
  (`centos7`, `jenkins`, `财务报销`). Tags drive permission rules, the
  knowledge graph (`shared_tag` edges), and version-conflict detection
  (e.g. `centos7` vs `centos8`).
- **Block identity**: ids are globally unique across all four block arrays;
  a moved block keeps its id; a removed id is never reused. `position`
  (positive integer, unique) sets reading order.
- **`quality_score` is server-owned**: submit `-1` as the placeholder; the
  server-side scorer overwrites it when the Decisions API is available.
- **Chinese enum values are accepted and normalized** for `page_kind`,
  `update_reason`, and block `role` — but submit canonical English values
  when you know them.

## Rejection consequences

Structural validation reports every bad path (missing, extra, invalid,
malformed tag, dangling citation). The LLM content review then rejects
fabricated values, false evidence, or perfunctory filler — the whole
submission fails, no version is created. The response names the fields,
reasons, and materials needed; fix and resubmit. Never resubmit an
identical rejected payload.
