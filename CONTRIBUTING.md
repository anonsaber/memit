# Contributing to memit

Thank you for your interest in memit. memit is an AI-first wiki: content goes in, and an AI compiles it into pages that stay findable from many directions. This guide explains how to contribute and where the hard lines are.

English is the authoritative version of this guide. A Chinese translation is available at [CONTRIBUTING.zh-CN.md](CONTRIBUTING.zh-CN.md).

## License

memit is licensed under the [MIT License](LICENSE). By submitting a pull request, you agree that your contribution will be licensed under the same MIT License.

The "memit" name and logo are not covered by the MIT License. Do not use them in a way that implies endorsement by the project.

## How merging works

A pull request is a request, not an obligation. The maintainer reviews every PR and decides what gets merged into this repository. A PR may be declined even if it is well written — that is normal, and it is not a judgement on the work.

If your change is not merged here, you are always free to keep it in your own fork: the MIT License explicitly allows that.

## Read first

Before writing code or docs, read these files. They are the source of truth for this project:

- `docs/default-en/FIRST_PRINCIPLES.md` — the design principles. All designs, code, and documents must obey them without exception.
- `docs/default-en/ACCEPTANCE.md` — what the project must do.
- `docs/default-en/PLANS.md` — the plan the implementation follows.
- `AGENTS.md` — the working rules (this guide is a summary of the contributor-relevant parts).

Before each coding session, check whether acceptance and plans changed, and adjust existing code when needed.

## The hard lines

These are not negotiable in a PR. If your change conflicts with one of them, it will not be merged.

1. **Flat-first, zero nesting.** The wiki contract is 36 flat top-level fields ("big-flat"). Do not introduce nested structures unless there is strictly no viable flat alternative — and if nesting is genuinely unavoidable, get the maintainer's explicit approval first.
2. **ACCEPTANCE.md and refactory.conf are protected.** Do not modify them in a PR. Changes to these files require the maintainer's double confirmation, handled outside the PR process.
3. **No analytics, telemetry, or external network calls** unless explicitly approved. Never put secrets, tokens, private keys, credentials, or `.env` values in code or logs.
4. **No fallback plans** without an explicit request. No hacks, and no large refactors, without explicit approval.
5. **Tests for every code change.** Follow the existing suites; prefer integration, end-to-end, or smoke tests. Verify in layers, starting with the fastest checks (see below).
6. **Documentation mirrors.** Every change to a `docs/default-en/*.md` file must ship with a fully translated `docs/mirror-cn/*.md` counterpart in the same PR. English is authoritative. Placeholders and mixed-language mirrors are not accepted. Do not modify or delete existing `docs/default-en/kb/*` files without a documentation-maintenance request; record new knowledge in new `kb/*` files.
7. **Code style.** Clear names, strict types, concise English docstrings and comments. Prefer pure functions; use classes only for connectors and external interfaces. Keep files within 500 lines where practical. Annotate logic with `# [ACCEPTANCE]: <original text>` and `# [PLANS]: <original text>` so every implementation maps back to the acceptance text.

## Making a change

1. Fork the repository and create a focused branch. Keep each PR small and about one thing.
2. Search the codebase before adding functions and reuse existing implementations. Avoid duplicates.
3. Write tests first (small TDD steps), then implement.
4. Run the checks (see below) and make sure they pass.
5. Open a PR describing what changed and why. Link any related issue.

## Checks

Python 3.12+ (the project uses `uv`). From the repository root:

```bash
ruff check src tests acceptance scripts/write_build_info.py
mypy src
PYTHONPATH=src pytest -v
```

CI runs the same checks. A PR with failing checks will not be merged.

## Reporting issues

Open an issue for bugs, questions, or proposals. For a change in direction (framework, architecture, dependency), open an issue first and let the maintainer decide before you write code.
