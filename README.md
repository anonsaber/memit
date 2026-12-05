# Memit

**English** | [简体中文](README.zh-CN.md)

**A structured, evidence-backed knowledge base built for AI agents first — and for the humans who rely on their memory.**

AI assistants are great at solving problems, but terrible at remembering what actually worked last month. Notes end up scattered across chat histories, half-written markdown files, or hallucinated summaries. **Memit** fixes this by giving your AI agents a shared, self-verifying Wiki that turns messy conversations, emails, PDFs, and troubleshooting logs into trustworthy, searchable, long-lived knowledge.

## What Makes Memit Different?

- **Evidence Over Guesswork**: Memit refuses vague placeholders and fabricated references. Every claim is tied to a real, locatable source (such as an original email, a specific PDF page, or a verified command output), and every page carries an expected shelf-life date so readers know how fresh the information is.
- **Built-in Quality Gatekeeper**: Before any update becomes an official version, Memit automatically checks both its structure and content quality on the server side. Incomplete or unsubstantiated submissions are sent back with clear instructions on what is missing.
- **Exact + Semantic Hybrid Search**: Looking for a specific version number, CVE, command, or error string? Or describing a vague symptom in natural language? Memit combines exact keyword matching with semantic understanding — and proactively warns agents about similar existing pages to prevent duplicates.
- **Connected Knowledge ("Horizontal-Vertical Weaving")**: Pages are never isolated silos. Canonical tags, cross-page citations, and dependency tracking weave records into a living knowledge graph, making it easy to see what else is affected when a source or procedure changes.
- **Three Ways In: MCP, Email & HTTP API**:
  - **MCP**: Connect AI clients (Claude, Cursor, Codex, etc.) directly so agents can search, read, verify, and submit knowledge during daily work.
  - **Email**: Forward raw threads, reports, or PDF attachments to your Memit inbox; authorized agents pick them up, organize them, and preserve the original files.
  - **HTTP API**: Integrate Memit with scripts, CI pipelines, or custom tools.
- **Unified Accounts & Fine-Grained Permissions**: Sign up with email and password or log in via OpenID Connect (OIDC) — accounts with the same verified email match automatically. Every user can generate their own personal MCP tokens for AI clients, while administrators can set fine-grained access rules by page, topic, user, or source IP.
- **Lightweight & Serverless**: Built to run on Cloudflare's free tier, so individuals and small teams can self-host a reliable knowledge base without managing servers, databases, or Redis clusters.

## Deploy Your Own Memit

You only need a free Cloudflare account, Node.js (for `wrangler`), `uv`, and an OpenAI-compatible LLM API key (used for server-side submission review).

1. **Get the repository & log in to Cloudflare**:
   ```bash
   git clone https://github.com/anonsaber/memit.git
   cd memit
   npx wrangler login
   ```
2. **Create Cloudflare resources** (D1 database, R2 bucket, and Vectorize index):
   ```bash
   npx wrangler d1 create memit-wiki
   # Copy the returned database_id into wrangler.jsonc
   npx wrangler r2 bucket create memit-wiki-blobs
   npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
   npx wrangler d1 migrations apply memit-wiki --remote
   ```
3. **Configure your review LLM & deploy**:
   - Set `LLM_BASE_URL` and `LLM_MODEL` in `wrangler.jsonc`, then store your API key securely:
     ```bash
     npx wrangler secret put LLM_API_KEY
     ```
   - Deploy to Cloudflare Workers:
     ```bash
     uv run pywrangler sync
     npx wrangler deploy
     ```
   - *(Optional)* To enable OpenID Connect (OIDC) login alongside local email/password accounts, set `OIDC_ISSUER` and `OIDC_AUDIENCE` in your Worker settings.

## How to Use Memit

1. **Create your account & personal MCP token**:
   - Register via `POST /api/v1/auth/register` with `email`, `password`, and `display_name` (the first registered user automatically becomes the administrator).
   - Log in via `POST /api/v1/auth/login` to obtain a session token, then create a personal MCP token at `POST /api/v1/users/me/tokens`.
   - *(If using OIDC)* Authenticate with your OIDC access token directly — Memit automatically binds to an existing local account with the same verified email, or provisions a standard user account on first login.
2. **Connect your AI client** (Claude, Cursor, Codex, etc.):
   - Point your MCP client to `https://<your-worker-url>/mcp` (Streamable HTTP) with header `Authorization: Bearer <your-mcp-token>`.
   - Download the ready-to-use Agent Skill from `https://<your-worker-url>/download/skill.zip` (or read [skill/SKILL.md](skill/SKILL.md)) so your AI immediately knows how to search, cite sources, and save knowledge cleanly.
3. **Day-to-day workflow**:
   - **Search before writing**: Ask your AI to look up existing solutions or check for similar pages before creating new ones.
   - **Save verified notes**: After solving an issue, tell your AI to record it in Memit — the server verifies citations and completeness before saving.
   - **Forward emails & PDFs**: Send raw materials to your configured Memit email address; an authorized AI agent can organize them into structured pages while keeping original attachments retrievable.

## Project Documentation

- [First Principles](docs/default-en/FIRST_PRINCIPLES.md)
- [Requirements](docs/default-en/REQUIREMENTS.md)
- [Structured Data Contract](docs/default-en/STRUCTURED_DATA.md)
- [Acceptance Criteria](docs/default-en/ACCEPTANCE.md)
- [Implementation Plan](docs/default-en/PLANS.md)
- [Deprecated Approaches](docs/default-en/DEPRECATED.md)
