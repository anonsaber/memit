# Runtime, Platform, and Tier Traps (anti-prior quick reference)

Verified traps hit while building and operating Memit. Format: forbidden path | real root cause | correct approach. Read before any infra, deploy, or quota-sensitive work.

## Cloudflare Workers runtime

| Forbidden / vetoed | Real root cause | Correct approach |
| --- | --- | --- |
| PBKDF2 iterations above `100,000` via `crypto.subtle.deriveBits` | workerd WebCrypto caps `iterations` at 100,000; higher counts (e.g. 600,000) throw `NotSupportedError` → `500` during register/login | Keep `WEBCRYPTO_PBKDF2_ITERATIONS = 100_000` (`src/wiki/auth/users.ts`) |
| Python (Pyodide) Workers runtime | Pyodide baseline ~68 MB of the 128 MB isolate limit (same on Free and Paid) → recurring Error 1102; request-time dynamic imports count against per-request limits | TypeScript Worker; never reintroduce a Python Worker runtime |
| Hand-rolled PBKDF2 loops, embedding/vector channels for exact lookups, hydrating full revision payloads in search/listing | Free tier allows only `10 ms` CPU per HTTP request | Native WebCrypto; short-circuit exact lookups (CVEs, versions, commands, single tokens) to D1 FTS5; select slim summary fields. Paid tier: 30 s HTTP / 30 s Cron, but the default architecture targets Free |

## Cloudflare D1

| Forbidden / vetoed | Real root cause | Correct approach |
| --- | --- | --- |
| Long `SELECT ... UNION ALL SELECT ...` chains in one statement | `too many terms in compound SELECT: SQLITE_ERROR [code: 7500]` (all D1 tiers) | Split multi-table diagnostics/counts into separate queries or smaller batches |
| Two sequential reads for token auth; writing `last_used_at` on every call | Free tier daily row-read/write quotas; read/write amplification | `D1UserSettingsStore::getTokenAndUserByHash` single `JOIN`; `TOKEN_LAST_USED_THROTTLE_SECONDS = 900` throttle; isolate-local access-rule cache invalidated on rule writes (`src/wiki/auth/users.ts`) |
| `wrangler d1 migrations apply --remote` from the deploy token | A `CLOUDFLARE_API_TOKEN` scoped to Workers deployment fails with API error `code: 7403` | D1 migrations are intentionally excluded from CI (`.github/workflows/deploy.yml`); Memit runs forward-only schema migrations automatically in the application layer on first D1 access (`src/wiki/storage/migrations.ts::ensureD1Migrations`) with isolate-level caching (zero manual `wrangler d1 migrations apply` required) |

## Cloudflare Vectorize

| Forbidden / vetoed | Real root cause | Correct approach |
| --- | --- | --- |
| `wrangler vectorize create --preset @cf/baai/bge-m3` | Wrangler 4.171.0 `--preset` whitelist excludes `bge-m3` (only bge-small/base/large-en-v1.5, ada-002, embed-multilingual-v2.0) | `npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine` (must match `EMBEDDING_MODEL`/`EMBEDDING_DIMENSIONS` in `src/wiki/vector-index.ts`) |
| `wrangler deploy` with a `vectorize` binding but no existing index | Deploy fails: the index must already exist in the target account | Create the index before the first deploy |

## Edge WAF & container networking

| Forbidden / vetoed | Real root cause | Correct approach |
| --- | --- | --- |
| Python default `urllib` `User-Agent` against `*.workers.dev` | Cloudflare edge WAF rejects `Python-urllib/...` with HTTP `403` before the Worker sees it | Use `curl`, `httpx`, or an explicit `User-Agent` (e.g. `check_memit.py` sends `memit-check/1.0`) |
| Container `wrangler` without IPv4 preference | Node tries IPv6 first inside Docker without outbound IPv6 and times out against `api.cloudflare.com` | Prefix with `NODE_OPTIONS=--dns-result-order=ipv4first` |

## Outbound email

| Forbidden / vetoed | Real root cause | Correct approach |
| --- | --- | --- |
| Direct MX delivery from a Worker (port 25) | Workers cannot open outbound TCP on port 25; no mail server in a Worker | Hand messages to a submission service over HTTPS |
| SMTP 465/587 from the Worker | Reachable only via TCP sockets API (`connect()` from `cloudflare:sockets`) + `nodejs_compat`; Memit does not use SMTP | HTTP mail interface only |
| Cloudflare Email Sending on the Free plan for user-facing mail | Free plan delivers only to account-verified addresses (max 200); anything else throws `E_RECIPIENT_PLAN_RESTRICTED`; arbitrary recipients require Workers Paid ($5/mo min) | Self-hosted JMAP over HTTPS `fetch()` |
| Hardcoding the mail host | The transport is configuration, not code | `JMAP_SESSION_URL` / `JMAP_USERNAME` / `JMAP_PASSWORD` / optional `JMAP_FROM_EMAIL` as Worker secrets (`src/wiki/jmap-mail.ts`); unset → sending disabled, account flows degrade to generic responses |

JMAP flow (RFC 8620/8621): one `GET` on the session URL discovers `apiUrl` + account, then one `POST` with `Email/set` (create) + `EmailSubmission/set` (submit). Email links carry stateless HS256 tokens (`MEMIT_EMAIL_TOKEN_SECRET`); reset tokens expire after 1 h, verification after 24 h (`RESET_TOKEN_TTL_HOURS` / `VERIFY_TOKEN_TTL_HOURS` in `src/wiki/email-tokens.ts`), each bound to the current password hash so it dies on password change. Registration verification depends on migration `0007_email_verified.sql`; before it is applied, verification reports unavailable instead of failing, and login is never gated on verification.
