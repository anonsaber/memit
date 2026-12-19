# Structured Data (v1 Flat Contract) — Pointers

The authoritative, always-current contract is served live: connect to `POST /mcp` and call `get_wiki_contract` (or read `GET /` discovery metadata). Source of truth in code: `src/wiki/contract.ts::FIELD_REGISTRY` with `SCHEMA_VERSION = 1`. This file records only what code and live discovery cannot tell you, plus stable entrypoints. If anything here disagrees with the live contract, the live contract wins.

## Stable entrypoints

- **External MCP (auto-latest)**: `POST /mcp` — unversioned; `initialize`, `tools/list`, and `get_wiki_contract` advertise the active API version, `schema_version`, dynamic `field_count`, full field specs, enums, citation syntax, tag rules, and rejection consequences.
- **Internal HTTP API (versioned)**: `/api/v1/*` — page reads (`?fields=...`), `diff`, `impact`, `tags`, `sources/pages`, `assets` (with optional PDF `extract_page`).
- **Health / discovery**: `GET /v1/health`; `GET /` (JSON for `Accept: */*`, bilingual landing page for browsers). Every response carries `X-Memit-API-Version` / `X-Memit-Schema-Version`.

## Design invariants (not derivable from any single field spec)

1. **Flat v1, zero nesting**: every registered top-level field is a scalar or a 1-level array/object; no 2nd-level grouping, no 3rd-level polymorphic `blocks[].value` wrappers, no optional fields (37 required; count grows only by adding one `FieldSpec` line to `FIELD_REGISTRY`, which automatically updates JSON Schema validation, `/mcp` discovery, field counts, citation checks, FTS5 indexing, and health scans).
2. **`tags` is the vertical-weaving core**: free-style canonical slugs (`^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$`, 1–48 chars, deduplicated, ≥1 per page) drive cross-page lookup, authorization rules (`AccessRule.tags`), versioned tag-conflict detection, and automatic `shared_tag` graph edges.
3. **Chinese input normalization**: enum-valued fields (`page_kind`, `update_reason`, block `role`) accept Chinese motive names and normalize them to canonical English values.
4. **Citation discipline**: the 8 flat cited-facts/analysis arrays require `[^src-id]` citations to declared `sources`; `verification` entries marked `passed`/`failed` must cite an execution-record source (`observation`, `file`, or `email`); `claims` reference block IDs in the same version; `conflicts` require ≥2 distinct locatable sources.
5. **Block identity**: block `id`s are globally unique across all four block arrays, never reused after removal; `position` defines reading order; `inclusion_blocks` are permission-checked on both submit and read, and stable fragment references resolve against the referenced version, reporting missing anchors or applicability conflicts instead of falling back to unrelated content.
6. **`quality_score`**: finite decimal in `[0, 100]` or `-1` (client placeholder); the server-side scorer overwrites `-1` when the Decisions API is available.
7. **"Unknown" discipline**: where a field allows `unknown`, it must identify the checked material, its exact source location, and why the value cannot be established — never a bare "not found".

## Field-level questions

For any field's exact type, enum values, or constraints, call `get_wiki_contract` — do not consult a static copy (including this file).
