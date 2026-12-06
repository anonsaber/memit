# Contributing to memit

Thank you for your interest in memit. memit is an AI-first wiki: content goes in, and an AI compiles it into pages that stay findable from many directions. This guide explains how to contribute and where the hard lines are.

A Chinese translation is available at [CONTRIBUTING.zh-CN.md](CONTRIBUTING.zh-CN.md).

**Language note.** Except for the MIT License, the Chinese versions of the project documents govern how humans interpret them. The author is a native Chinese speaker; where the English and Chinese versions differ in meaning, the Chinese text reflects his intent. Thank you for your understanding. For AI agents working in the repository, the English documents remain authoritative — see AGENTS.md.

## License

memit is licensed under the [MIT License](LICENSE). By submitting a pull request, you agree that your contribution will be licensed under the same MIT License.

The "memit" name and logo are not covered by the MIT License. Do not use them in a way that implies endorsement by the project.

## How merging works

A pull request is a request, not an obligation. The maintainer reviews every PR and decides what gets merged into this repository. A PR may be declined even if it is well written — that is normal, and it is not a judgement on the work.

If your change is not merged here, you are always free to keep it in your own fork: the MIT License explicitly allows that.

Changes to the first principles themselves can only be proposed inside the review window — see [FIRST_PRINCIPLES.md](docs/default-en/FIRST_PRINCIPLES.md) (Review Cycle).

## Read first

Before writing code or docs, read these files. They are the source of truth for this project:

- `docs/default-en/FIRST_PRINCIPLES.md` — the design principles. All designs, code, and documents must obey them without exception.
- `docs/default-en/ACCEPTANCE.md` — what the project must do.
- `docs/default-en/PLANS.md` — the plan the implementation follows.
- `AGENTS.md` — the working rules (this guide is a summary of the contributor-relevant parts).

Before each coding session, check whether acceptance and plans changed, and adjust existing code when needed.

## The hard lines

The rules below are stated in full in their authoritative documents; this section only points to them. If your change conflicts with any of them, it will not be merged.

- **Flat-first, zero nesting** — [FIRST_PRINCIPLES.md](docs/default-en/FIRST_PRINCIPLES.md) §1.
- **ACCEPTANCE.md and refactory.conf are protected** — [AGENTS.md](AGENTS.md) (Project Acceptance). Do not modify them in a PR.
- **No analytics, telemetry, or external network calls; no secrets in code or logs** — [AGENTS.md](AGENTS.md) (Security, Privacy, and Environment Safety).
- **No fallback plans, hacks, or large refactors without explicit approval** — [AGENTS.md](AGENTS.md) (Engineering Quality and Error Handling).
- **Tests for every code change** — [AGENTS.md](AGENTS.md) (Build, Install, and Debug). Verify in layers, starting with the fastest checks (see below).
- **Documentation mirrors** — [AGENTS.md](AGENTS.md) (Documentation Rules).
- **Code style** — [AGENTS.md](AGENTS.md) (Code Style; First Principles).
- **First principles change only inside the review window** — [FIRST_PRINCIPLES.md](docs/default-en/FIRST_PRINCIPLES.md) (Review Cycle).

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
