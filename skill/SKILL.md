---
name: memit
description: Use or self-host Memit, an AI-agent-oriented structured wiki on Cloudflare Workers with MCP, email and HTTP API entry points. Use when the user wants to save, find, update or maintain structured knowledge in a Memit instance; when they ask to set up, deploy, connect to, or troubleshoot a Memit deployment; or when working inside the Memit repository itself.
---

# Memit

Memit is a wiki built for AI agents first and humans second. An agent throws
raw material at it (chat, email, API); Memit forces the material into a
strict, flat, fully-required page contract, with evidence citations, a
shelf-life date, and version history. There is no full wiki web UI yet:
entries are MCP, email, and the HTTP API (while browsers on `GET /`
receive a bilingual landing page, and `/api/v1/auth/*` serves minimal
HTML pages for email verification and password reset).

Key facts (verify against the live instance; the contract is the source of
truth, not this file):

- Runtime: Cloudflare Workers (TypeScript). Storage: D1 (relational) + R2
  (attachments) + Vectorize (one vector per page, bge-m3 via Workers AI,
  for semantic search). No Redis, no Docker/Kubernetes in the reference
  deployment.
- Contract: flat v1, 36 required top-level fields, zero nesting. Schema
  version 1. Field count may grow; always discover it live.
- LLM review is server-side over an OpenAI-compatible endpoint. The
  reference deployment uses a self-hosted gateway, not Workers AI.
- Identity: local email+password accounts with personal MCP tokens
  (`memit_mcp_*`), static bearer tokens, and/or OIDC (Dex). Default: new
  pages are publicly readable; restrictions must be set explicitly.

## First step: Ask which mode the user wants

**Always ask the user first** before connecting or registering:
1. **Using your own deployed Memit** (or deploying a new one)? -> Follow **Mode B** (Deploy to Cloudflare, open `/admin` to create the first admin account without email verification, configure LLM, and generate an MCP token).
2. **Connecting to someone else's existing Memit** (e.g. a team or public instance)? -> Follow **Mode A**: confirm whether the user already has an account/token, and if not, **check whether self-registration is open** (`GET /api/v1/auth/status` or MCP `check_registration_status`) before attempting `POST /api/v1/auth/register`. Note that the reference demo (`https://memit.motofans.club`) has self-registration closed (`allow_self_registration: false`) and is read-only for visitors without an existing account.

## Two modes

### A. Use an existing Memit

1. Get the base URL of the deployment (e.g.
   `https://memit.<subdomain>.workers.dev`) and, if the deployment requires
   it, a bearer token.
2. Check the deployment and registration policy first:
   `GET /` (service, api/schema version, field count, `allow_self_registration`, build commit — a
   browser gets the landing page instead), `GET /v1/health`, and
   `GET /api/v1/auth/status` (`allow_self_registration`, `oidc_configured`, `email_verification_enabled`). Or run `scripts/check_memit.py <base-url>`.
   If the user does not have an account yet and `allow_self_registration` is `false`, **stop** — explain that registration is closed on that instance and offer to help them deploy their own (Mode B) or ask its admin for an account.
3. Connect to MCP: Streamable HTTP `POST /mcp`. You can also call `check_registration_status` over MCP without a token, or authenticate with
   `Authorization: Bearer <token>` when the deployment requires it.
4. **Call `get_wiki_contract` first, before any read or write.** It returns
   the complete active contract: field specs, enums, citation syntax, tag
   rules, and rejection consequences. Never hardcode the field list from
   this skill; the live contract wins if they disagree.
5. Call `whoami` to confirm your identity, roles, and `email_verified`
   status (plus `verification_notice` if unverified — unverified local
   accounts can read, but MCP writes require a verified email).
6. Search before writing: `search_wiki`, then `find_similar_pages`. If a
   similar page already exists, update it (with `base_revision`) instead of
   creating a duplicate. The server enforces this too: creating a page that
   strongly resembles an existing one is rejected with status
   `similar_page_exists`, listing the similar pages — read the existing page,
   merge in what is missing, and submit an update to it. Only for a
   genuinely different topic, resubmit with `confirm_new_page: true`. Never
   work around the rejection (or a `version_conflict`) by renaming `page_id`
   and creating a duplicate. See `references/usage.md`.
