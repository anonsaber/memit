# Memit

**English** | [简体中文](README.zh-CN.md)

AI-agent-oriented structured Wiki deployed on Cloudflare Python Workers with MCP (`POST /mcp`), Email Routing, and versioned HTTP API (`/api/v1/*`) entry points.

## Key Characteristics

- **Horizontal-Vertical Weaving (连横合纵) Flat v1 Contract**: 36 converged, zero-nesting mandatory top-level fields registered in `FIELD_REGISTRY` (`src/wiki/contract.py`), with canonical `tags` driving cross-page correlation, graph links, permissions, and fragment conflict detection.
- **Server-Side Verification**: Structural validation + automated OpenAI-compatible LLM content review before any formal version is saved.
- **Cloudflare Free-Tier Architecture**: Python Workers + D1 (relational + FTS5) + R2 (immutable raw emails/PDFs) + Vectorize (`@cf/baai/bge-m3` via Workers AI) + Cron Trigger.
- **Decoupled Identity & Authorization**: Replaceable local email/password + personal MCP tokens, static Bearer tokens, and OIDC JWKS with email binding; 7 independent actions (`read`, `write`, `modify`, `delete`, `create`, `lock`, `unlock`) plus `manage_permissions`.

## Documentation

- [First Principles](docs/default-en/FIRST_PRINCIPLES.md)
- [Requirements](docs/default-en/REQUIREMENTS.md)
- [Structured Data Contract](docs/default-en/STRUCTURED_DATA.md)
- [Acceptance Criteria](docs/default-en/ACCEPTANCE.md)
- [Implementation Plan](docs/default-en/PLANS.md)
- [Deprecated Approaches](docs/default-en/DEPRECATED.md)
- [Agent Skill & Self-Hosting Guide](skill/SKILL.md)

## Quick Checks (Dev Container)

```bash
scripts/dev-container.sh build
scripts/dev-container.sh lint
scripts/dev-container.sh test
```
