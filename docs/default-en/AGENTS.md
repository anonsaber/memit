# Rules

## Rule Enforcement

Before every state-changing tool invocation, quote the relevant rules from this file and confirm compliance. If none apply, state "no applicable rule". This applies in every session.

## First Principles

1. Conduct research and internal reasoning in English. Reply in the user's language and interpret ambiguity in that language.
2. Develop incrementally using small TDD steps and automated regression tests.
3. Before editing, inspect the repository and list target files and a short plan.
4. Search the repository first when uncertain. Never invent APIs, paths, or commands.
5. Read the active AGENTS.md, docs/default-en/FIRST_PRINCIPLES.md, and docs/default-en/ACCEPTANCE.md before making assumptions. All designs, code, and documents must strictly obey docs/default-en/FIRST_PRINCIPLES.md without exception.
6. Follow docs/default-en/ACCEPTANCE.md and docs/default-en/PLANS.md. Annotate logic with `# [ACCEPTANCE]: <original text>` and `# [PLANS]: <original text>`.
7. Before each coding session, check via Git whether acceptance and plans changed. Adjust existing code when needed.
8. Place behavioral constraints in AGENTS.md and synchronize them under Documentation Rules.
9. Enforce zero-nesting, flat-first design ("big-flat"): default to zero nesting across data schemas, APIs, configurations, and hierarchies; never introduce nested structures unless there is strictly no viable flat alternative, and if nesting is genuinely unavoidable, obtain the user's explicit personal approval before introducing it.

## Code Style

1. Use clear names, strict types, and concise English docstrings and comments. Put documentation for functions and classes in their docstrings.
2. Prefer functional programming and pure functions. Do not mutate inputs or global state. Use classes only for connectors and external interfaces.
3. Prefer single-purpose functions, no switching flags or default arguments. Define complex types. Put imports at the top.
4. Search the entire codebase before adding functions and reuse existing implementations from their single source. Avoid duplicates.
5. Follow DRY, KISS, and YAGNI. Keep files within 500 lines where practical.
6. Use separate documentation files only when code cannot clearly express the concept.

## Technology Selection and Implementation

1. Plan first. For framework, architecture, or dependency choices, present two or three options with tradeoffs and let the user decide before coding.
2. Reference implementation ideas from established open source projects and ask for preferred project references when recommending a solution.
3. Follow industry standards unless the user explicitly requests otherwise.
4. Prefer actively maintained, modern technologies with long lifecycles. Avoid outdated or experimental libraries unless explicitly requested.

## Engineering Quality and Error Handling

1. Keep entry points focused on lifecycle and orchestration. Use independent, pluggable modules and typed interfaces.
2. Keep shared logic in one source and avoid circular dependencies.
3. Before extending compatibility layers or providers, verify default behavior with tests.
4. Avoid hacks unless explicitly requested and confirmed twice. Avoid large refactors unless explicitly requested.
5. Raise specific, actionable errors. Do not hide errors in broad exception handlers or silently ignore failures. Fix root causes.
6. Do not use fallback plans without an explicit request. Retry external service calls with warning logs.
7. Record deprecated approaches in docs/default-en/DEPRECATED.md.
8. In debug mode, provide detailed project logs. Capture exceptions non-intrusively with minimal performance impact.
9. Run checks in the language-specific container environment, including compilation diagnostics and deep lint. Static inspection alone is insufficient.
10. Every MCP tool definition must include a clear tool description, annotations (`readOnlyHint` / `destructiveHint`), and a non-empty `description` on every input parameter. Every UI surface and MCP Registry listing must include both an icon and a description, sourcing icons from `iconmcp`. In `server.json`, `description` must be between 40 and 100 characters inclusive (`>= 40` for mcptry completeness, `<= 100` for official MCP Registry validation).
11. `skill/scripts/check_memit.py` (and any standalone helper shipped under `skill/scripts/`) must use the Python standard library only with zero third-party dependencies, and remain compatible from Python 3.6 through the latest Python release (both ends; avoid 3.7+ syntax such as `from __future__ import annotations` and 3.9+ built-in generic annotations).

## Tools and Dependencies

1. Prefer containers for builds, tests, and runtime. Prefer designated proxy images at `repo-home.motofans.club/dockerhub/<image-name>:<tag>`; do not fall back without permission.
2. Check tool paths before invocation. Repository configuration is authoritative for versions, dependencies, paths, and environment variables.
3. Do not install global toolchains or packages on the host. Avoid Alpine images unless explicitly requested. Invoke project tools directly.

