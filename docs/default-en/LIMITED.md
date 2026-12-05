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

## 5. Outbound Email Sending

### SMTP Port 25 Is Blocked on Workers
- **Scope**: All Cloudflare Workers tiers.
- **Limitation**: Workers cannot create outbound TCP connections on port `25`. A Worker cannot deliver mail directly to a recipient MX server, and it cannot run a mail server.
- **Mitigation**: Hand the message to a submission server instead of delivering it directly.

### SMTP on Ports 465/587 Requires the TCP Sockets API
- **Scope**: All Cloudflare Workers tiers; Python Workers in particular.
- **Limitation**: Submission ports `465` (implicit TLS) and `587` (STARTTLS) are reachable only through the TCP sockets API (`connect()` from `cloudflare:sockets`). In a JavaScript Worker this is usable with `nodejs_compat` (for example nodemailer), but a Python Worker has no equivalent mail library: SMTP would have to be hand-rolled over JS sockets through the Pyodide FFI, which is fragile and untested.
- **Mitigation**: Do not use SMTP from the Worker. Send through an HTTP interface instead (see below).

### Cloudflare Email Sending on the Free Plan Reaches Verified Addresses Only
- **Scope**: Cloudflare Workers Free vs. Paid.
- **Limitation**: On the Workers Free plan, Email Sending delivers only to verified destination addresses in the account (up to 200 addresses, each must click a verification link first). Sending to any other address throws `E_RECIPIENT_PLAN_RESTRICTED`. Sending to arbitrary recipients — for example a verification code or password-reset link to a registering user's own address — requires Workers Paid ($5 per month minimum, 3,000 emails per month included, then $0.35 per 1,000).
- **Mitigation**: Do not rely on Cloudflare Email Sending while on the Free plan for user-facing mail. Use an HTTP mail interface (see below).

### Outbound Mail Must Go Through an HTTP Interface
- **Scope**: All Cloudflare Workers tiers.
- **Limitation**: The only transport a Worker can rely on is HTTPS `fetch()` (port `443`). Port `25` is blocked outright, and SMTP on `465`/`587` needs the TCP sockets API plus a mail library the Python runtime does not have.
- **Mitigation**: Send mail by calling an HTTP mail API with `fetch()`. Credentials (API key or token) must be stored as a Worker secret (`wrangler secret put`), never in `wrangler.jsonc` or in code. The sending identity and deliverability (SPF/DKIM/DMARC) belong to the mail provider, not to the Worker.

### Outbound Mail Goes Through JMAP (Self-Hosted)
- **Scope**: All Cloudflare Workers tiers.
- **Current setup**: The Worker sends user-facing mail (registration verification, password reset, already-registered notice) through a self-hosted JMAP server over HTTPS (`fetch()`, port `443`), following RFC 8620/8621: one `GET` on the session URL to discover `apiUrl` and the mail account, then one `POST` carrying `Email/set` (create the message) plus `EmailSubmission/set` (submit it). No SMTP and no Cloudflare Email Sending are involved.
- **Configuration**: `JMAP_SESSION_URL`, `JMAP_USERNAME`, `JMAP_PASSWORD` (Worker secrets, `wrangler secret put`); optional `JMAP_FROM_EMAIL` (defaults to the username). No host is hardcoded in code. When any of the three required values is unset, sending is disabled and account flows degrade to generic responses without mail.
- **Tokens**: Email links carry stateless HS256 signed tokens (`MEMIT_EMAIL_TOKEN_SECRET` Worker secret). Password-reset tokens expire after 1 hour, verification tokens after 24 hours; each token is bound to the current password hash, so it dies automatically when the password changes.
- **Migration note**: Registration verification needs the `email_verified` column from migration `0007_email_verified.sql`. The code degrades gracefully when the migration has not been applied yet (verification reports unavailable instead of failing), and existing users are backfilled as verified. Login is never gated on verification.
