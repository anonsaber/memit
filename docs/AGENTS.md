# Rules

Reply in the user's language; research and reason in English. Load referenced documents on demand; never preload all of them.

## Hard guardrails (never compromise)

1. Zero nesting, flat-first ("big-flat"): never introduce nested structures in data schemas, APIs, or configuration unless no viable flat alternative exists and the maintainer approves in writing.
2. Honest gates: never loosen thresholds, extend timeouts, add masking retries, or skip checks to make a pass. Missing prerequisites are reported as `NOT_AVAILABLE` / `SKIPPED`.
3. No fabricated evidence, citations, or filler in wiki submissions; "unknown" requires the checked material, its exact source location, and why the value is unestablishable.
4. No secrets, tokens, keys, or credentials in code or logs; use environment variables. Logs must not contain: `apparmor`, `cloud-init`, `systemd`, `pci 0000`, `dbus-daemon`, `polkitd`.
5. No analytics, telemetry, or external network calls unless instructed; nothing outside the project root or global shell config is modified.
6. Protected files: `docs/ACCEPTANCE.md` and `refactory.conf` change only with the user's double confirmation. Any requirement that may conflict with acceptance stops for confirmation first.
7. BrowserOS Neo is mandatory for frontend browser acceptance; Playwright is retired and must not return. Record UI cases in `acceptance/docs/ui_manual_tests.md`; unexecuted cases stay `NOT RUN`.
8. `skill/scripts/*.py` uses the Python standard library only (zero third-party imports), compatible with Python 3.6 through latest.
9. Containers prefer `repo-home.motofans.club/dockerhub/<image>:<tag>` proxy images; no fallback without permission, no Alpine, no host-global toolchain installs; invoke project tools directly.
10. MCP tools need a clear description, `readOnlyHint`/`destructiveHint` annotations, and a non-empty description on every input parameter; `server.json` `description` stays 40–100 chars. Enforced by `tests/http-mcp-pages.test.ts`.

## Intent confirmation

When the user (typically in Chinese) requests changes involving complex tradeoffs, non-obvious architecture or operational assumptions, or ambiguity, first restate the concrete plan in Chinese and wait for confirmation before editing.

## Documentation

English is the single source of truth for all internal and developer documentation. User-facing surfaces (`README.md`, `README.zh-CN.md`) stay bilingual. There is no Chinese mirror tree; do not recreate `docs/mirror-cn/`. Cite code as `path::symbol`, never `file:line`. Style is enforced by `npm run check:docs` (`scripts/check_docs.mjs`): entry-file size budget, no `file:line` anchors, no broken links, CJK whitelist in `docs/` and `skill/`, Playwright ban.

## On-demand document routing

- `docs/FIRST_PRINCIPLES.md` — five product principles; frozen outside its 180-day review windows.
- `docs/ACCEPTANCE.md` — acceptance criteria; source of truth for what "done" means.
- `docs/REQUIREMENTS.md` — active product requirements and pain points.
- `docs/LIMITED.md` — verified platform/tier traps; read before infra, deploy, or quota work.
- `docs/DEPRECATED.md` — retired approaches; read before designing a feature.
- `docs/STRUCTURED_DATA.md` — contract pointers; the live `/mcp` `get_wiki_contract` response is authoritative.

## Working style

Plan before editing: list target files and a short plan; search the repository instead of assuming; never invent APIs, paths, or commands. Develop in small TDD steps and test every change. Prefer pure, single-purpose, strictly typed functions; keep files under 500 lines where practical. For framework, architecture, or dependency choices, present options with tradeoffs and let the user decide first. Raise specific, actionable errors; no broad handlers or silent fallbacks. Verify in layers: typecheck, guard scripts (`check:brand`, `check:docs`), tests. Serve pages, endpoints, and debug entry points on reachable LAN addresses, never `127.0.0.1`/`localhost`.
