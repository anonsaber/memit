#!/usr/bin/env python3
"""Build the distributable memit skill package (skill.zip).

Packs the ``skill/`` source directory into a deterministic zip with a
top-level ``memit/`` directory, so unzipping it into any agent skills
directory (e.g. ``~/.claude/skills/``, ``~/.codex/skills/``) yields a
working ``memit`` skill. A generated ``memit/skill.json`` records the
source commit, contract version, and field count the package was built
from, so a downloaded copy can be checked for freshness.

Usage:
    uv run python scripts/build_skill_zip.py [--out dist/skill.zip]

Determinism: entries are sorted, timestamps are fixed to 1980-01-01, and
file modes are normalized, so rebuilding the same source produces
byte-identical output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR_NAME = "skill"
ZIP_DIR_NAME = "memit"
FIXED_DATE = (1980, 1, 1, 0, 0, 0)


def read_git_value(args: list[str]) -> str:
    """Run a read-only git command, returning '' when git is unavailable."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""
    return result.stdout.strip()


def load_contract_values() -> dict[str, object]:
    """Import the live contract constants so skill.json never drifts from code."""
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    from wiki.contract import API_VERSION, FIELD_COUNT, SCHEMA_VERSION

    return {
        "api_version": API_VERSION,
        "schema_version": SCHEMA_VERSION,
        "field_count": FIELD_COUNT,
    }


def validate_skill_frontmatter(skill_md: Path) -> None:
    """Require a SKILL.md frontmatter block naming this skill (name: memit)."""
    text = skill_md.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{skill_md}: missing YAML frontmatter block")
    end = text.find("\n---", 4)
    if end == -1:
        raise ValueError(f"{skill_md}: unterminated YAML frontmatter block")
    frontmatter = text[4:end]
    fields = {}
    for line in frontmatter.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    if fields.get("name") != "memit":
        raise ValueError(f"{skill_md}: frontmatter name must be 'memit'")
    if not fields.get("description"):
        raise ValueError(f"{skill_md}: frontmatter description must not be empty")


def collect_skill_files(skill_dir: Path) -> list[Path]:
    """All files under skill/, sorted by relative POSIX path.

    Generated artifacts (__pycache__, *.pyc, editor backups) are excluded so
    a local check or compile never leaks into the published package.
    """
    files = [
        p
        for p in skill_dir.rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and p.suffix not in {".pyc", ".pyo"}
        and not p.name.endswith("~")
    ]
    return sorted(files, key=lambda p: p.relative_to(skill_dir).as_posix())


def build_timestamp() -> str:
    """Build time from the git commit timestamp, so rebuilds are byte-identical.

    Falls back to SOURCE_DATE_EPOCH when set, and to a fixed value when the
    source is not a git checkout at all.
    """
    import os

    commit_time = read_git_value(["log", "-1", "--format=%cI"])
    if commit_time:
        return commit_time
    epoch = os.environ.get("SOURCE_DATE_EPOCH", "")
    if epoch.isdigit():
        return datetime.fromtimestamp(int(epoch), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return "1980-01-01T00:00:00Z"


def build_zip(skill_dir: Path, out_path: Path) -> dict[str, object]:
    """Write the deterministic zip; return its manifest for skill.json."""
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        raise ValueError(f"{skill_dir}: SKILL.md is required")
    validate_skill_frontmatter(skill_md)
    files = collect_skill_files(skill_dir)

    commit = read_git_value(["rev-parse", "HEAD"]) or "dev"
    contract = load_contract_values()
    manifest = {
        "name": "memit",
        "version": commit,
        "built_at": build_timestamp(),
        "source": "https://github.com/anonsaber/memit",
        **contract,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in files:
            arcname = f"{ZIP_DIR_NAME}/{path.relative_to(skill_dir).as_posix()}"
            info = zipfile.ZipInfo(arcname, date_time=FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
        info = zipfile.ZipInfo(f"{ZIP_DIR_NAME}/skill.json", date_time=FIXED_DATE)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        zf.writestr(info, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="dist/skill.zip", help="output zip path")
    parser.add_argument("--source-dir", default=SKILL_DIR_NAME, help="skill source directory")
    args = parser.parse_args(argv)

    skill_dir = PROJECT_ROOT / args.source_dir
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = PROJECT_ROOT / out_path
    manifest = build_zip(skill_dir, out_path)
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
    print(f"built {out_path} ({out_path.stat().st_size} bytes, sha256 {digest})")
    print(json.dumps(manifest, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
