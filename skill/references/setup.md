# Self-hosting Memit

> Reference deployment: Cloudflare Workers (TypeScript) + D1 + R2 + Vectorize,
> free tier preferred. Content review uses an OpenAI-compatible LLM
> endpoint (the reference uses a self-hosted gateway); Workers AI is not
> required for LLM review, though the reference `wrangler.jsonc` uses
> Workers AI (`@cf/baai/bge-m3`) with Vectorize for semantic search. There
> is no full wiki web UI yet (`GET /` serves a bilingual landing page for
> browsers, and `/api/v1/auth/*` serves minimal HTML verification/reset
> pages).

> Fastest path: ensure **R2** is enabled on your Cloudflare account (free
> 10 GB tier, requires an R2 subscription), then click **Deploy to Cloudflare**
> in the README. In the deploy UI, fill **`dimensions = 1024`** and
> **`metric = cosine`** for the new `memit-vectors` Vectorize index (required
> for `@cf/baai/bge-m3`). No LLM keys or environment variables are needed
> during deployment. Once deployed, open `https://<your-worker>/admin` in a
> browser: Memit runs forward-only D1 schema migrations automatically in the
> application layer on first D1 access (zero manual `wrangler d1 migrations apply`
> required), lets the first user create the administrator account **without
> email verification**, and walks you through configuring your
> OpenAI-compatible LLM reviewer, registration toggle, and personal MCP token.

## Prerequisites

- A Cloudflare account with Workers, D1, and R2 enabled.
- Node.js 22 and Wrangler (`npm install -g wrangler`, or use the
  `cloudflare/wrangler-action` in CI).
- Git.

## 1. Get the code

```bash
git clone https://github.com/anonsaber/memit.git
cd memit
npm ci --legacy-peer-deps
```

Local checks (also what CI runs):

```bash
npm run typecheck
npm run check:brand
npm run check:docs
npm test
```

Or everything inside the dev container (see `Dockerfile.dev`):

```bash
scripts/dev-container.sh build
scripts/dev-container.sh sync     # npm ci inside the container
scripts/dev-container.sh test
scripts/dev-container.sh lint
```

## 2. Create the Cloudflare resources

```bash
wrangler login
wrangler d1 create memit-wiki
# No database_id to copy: wrangler.jsonc omits it on purpose, so Wrangler
# resolves the D1 database by name ("memit-wiki"). This is what makes the
# Deploy to Cloudflare button work on a fresh account.
wrangler r2 bucket create memit-wiki-blobs
# The Deploy to Cloudflare button creates the Vectorize index, but leaves
# dimensions and metric blank in the UI — you MUST enter 1024 and cosine
# (to match @cf/baai/bge-m3), otherwise semantic search fails silently.
# For manual CLI deploys, create it beforehand with:
wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
```

Schema migrations (`migrations/0001` through `0012`) run automatically and
forward-only in the application layer on first D1 access
(`src/wiki/storage/migrations.ts::ensureD1Migrations`, tracked in
`schema_migrations` with isolate-level caching). No manual
`wrangler d1 migrations apply` step or CI D1 credential is required.

## 3. Configure the LLM endpoint

In `wrangler.jsonc` (`vars`) or as Worker secrets:

- `LLM_BASE_URL` — OpenAI-compatible base URL, e.g.
  `https://<your-gateway>/v1`.
- `LLM_MODEL` — model name, e.g. `free-power`.
- `LLM_API_KEY` — set as a secret, never in `wrangler.jsonc`:
  `wrangler secret put LLM_API_KEY`.

The server-side reviewer calls this endpoint for every formal submission.
Keep the model cheap: review traffic is the main ongoing cost.

## 4. Configure identity and outbound email

Three replaceable adapters, usable alone or chained together; the main
service never hardcodes a provider.

**Local users & personal MCP tokens** (uses D1 `users` + `user_tokens`):

- Self-service registration (`POST /api/v1/auth/register`), login
  (`POST /api/v1/auth/login`), and personal MCP tokens
  (`POST /api/v1/users/me/tokens`).
- Optional vars/secrets: `BOOTSTRAP_ADMIN_EMAILS` (comma-separated admin
  emails; when unset, the first registered user becomes admin),
  `ALLOW_SELF_REGISTRATION` (default on; set `false`/`0`/`off` to close
  self-service registration and OIDC auto-provisioning),
  `PASSWORD_MIN_LENGTH` (default `12`, accepts `12`–`128`; max is `256`).
