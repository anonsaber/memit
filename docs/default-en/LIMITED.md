# Runtime, Platform, and Tier Limitations

This document records verified runtime, platform, and tier-specific limitations encountered while building, testing, and operating Memit. Entries apply across all tiers unless a specific tier (such as Cloudflare Free vs. Paid) is noted.

## 1. Cloudflare Workers & Python (Pyodide) Runtime

### WebCrypto PBKDF2 Iteration Cap (`100,000`)
- **Scope**: All Cloudflare Workers tiers (`workerd` WebCrypto implementation).
- **Limitation**: `crypto.subtle.deriveBits` with `PBKDF2` caps `iterations` at **`100,000`**. Passing higher counts (such as `600,000`) throws `NotSupportedError` at runtime (`500 Internal Server Error` during registration/login).
- **Mitigation**: Keep `WEBCRYPTO_PBKDF2_ITERATIONS = 100_000` in [users.py](../../src/wiki/auth/users.py) when using native WebCrypto, and fall back to stdlib `hashlib.pbkdf2_hmac` (`50,000` iterations) in pure-Python test environments where `js.crypto.subtle` is absent.

### Pyodide `to_js` Dictionary & Buffer Conversion
- **Scope**: Cloudflare Python Workers (Pyodide FFI).
- **Limitation**: `pyodide.ffi.to_js(py_dict)` converts a Python `dict` into a JavaScript `Map` by default rather than a plain JS object (`{...}`). Passing a `Map` to WebCrypto (`subtle.importKey`, `subtle.deriveBits`) or other JS APIs expecting plain option objects causes runtime `TypeError` / `NotSupportedError`. Similarly, raw Python `bytes` should be converted via `to_js(salt)` for `BufferSource` arguments, and returned `ArrayBuffer` values should be read via `bytes(js.Uint8Array.new(bits).to_py())`.
- **Mitigation**: Always pass `dict_converter=js.Object.fromEntries` to `to_js(...)` for JS option dictionaries and `to_js([...])` for JS arrays.

### Workers CPU Time Budget (Free vs. Paid)
- **Free Tier**: `10 ms` CPU time per HTTP request.
  - Pure-Python PBKDF2 hashing cannot run inside `10 ms`, making native WebCrypto offloading mandatory.
  - Exact lookups (CVEs, versions, commands, single tokens) must short-circuit to D1 FTS5 without invoking embedding/vector channels.
  - Search and listing queries select slim summary fields rather than hydrating full revision payloads.
- **Paid Tier**: Higher per-request and Cron CPU budgets (up to 30 s HTTP / 30 s Cron on Workers Paid), though Memit's default architecture targets Free-tier compatibility.

### Pure-Python Packaging (`pywrangler` / `pylock.toml`)
- **Scope**: All Cloudflare Python Workers tiers.
- **Limitation**: Dependencies bundled into `python_modules/` via `uv run pywrangler sync` must be pure-Python wheels or packages supported by Pyodide (`wasm32`). Native C-extension wheels not provided by Pyodide cannot be loaded in Workers.

## 2. Cloudflare D1 (SQLite)

### Compound `SELECT` Term Limits (`SQLITE_ERROR [code: 7500]`)
- **Scope**: All D1 tiers.
- **Limitation**: Chaining too many `SELECT ... UNION ALL SELECT ...` clauses in a single SQL statement triggers `too many terms in compound SELECT: SQLITE_ERROR [code: 7500]`.
- **Mitigation**: Split multi-table diagnostics or counts into separate queries or smaller batches.

### Free vs. Paid Tier Quotas & Read/Write Amplification
- **Free Tier**: Bounded by daily row-read/row-write quotas and per-database storage limits.
- **Mitigation**:
  - `D1UserStore.get_token_and_user_by_hash` uses a single `JOIN` query instead of two sequential reads.
  - Token `last_used_at` updates are throttled (`TOKEN_LAST_USED_THROTTLE_SECONDS = 900`, 15 minutes) to avoid write amplification on every authenticated API/MCP call.
  - Access rules use isolate-local caching with invalidation on rule writes.

### API Token Scope & Manual D1 Migrations (`code 7403`)
- **Scope**: CI / Wrangler automation.
- **Limitation**: A `CLOUDFLARE_API_TOKEN` scoped solely to Workers deployment fails on `wrangler d1 migrations apply --remote` with Cloudflare API error `code: 7403`.
- **Mitigation**: D1 schema migrations are intentionally excluded from CI (`.github/workflows/deploy.yml`) and must be applied manually by an authorized operator.

## 3. Cloudflare Vectorize

### Wrangler `--preset` Allowed Values
- **Scope**: Wrangler CLI (`4.171.0`) across all tiers.
- **Limitation**: `wrangler vectorize create --preset` only accepts `@cf/baai/bge-small-en-v1.5`, `@cf/baai/bge-base-en-v1.5`, `@cf/baai/bge-large-en-v1.5`, `openai/text-embedding-ada-002`, and `cohere/embed-multilingual-v2.0`. Passing `@cf/baai/bge-m3` to `--preset` is invalid.
- **Mitigation**: Create the 1024-dimensional index explicitly with:
  ```bash
  npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
  ```

### Deploy-Time Binding Requirement
- **Scope**: All tiers.
- **Limitation**: When `wrangler.jsonc` declares a `vectorize` binding, `wrangler deploy` fails unless that index already exists in the target Cloudflare account.

## 4. Edge WAF & Container Networking

### Cloudflare Edge WAF Blocking Default Python `urllib`
- **Scope**: External HTTP clients calling `*.workers.dev`.
- **Limitation**: Requests using Python's default `urllib.request` `User-Agent` (`Python-urllib/...`) are frequently rejected with HTTP `403` by Cloudflare's edge WAF before reaching the Worker.
- **Mitigation**: Use `curl`, `httpx`, or an explicit standard `User-Agent` header when verifying live endpoints.

### IPv6 Timeouts in Docker / Dev Containers (`wrangler`)
- **Scope**: Local/containerized CLI execution.
- **Limitation**: Inside Docker containers without outbound IPv6 connectivity, Node.js (`wrangler`) may attempt IPv6 first and time out against `api.cloudflare.com`.
- **Mitigation**: Prefix container `wrangler` commands with `NODE_OPTIONS=--dns-result-order=ipv4first`.
