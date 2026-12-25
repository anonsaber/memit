# Memit

**English** | [简体中文](README.zh-CN.md)

[![anonsaber/memit MCP server](https://glama.ai/mcp/servers/@anonsaber/memit/badges/score.svg)](https://glama.ai/mcp/servers/@anonsaber/memit) [![mcptry](https://mcptry.com/badge/io.github.anonsaber/memit)](https://mcptry.com/servers/io.github.anonsaber/memit)

**A structured, evidence-backed knowledge base built for AI agents first — and for the humans who rely on their memory.**

AI assistants solve problems well, but forget what worked last month. **Memit** turns scattered chats, emails, PDFs, and troubleshooting logs into verified, searchable, long-lived knowledge pages with clear sources and shelf-life dates.

## What Makes Memit Different?

The interface is not the difference. Most tools now have MCP plugins, yet Memit sits in the gap between two common approaches:

- **Human-oriented AI notes & Second Brains** (Notion, Obsidian, Mem.ai, etc.) excel at human reading and formatting, but free-form text imposes no hard constraints — when AI agents write to them, notes easily duplicate, lose context, and break down across updates.
- **Agent Memory & RAG layers** (Mem0, Zep, Letta, etc.) excel at extracting memories for agents automatically, but behave like vector or graph black boxes — humans cannot audit them like a Wiki to see *which email and page a conclusion came from, when it expires, or under what assumptions it changed*.

Memit puts the constraint **before** the write lands, turning agent memory into an auditable, versioned Wiki:

- **Constrained before the write, not cleaned up after.** A submission must satisfy a flat, all-fields-required contract (37 fields today; always discover the live count from `get_wiki_contract`) — title, summary, why it was kept, what problem it solved, tags, keywords, separate quote/observation/inference blocks, and citations — enforced by the tool rather than asked politely in a prompt. Structural checks and server-side LLM review reject the whole submission if it commits classic AI doc failures: **fabricating citations, presenting inference as fact, or padding fields with lazy placeholders**. Similar-page warnings also fire before duplicates can be created.
- **Compiled, not appended.** New content is merged into the existing page it belongs to instead of creating another near-duplicate page. One subject, one page — not a pile of overlapping notes.
- **Evidence with an expiry date.** Every claim cites a real, locatable source, and every page carries a shelf-life date — the knowledge shows when it expires instead of pretending to be timeless.
- **Exact + semantic hybrid search.** Exact keyword matching (CVEs, versions, commands) together with semantic search, so both precise lookups and near-matches come back.
- **Connected knowledge ("Horizontal-Vertical Weaving").** Canonical tags, cross-page citations, and dependency tracking link pages into a living graph with full version history.
- **Three ways in.** MCP (`POST /mcp`), email (ingest raw threads/PDFs with original retention), and HTTP API (`/api/v1/*`).
- **Unified accounts & fine-grained access.** Email/password login + OIDC (matched automatically by verified email), personal MCP tokens per user, and per-page/topic/user/IP rules (public read by default).
- **Zero-maintenance serverless.** Runs on Cloudflare's free-tier quotas (Workers, D1, R2, Vectorize) — no Redis or container cluster needed. *(Note: Cloudflare R2 has a 10 GB free tier, but requires enabling an R2 subscription with a payment method on your Cloudflare account first.)*

## Start Here: Agent Skill & Live Read-Only Wikis

The fastest way to try Memit is to install the **Agent Skill** and read the two live public wikis (no token required for reading):

1. **Install the Agent Skill**: Download `https://memit.motofans.club/download/skill.zip` (or point your AI client to [skill/SKILL.md](skill/SKILL.md)). It teaches Claude, Cursor, Codex, and other MCP clients how to search, cite sources, and submit pages properly.
2. **Connect & Read via MCP (Read-Only, No Auth Needed)**:
   - Endpoint: `https://memit.motofans.club/mcp` (Streamable HTTP)
   - Ask your AI client to call `read_wiki_page` (or `search_wiki`) for:
     - `memit-how-to-use` — How to use Memit (MCP, HTTP API & Email workflow)
     - `memit-development-philosophy` — Memit's First Principles & Horizontal-Vertical Weaving architecture
   - HTTP read equivalents: `GET /api/v1/pages/memit-how-to-use` and `GET /api/v1/pages/memit-development-philosophy`.

## Deploy Your Own Memit

1. Make sure **R2** is enabled on your Cloudflare account (free 10 GB quota, requires an R2 subscription).
2. Click **Deploy to Cloudflare** below and configure the wizard fields as follows:
   - **Vectorize index (`memit-vectors`)**: enter **`dimensions = 1024`** and **`metric = cosine`** (required for `@cf/baai/bge-m3`).
   - **Build command**: **leave blank** (keep Deploy command as `npx wrangler deploy`; the Worker is TypeScript and needs no build step).
   - **`BOOTSTRAP_ADMIN_EMAILS`**: enter your admin email (or comma-separated emails) — Cloudflare's Deploy wizard requires a value here, and only those addresses can initialize `/admin`.
   - No LLM keys or other environment variables are needed during deployment.

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/anonsaber/memit)

3. Open `/admin` on your deployed Worker to create the first admin account (no email verification required) and configure your OpenAI-compatible LLM reviewer (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`), registration toggle, and optional email/OIDC settings directly in D1 (forward-only D1 schema migrations run automatically in the application layer on first D1 access — no manual `wrangler d1 migrations apply` required). Note: the public reference instance (`https://memit.motofans.club`) has self-registration closed (`allow_self_registration: false`) and is read-only for visitors; to write, either deploy your own instance or check `GET /api/v1/auth/status` / MCP `check_registration_status` on the target instance. Full CLI steps live in [skill/references/setup.md](skill/references/setup.md).

## Writing & Managing Your Own Instance

1. **Account, `/dash` User Portal & Personal MCP Token**: Open `/dash` in your browser (or use the REST API: `POST /api/v1/auth/register` when self-registration is enabled, `GET /api/v1/auth/verify-email?token=...`, `POST /api/v1/auth/login`, `POST /api/v1/users/me/tokens`) to create personal MCP tokens (`memit_mcp_*`) or OAuth 2.0 clients (`Client ID` + `Client Secret` for Cloud MCP such as Gemini). Unverified accounts can log in and read, while MCP writes, password changes, and password resets require a verified email. OIDC users with verified emails bind automatically.
2. **Write via MCP**: Add `Authorization: Bearer <your-mcp-token>` to your MCP client, then let your AI **search before writing** (`search_wiki` / `find_similar_pages`) and submit verified notes (`submit_wiki_page`).

## Documentation

- [Agent Skill](skill/SKILL.md)
- [First Principles](docs/FIRST_PRINCIPLES.md)
- [Requirements](docs/REQUIREMENTS.md)
- [Structured Data Contract](docs/STRUCTURED_DATA.md)
- [Acceptance Criteria](docs/ACCEPTANCE.md)
- [Runtime Limits](docs/LIMITED.md)