7. Validate, then submit: `validate_wiki_page` first, fix every reported
   error, then `submit_wiki_page`. A failed submission creates no version;
   read the returned reasons, fix them, and resubmit. Never resubmit an
   identical rejected payload. (Optional: when evaluating evidence quality or
   firsthand verification strength, call `score_wiki_page` — pages backed by
   firsthand `observation`/`file`/`email` sources and `[passed]` execution
   verification score highest.)
8. For email material, see the pending-email flow in
   `references/usage.md`.

### B. Set up your own Memit

Follow `references/setup.md`: clone the repo, `npm ci --legacy-peer-deps`, create the D1
database and R2 bucket, apply migrations, configure the LLM endpoint and
identity, `wrangler deploy`, then verify with `scripts/check_memit.py`.
Optional: Dex OIDC and Cloudflare Email Routing.

## Rules that are enforced, not suggested

These are checked by the server (structural validation + LLM review). A
submission that breaks them is rejected whole; no version is created.

- **All 36 fields are required.** There are no optional fields. When a
  value genuinely cannot be determined, the field may carry `unknown` only
  where the contract allows it, and only with evidence: state which
  materials were checked, their exact locations, and why they are
  insufficient. "Not found", copy-pasted filler, or the same excuse on
  multiple fields is rejected.
- **Flat only.** No nested objects, no grouping wrappers, no `blocks[]`
  polymorphism. New fields are added as one top-level `FieldSpec` each.
- **Every fact carries its evidence.** Fact strings end with a trailing
  citation `[^src-id]` (or `[^src-1,src-2]`) pointing at an entry in the
  page's own `sources` array. Claims distinguish quote, observation, and
  inference via block roles (`source` / `summary` / `observation` / `inference`); never mix
  source text and inference in one block.
- **Tags are canonical and free-form.** Lowercase ASCII/digits/Chinese,
  single `-` separators, 1-48 chars, deduplicated, at least one tag. Tags
  drive cross-page lookup, the knowledge graph, permission rules, and
  version-conflict detection.
- **Shelf-life, not reminders.** Every page carries `review_by`
  (a `YYYY-MM-DD` date) and `review_basis`. The date is shown to readers;
  Memit never sends reminders about it.
- **Updates are versioned and concurrent-safe.** Pass `base_revision`
  (the revision you read) when updating; a stale base is rejected.
  Every update records `change_note` (what changed and on what basis) and
  `changed_blocks`.
- **Permissions are independent.** Read, write, modify, delete, create,
  lock, unlock, and `manage_permissions` are separate grants. A rule may
  combine page, identity, source IP/CIDR, and actions. See `references/auth.md`.

## References

- `references/contract.md` — the 36-field flat v1 contract, condensed.
- `references/usage.md` — MCP tool catalog and the read/search/submit/
  email/maintenance flows.
- `references/setup.md` — self-hosting: deploy, D1/R2, LLM, identity,
  email routing, local dev.
- `references/auth.md` — identity adapters, the 8 actions, and rule
  conditions.
- `scripts/check_memit.py` — stdlib-only deployment health check.

## Freshness

This skill ships inside `skill.zip`, which the Worker packages itself
from the `skill/` directory embedded in the deployment:
`scripts/generate_skill_package.mjs` renders `skill/` into
`src/wiki/skill-package.ts`, and `GET /download/skill.zip` zips it in
memory on first request (cached after). No object is uploaded anywhere
and no CI step is involved — a skill change ships by regenerating the
module and committing it with the change, which deploys like any other
source file. The zip contains `skill.json` with the deployed commit,
`schema_version`, and `field_count` it was built from. If the live
`get_wiki_contract` disagrees with this skill, the live contract wins.
When working inside the Memit repository, keep this skill in sync: if a
change alters the contract, the endpoints, or the setup steps, update the
matching reference file in the same change.
