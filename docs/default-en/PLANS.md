# Implementation Plan

1. Establish a reproducible TypeScript Workers development environment and verify the official MCP TypeScript SDK and validation dependencies against the target runtime and free-tier CPU limits. (Originally Python Workers; migrated to TypeScript after Python runtime memory limits proved binding.)
2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
6. Implement stable fragment references, historical views, permission-aware search and graph access.
7. Add unattended agent maintenance and measure the end-to-end scenarios described in [ACCEPTANCE.md](ACCEPTANCE.md).

Current repository state: Stages 1–7 are implemented and verified against the flat v1 contract (`FIELD_REGISTRY`, `/mcp`, `/api/v1/*`, D1/SQLite, R2/Memory blobs, OpenAI-compatible LLM review, email ingestion, hybrid FTS5 + Vectorize search, and unattended maintenance; the Worker now runs TypeScript). Each change must keep acceptance criteria and regression tests passing.