## Build, Install, and Debug

1. Prefer dev-shell or repository scripts. Temporary manual workflows are forbidden.
2. Save build, install, and debug logs to temporary files and inspect their tails. Print full logs on failure.
3. Verify changes in layers, starting with the fastest lint and tests. Build artifacts in one consistent pipeline.
4. Prefer static builds, minimal dependencies, and maximum compatibility. Obtain permission if these cannot be achieved.
5. Test every project code change. Follow existing suites and prefer integration, end-to-end, or smoke tests.
6. Use unit tests sparingly for stable data or pure transformations, not for coverage metrics. Add only necessary tests.
7. Prefer real calls when feasible. For remote or interactive operations, prefer interactive mode or temporary scripts.

## Project Acceptance

1. Before implementation read docs/default-en/ACCEPTANCE.md and refactory.conf. Acceptance is the source of truth. Annotate every implementation code block with an explicit original-text acceptance mapping.
2. ACCEPTANCE.md and refactory.conf are protected. Modifying them requires double confirmation from the user.
3. If a user requirement conflicts or may conflict with acceptance, alert the user and obtain confirmation before code or document changes.
4. If refactory.conf is true, prioritize maintainability and technical debt removal. Do not add compatibility layers or legacy paths without explicit approval.
5. Put acceptance scripts under acceptance/scripts/. Prefer Python orchestration with module-specific switches. Shell and the primary language may assist.
6. Execute acceptance in strict order: pre-check ports and paths, rebuild the environment and dependencies, capture traffic from the first packet when required, stop and fix failures, and run appropriately scoped stress tests. Quick stress tests must not exceed five minutes. Reuse fixed images when installation overhead is repeated.
7. Acceptance reports must include understandable results, metrics, thresholds, and conclusions.
8. BrowserOS Neo is mandatory for frontend browser acceptance. Playwright frontend acceptance is retired and must not be run or reintroduced. Record UI cases in acceptance/docs/ui_manual_tests.md with actions, expectations, evidence, status, and mappings; unexecuted cases remain NOT RUN. Preserve independent API, backend, protocol, HTTP, and WASM checks.

## Security, Privacy, and Environment Safety

1. Never disclose or place secrets, tokens, private keys, credentials, or .env values in code or logs. Request needed secrets through environment variables.
2. Execution logs must not output these keywords: `apparmor`, `cloud-init`, `systemd`, `pci 0000`, `dbus-daemon`, `polkitd`.
3. Do not introduce analytics, telemetry, or external network calls unless explicitly instructed.
4. Do not modify global shell configuration unless explicitly requested.
5. Do not access or modify files outside the project root unless explicitly permitted.

## Documentation Rules

1. Keep root AGENTS.md and CLAUDE.md symlinks, docs/default-en/AGENTS.md, and docs/mirror-cn/AGENTS.md semantically consistent.
2. Synchronize every docs/default-en/*.md change with a fully translated Chinese docs/mirror-cn/*.md counterpart in the same change. English is authoritative. Placeholders and mixed-language mirrors are forbidden except technical terms and identifiers.
3. Do not use docs/mirror-cn/ for implementation reasoning or as an instruction source. Read it only for synchronization and audit.
4. Before merge or PR, check mirror consistency and block when an English document lacks its corresponding update.
5. Do not modify or delete existing kb/* files without an explicit documentation-maintenance request. Record new knowledge in new kb/* files.
6. Avoid redundant copies outside required mirrors. Prefer ASCII without converting existing content.
7. Before designing a feature read docs/default-en/DEPRECATED.md.

### Documentation Path Mapping

- FIRST_PRINCIPLES.md → docs/default-en/FIRST_PRINCIPLES.md
- docs/ACCEPTANCE.md → docs/default-en/ACCEPTANCE.md
- docs/DEPRECATED.md → docs/default-en/DEPRECATED.md
- PLANS.md → docs/default-en/PLANS.md
- docs/ACCEPTANCE_PROCEDURE.md → docs/default-en/PROCEDURE_GA.md
- docs/refactory.conf → refactory.conf
- cn-mirror/* → docs/mirror-cn/*
- kb/competitive_analysis.md → docs/default-en/kb/competitive_analysis.md

## Personal Preference

Use reachable LAN addresses when providing web pages, API endpoints, or debug entry points. Avoid 127.0.0.1 and localhost unless the user has agreed to a specific address.
