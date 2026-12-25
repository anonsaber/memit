# Using an existing Memit (MCP, HTTP API, email)

> Base URL in the examples below is `https://memit.example.workers.dev`.
> Replace it with the deployment's real URL. All MCP calls go to
> `POST /mcp` (Streamable HTTP, JSON-RPC 2.0). The internal HTTP API lives
> under `/api/v1/`.

## 1. Connect

1. `GET /` — for API clients (Accept `*/*`) returns `service`, `api_version`, `schema_version`,
   `field_count`, `build` (commit), and the endpoint map. A browser (Accept
   `text/html`) instead receives the bilingual landing page. If this fails,
   the deployment is down or the URL is wrong; stop and fix that first.
2. `GET /v1/health` — `status: ok`, plus a contract self-check:
   `probe_error_count` is 0 when healthy (it is the deviation from the
   expected error count for an empty page), `probe_expected_error_count`
   is that expected count (equal to the field count), `contract_self_check`
   is `pass`/`fail`, and `probe_ms` is the handler time.
3. MCP `initialize`, then `tools/list`. The service description publishes
   the active contract version and field count.
4. `get_wiki_contract` — read the full live contract before any write.
5. `whoami` — confirm `actor_id`, `authenticated`, `roles`, `is_admin`,
   `email`, `email_verified`, `verification_notice`, `display_name`,
   `provider`, and the `source_ip` the server sees (permission rules may
   match on it). Unverified local accounts (`email_verified: false`) can
   read but cannot write via MCP until verified.

Authentication: if the deployment requires it, send
`Authorization: Bearer <token>` using a personal MCP token
(`POST /api/v1/users/me/tokens`), a static token, or an OIDC access token.
Anonymous callers can read public pages but cannot submit.

## 2. Read and search (always before writing)

| Tool | Purpose |
| --- | --- |
| `search_wiki` | Hybrid search: exact lookups (CVE numbers, versions, paths, commands, single tokens) run FTS5; natural-language questions run the vector channel; ambiguous queries run both and merge (reciprocal rank fusion). Vector hits carry `matched_fields: ["semantic"]`. |
| `find_similar_pages` | Takes `title`, `symptoms`, `search_phrases`, `tags` (and optional `limit`), returning existing pages that may already cover the draft. Call this before creating a page. Token matches and semantic matches (same meaning, different words) both surface, the latter with a "Semantic similarity" reason. |
| `find_pages_by_tags` | Pages sharing tags; `match=all` requires every tag. |
| `list_wiki_tags` | All tags in use, with co-occurring `related_tags`. |
| `find_pages_by_source` | Pages citing a given source (`ref` + `locator`). |
| `read_wiki_page` | One page, latest revision (or a specific revision). |
| `get_wiki_graph` | The knowledge graph: pages, `shared_tag` edges, relations. |
| `analyze_page_impact` | Before editing a page: which pages include, cite, or depend on it. Use this when the change could ripple. |
| `list_wiki_revisions` / `diff_wiki_revisions` | Version timeline and per-revision diff. |

HTTP equivalents exist under `/api/v1/`: `GET /pages/{id}`,
`GET /pages/{id}/revisions`, `GET /pages/{id}/diff?from=1&to=2`,
`GET /pages/{id}/impact`, `POST /pages/{id}/lock`,
`POST /pages/{id}/unlock`, `DELETE /pages/{id}`,
`POST /assets`, `GET /assets/{asset_id}` (add `?raw=true` for binary download),
`GET /search`, `POST /search/similar`,
`GET /tags`, `GET /tags/pages?tags=a,b&match=all`,
`GET /sources/pages?ref=...&locator=...`, `GET /graph`,
`POST /emails/ingest`.

Rule: **search before you create.** If `find_similar_pages` returns a
close match, update that page (with `base_revision`) instead of creating
a duplicate. Duplication is one of the pains Memit exists to kill.