- Outbound JMAP mail (optional, enables email verification links and
  password-reset emails; unverified accounts can log in and read, but
  cannot write via MCP or change/reset passwords): set `JMAP_SESSION_URL`,
  `JMAP_USERNAME`, `JMAP_PASSWORD`, optional `JMAP_FROM_EMAIL`, and
  `MEMIT_EMAIL_TOKEN_SECRET`.

**Static bearer tokens** (simplest; good for a personal instance):

```bash
wrangler secret put AUTH_TOKENS_JSON
# value: {"<token>": {"actor_id": "you", "roles": ["admin"], "provider": "static-token"}}
```

**OIDC via Dex** (for shared instances):

```bash
# config/dex.yaml holds the Dex configuration; edit the issuer, clients,
# and connectors for your IdP, then:
docker compose -f docker-compose.oidc.yml up -d   # serves Dex on :5556
```

Set as Worker secrets/vars: `OIDC_ISSUER`, `OIDC_AUDIENCE`,
`OIDC_JWKS_URL` (optional; derived from the issuer when omitted),
`OIDC_ALGORITHMS` (default `RS256,ES256,PS256`),
`OIDC_ACTOR_CLAIM` (default `sub`), `OIDC_ROLES_CLAIM` (default
`groups`). Note: the compose file pulls its Dex image from
`repo-home.motofans.club/dockerhub/dexidp/dex:latest`, a private mirror;
point it at `dexidp/dex:latest` on Docker Hub if you do not run that
mirror.

See `references/auth.md` for the permission model.

## 5. Deploy

```bash
npm run build:meta   # embeds the git commit into the build
wrangler deploy
```

CI (`.github/workflows/deploy.yml`) does the same on every push to
`master`/`main` touching `src/`, `migrations/`, `scripts/`,
`package.json`, `package-lock.json`, `tsconfig.json`,
`vitest.config.ts`, `wrangler.jsonc`, `tests/`, or the workflow itself,
then
verifies the live Worker serves the deployed commit on `GET /`. The
skill download needs no CI step: the Worker packages the embedded skill
files itself (see the "Skill package" section below).

## 6. Verify

```bash
python3 skill/scripts/check_memit.py https://memit.<subdomain>.workers.dev
```

It checks `GET /` (service, versions, field count, build commit),
`GET /v1/health`, and `GET /download/skill.zip`. Then connect an MCP
client to `POST /mcp`, call `get_wiki_contract`, and submit one test
page through `validate_wiki_page` + `submit_wiki_page`.

## 7. Optional: email ingestion

In the Cloudflare dashboard, Email Routing → Routing rules → create a
rule sending mail addressed to your ingest address to the Worker. The
Email Worker stores the raw message and attachments in `pending`; agents
process them through the MCP pending-email tools (see
`references/usage.md`, section 4).

## 8. Optional: custom domain and cron

- `wrangler.jsonc` sets `workers_dev: true` and a daily cron
  (`0 3 * * *`) for the unattended health scan. Add a `routes` entry for
  a custom domain when you have one; the skill download stays at
  `/download/skill.zip` on whatever host serves the Worker.

## Skill package (how `/download/skill.zip` stays current)

`scripts/generate_skill_package.mjs` renders `skill/` into
`src/wiki/skill-package.ts`, which deploys with the Worker; run it
whenever `skill/` changes and commit the regenerated module in the same
change. No R2 upload, no CI publish step. Details in `SKILL.md`
(Freshness). A stale shipped skill is a bug: if a change alters the
contract, endpoints, or setup steps, update the matching file under
`skill/` in the same change.

To install the skill locally at user level (for Claude Code, Antigravity,
Codex, Cursor, OpenCode, Windsurf, or generic `~/.agents/skills/memit`),
download `/download/install_skill.py` and run:

```bash
python3 install_skill.py https://memit.<subdomain>.workers.dev [--client <name>] [--target <path>] [--all] [--check] [--dry-run]
```

Without `--client` or `--target`, it detects the active AI client from
environment variables first, then scans existing installed client
directories on disk (falling back to `~/.agents/skills/memit`). On any
network, archive, or permission error it prints manual download and unzip
instructions pointing to `/download/skill.zip`.
