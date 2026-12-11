# Deprecated Approaches

This file records retired or rejected design and tooling approaches that must not be reintroduced.

## 1. Playwright Frontend Acceptance

- **Status**: Retired.
- **Replacement**: BrowserOS Neo is mandatory for frontend browser acceptance (see [AGENTS.md](AGENTS.md)).
- **Note**: Independent API, backend, protocol, HTTP, and WASM checks remain active.

## 2. Multi-Level Nested Block Schemas

- **Status**: Deprecated / Forbidden under `FIRST_PRINCIPLES.md` #1.
- **Replacement**: Universal 1-level flat `FIELD_REGISTRY` (`schema_version = 1`) with typed top-level block arrays (`text_blocks`, `code_blocks`, `asset_blocks`, `inclusion_blocks`).

## 3. R2-Hosted `skill.zip` Publishing

- **Status**: Retired.
- **Replacement**: The Worker packages `skill/` in memory from `src/wiki/skill-package.ts` and serves it directly at `GET /download/skill.zip`.