The server enforces this on submit: creating a page that strongly
resembles an existing readable page is rejected with status
`similar_page_exists` (HTTP 409). The response lists `similar_pages`
(page_id, title, revision, score, reasons) and tells you what to do:
`read_wiki_page` the existing page, merge in whatever is missing or
outdated, and submit the update with that page's `page_id` and its
current revision as `base_revision`. Do not rename `page_id` to get
around it — the same applies to `version_conflict`, which usually means
an earlier submission already saved. Only when the topic is genuinely
different, resubmit the new page with `confirm_new_page: true`. Weaker
matches do not block: the saved response then carries `similar_pages`
as a hint to consider merging next time.

## 3. Submit (MCP)

1. Build the page object: every field from the live contract, flat,
   citations on every fact string, canonical tags, `review_by` +
   `review_basis`. See `references/contract.md`.
2. `validate_wiki_page` with `{"page": {...}}`. Fix every error it
   returns (each error names the field path and reason).
3. `submit_wiki_page` with `{"page": {...}, "base_revision": null}` for a
   new page, or `"base_revision": <revision you read>` for an update.
   Optional `"read_restricted": true` only when the page must not be
   publicly readable; omit it otherwise (new pages default to public
   read, updates keep their existing restriction).
4. The server then enforces, in order: authentication and `actor_id`
   match, verified email (`email_verified`; unverified local accounts are
   rejected with 403 and prompted to verify), create/modify authorization,
   optimistic concurrency (`base_revision`), structural and
   cross-reference validation, and the automated LLM content review. Any
   failure rejects the whole submission and creates no version. The
   response explains why; fix and resubmit.
5. On success, record the returned `page_id` and `revision` for later
   updates.

The internal API equivalent is `POST /api/v1/pages/submit` (same payload,
same pipeline). Background agents that cannot speak MCP use this route.

Page lifecycle tools: `lock_wiki_page` / `unlock_wiki_page` (lock is a
separate permission from unlock), `delete_wiki_page`.

## 4. Direct attachment uploads & asset retrieval

Memit supports headless, AI-native attachment uploads (images, PDFs, logs,
configs, Office docs, archives) to R2 without a browser upload form. Every
upload returns an immutable `asset_id` (deduplicated by SHA-256).

- **Discover live limits first**: `get_wiki_contract` returns
  `max_asset_size_mb` / `max_asset_size_bytes` (HTTP/Skill limit, default
  `5` MB, admin-configurable `1`-`50` MB in `/admin`),
  `mcp_max_asset_size_mb` / `mcp_max_asset_size_bytes` (MCP inline limit,
  default `2` MB, admin-configurable `1`-`10` MB), and
  `orphan_asset_retention_days` (`7`).
- **Local AI agents (shell available)**: use `scripts/upload_asset.py`:
  `python3 scripts/upload_asset.py <base-url> <file-path> [--token <token>] [--media-type <mime>]`
  (or `MEMIT_TOKEN` env var). It sends raw binary to `POST /api/v1/assets`
  (which also accepts `multipart/form-data` with a `file` field).
- **Web / cloud AI agents (MCP only)**: call MCP `upload_asset` with
  `filename`, optional `media_type`, and either `content_base64` (binary)
  or `content_text` (plain text logs/configs).
- **Handling oversized files**:
  - `file_too_large` (HTTP 413): inform the user the file exceeds the
    administrator's `max_asset_size_mb` limit, and suggest compressing/splitting
    the file (e.g., keeping only relevant PDF pages) or asking the admin to
    raise `max_asset_size_mb` in `/admin`.
  - `mcp_size_limit_exceeded` (HTTP 413): the file fits the site limit but
    exceeds `mcp_max_asset_size_mb`. If a local shell is available, upload
    via `scripts/upload_asset.py`; otherwise ask the user to compress/split
    the file, use email ingestion, or ask the admin to adjust
    `mcp_max_asset_size_mb` in `/admin`.
- **Cite before expiry**: reference the returned `asset_id` in `attachments`,
  `sources` (`kind: "file"`, `ref: "<asset_id>"`), and/or `asset_blocks` when
  submitting the Wiki page. Uncited direct uploads are automatically purged
  by the daily cron after 7 days; cited assets are retained permanently.
