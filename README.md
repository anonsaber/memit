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

## Getting Started

- **Connect an AI Agent**: Grab the built-in [Agent Skill](skill/SKILL.md) (or download `skill.zip` directly from a running instance at `/download/skill.zip`) so your AI client immediately knows how to search, cite, and write to Memit.
- **Self-Host & Configure**: Follow the setup and authentication guides inside [skill/SKILL.md](skill/SKILL.md).

## Project Documentation

- [First Principles](docs/default-en/FIRST_PRINCIPLES.md)
- [Requirements](docs/default-en/REQUIREMENTS.md)
- [Structured Data Contract](docs/default-en/STRUCTURED_DATA.md)
- [Acceptance Criteria](docs/default-en/ACCEPTANCE.md)
- [Implementation Plan](docs/default-en/PLANS.md)
- [Deprecated Approaches](docs/default-en/DEPRECATED.md)
