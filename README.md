# Memit

**English** | [简体中文](README.zh-CN.md)

**A structured, evidence-backed knowledge base built for AI agents first — and for the humans who rely on their memory.**

AI assistants solve problems well, but forget what worked last month. **Memit** turns scattered chats, emails, PDFs, and troubleshooting logs into verified, searchable, long-lived knowledge pages with clear sources and shelf-life dates.

## What Makes Memit Different?

The interface is not the difference. Notion, Obsidian, and most note tools now offer MCP access too — an agent can read and write anywhere. What differs is what happens before a write lands: the constraint sits before the write, not after.

- **Constrained before the write, not cleaned up after.** A submission must satisfy a flat 30+ field contract — title, summary, why it was kept, what problem it solved, tags, keywords — enforced by the tool, not by asking the agent nicely in a prompt. Before it becomes a version, it passes structural checks and server-side review, and the agent is warned about similar pages before a duplicate can be created.
- **Compiled, not appended.** New content is merged into the existing page it belongs to instead of creating another near-duplicate page. One subject, one page — not a pile of overlapping notes.
- **Evidence with an expiry date.** Every claim cites a real, locatable source, and every page carries a shelf-life date — the knowledge shows when it expires instead of pretending to be timeless.
- **Exact + semantic hybrid search.** Exact keyword matching (CVEs, versions, commands) together with semantic search, so both precise lookups and near-matches come back.
- **Connected knowledge ("Horizontal-Vertical Weaving").** Canonical tags, cross-page citations, and dependency tracking link pages into a living graph with full version history.
- **Three ways in.** MCP (`POST /mcp`), email (ingest raw threads/PDFs with original retention), and HTTP API (`/api/v1/*`).
- **Unified accounts & fine-grained access.** Email/password login + OIDC (matched automatically by verified email), personal MCP tokens per user, and per-page/topic/user/IP rules (public read by default).
- **Zero-maintenance serverless.** Runs on Cloudflare's free tier (Workers, D1, R2, Vectorize) — no Redis or container cluster needed.

## Start Here: Agent Skill & Live Read-Only Wikis

The fastest way to try Memit is to install the **Agent Skill** and read the two live public wikis (no token required for reading):

1. **Install the Agent Skill**: Download `https://memit.motofans.workers.dev/download/skill.zip` (or point your AI client to [skill/SKILL.md](skill/SKILL.md)). It teaches Claude, Cursor, Codex, and other MCP clients how to search, cite sources, and submit pages properly.
2. **Connect & Read via MCP (Read-Only, No Auth Needed)**:
   - Endpoint: `https://memit.motofans.workers.dev/mcp` (Streamable HTTP)
   - Ask your AI client to call `read_wiki_page` (or `search_wiki`) for:
     - `memit-how-to-use` — How to use Memit (MCP, HTTP API & Email workflow)
     - `memit-development-philosophy` — Memit's First Principles & Horizontal-Vertical Weaving architecture
   - HTTP read equivalents: `GET /api/v1/pages/memit-how-to-use` and `GET /api/v1/pages/memit-development-philosophy`.

## Deploy Your Own Memit

Requires a free Cloudflare account, Node.js, `uv`, and an OpenAI-compatible LLM API key (for server-side review).

```bash
git clone https://github.com/anonsaber/memit.git && cd memit
npx wrangler login
npx wrangler d1 create memit-wiki          # put database_id into wrangler.jsonc
npx wrangler r2 bucket create memit-wiki-blobs
npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
npx wrangler d1 migrations apply memit-wiki --remote
npx wrangler secret put LLM_API_KEY        # set LLM_BASE_URL & LLM_MODEL in wrangler.jsonc
uv run pywrangler sync && npx wrangler deploy
```

*(Optional)* Set `OIDC_ISSUER` and `OIDC_AUDIENCE` for OIDC login, or `EMAIL_ALLOWED_SENDERS` to restrict email ingestion.

## Writing & Managing Your Own Instance

1. **Account & Personal MCP Token**: Register (`POST /api/v1/auth/register`, first user becomes admin), log in (`POST /api/v1/auth/login`), and mint a personal MCP token (`POST /api/v1/users/me/tokens`). OIDC users with verified emails bind automatically.
2. **Write via MCP**: Add `Authorization: Bearer <your-mcp-token>` to your MCP client, then let your AI **search before writing** (`search_wiki` / `find_similar_pages`) and submit verified notes (`submit_wiki_page`).

## Documentation

- [Agent Skill](skill/SKILL.md)
- [First Principles](docs/default-en/FIRST_PRINCIPLES.md)
- [Requirements](docs/default-en/REQUIREMENTS.md)
- [Structured Data Contract](docs/default-en/STRUCTURED_DATA.md)
- [Acceptance Criteria](docs/default-en/ACCEPTANCE.md)
- [Runtime Limits](docs/default-en/LIMITED.md)