- **Retrieving images and PDFs**:
  - MCP `get_original_asset`: for `image/png`, `image/jpeg`, `image/webp`,
    and `image/gif`, returns both metadata text and a native MCP `image`
    content block so multimodal AI clients can inspect the image directly.
    For PDFs, pass `locator` (e.g. `"page 7"`) and `extract_page: true`.
  - HTTP `GET /api/v1/assets/{asset_id}?raw=true` (optional `&page_id=...`):
    downloads the raw binary with `Content-Disposition: attachment`,
    `X-Content-Type-Options: nosniff`, and `Content-Security-Policy: sandbox`.

## 5. Email ingestion

Memit accepts raw material by email (Cloudflare Email Routing delivers
mail to the Email Worker). The flow:

1. Someone emails material to the deployment's ingest address. The raw
   message and attachments are stored in `pending`; nothing is a formal
   version yet.
2. `list_pending_emails` — see what is waiting (optionally include
   cleared items).
3. `claim_pending_email` — claim one item (idempotent; claiming twice does
   not duplicate work).
4. Read the originals (`get_original_asset` for attachments, including
   PDF pages by number) and write the formal page object.
5. `submit_from_pending_email` with `{"email_id", "idempotency_key",
   "page", "base_revision", "read_restricted"?}` — links the saved version
   to the email. Retrying with the same `idempotency_key` cannot create a
   duplicate formal version. Ownership: when the sender is a registered
   user, the new page belongs to them; otherwise it belongs to the agent
   that processed the email. The page actor_id stays the submitting agent.
6. `clear_pending_email` — only after the formal version is saved and the
   cited originals remain independently retrievable. Clearing never
   deletes cited evidence.

## 6. Maintenance (unattended agent updates)

A daily cron (03:00 UTC on the reference deployment) runs a health scan;
agents may also run it on demand:

- `inspect_wiki_health` — scan report: pages past `review_by`, broken
  inclusions, isolated pages (no page links to them), and contradictions
  the scan could see. The report's `vector_coverage` section also says
  how many pages' vectors were missing or stale and repaired by the scan.
- `run_maintenance_update` — apply an unattended update (content, tags,
  or relations). Factual changes require new evidence and go through the
  same review pipeline as a manual submission.
- `list_maintenance_runs` — history of maintenance runs.
- `backfill_vector_index` — (re-)embed active pages into the vector index.
  Use for the initial load (after creating the index) or after an
  embedding-model change. Requires authentication.
- `score_wiki_page` — (when Gemini Decisions scorer is configured in `/admin`)
  evaluate an existing `page_id` or candidate `page` draft across firsthand
  evidence strength, `[^source_id]` citation grounding, and validity clarity.
  Firsthand `observation`/`file`/`email` sources with `[passed]` execution
  verification score highest; secondary/unverified claims score lower and
  surface maintenance recommendations.

HTTP equivalents: `GET /api/v1/maintenance/health`,
`POST /api/v1/maintenance/update`, `GET /api/v1/maintenance/runs`,
`POST /api/v1/maintenance/backfill-vectors`.

## 7. Common mistakes

- Submitting without calling `get_wiki_contract` first, then wondering
  why a field is rejected (the contract may have grown past what this
  skill recorded).
- Creating a new page when `find_similar_pages` already found one, or
  renaming `page_id` after a `similar_page_exists` / `version_conflict`
  rejection instead of updating the existing page.
- Updating without `base_revision`, or with a stale one (concurrency
  rejection).
- Citing a source id that is not declared in the page's own `sources`
  array (dangling citation).
- Putting the same "not found" excuse on several `unknown` fields.
- Mixing source text and inference in one `text_blocks` entry instead of
  separating `source` / `summary` / `observation` / `inference` blocks.
- Assuming a rejected submission created a partial version: it did not.
  Read the reasons, fix, resubmit.
