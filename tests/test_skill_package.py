"""Skill package checks: frontmatter, references, deterministic build, contract sync.

These tests guard the distributable skill (``skill.zip`` served at
``/download/skill.zip``): if the contract, the endpoints, or the setup
steps change without updating ``skill/``, the package is stale and this
suite fails.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = PROJECT_ROOT / "skill"
BUILD_SCRIPT = PROJECT_ROOT / "scripts" / "build_skill_zip.py"


def load_build_script():
    """Load scripts/build_skill_zip.py as a module without importing the package."""
    spec = importlib.util.spec_from_file_location("build_skill_zip", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_skill_frontmatter_names_memit() -> None:
    skill_md = SKILL_DIR / "SKILL.md"
    assert skill_md.is_file(), "skill/SKILL.md is required"
    text = skill_md.read_text(encoding="utf-8")
    assert text.startswith("---\n"), "SKILL.md must start with a YAML frontmatter block"
    end = text.find("\n---", 4)
    assert end != -1, "SKILL.md frontmatter block is unterminated"
    fields = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    assert fields.get("name") == "memit"
    assert fields.get("description"), "SKILL.md frontmatter needs a description"


def test_skill_references_exist() -> None:
    skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    referenced = set(re.findall(r"references/[A-Za-z0-9_.-]+\.md", skill_md))
    assert referenced, "SKILL.md should reference at least one file under references/"
    for ref in sorted(referenced):
        assert (SKILL_DIR / ref).is_file(), f"SKILL.md references missing file: {ref}"
    scripts = set(re.findall(r"scripts/[A-Za-z0-9_.-]+\.py", skill_md))
    for ref in sorted(scripts):
        # A scripts/ mention is either a skill-local script (skill/scripts/)
        # or a repository script (scripts/ at the repo root, e.g. the zip
        # builder); exactly one of the two must exist.
        assert (SKILL_DIR / ref).is_file() or (PROJECT_ROOT / ref).is_file(), (
            f"SKILL.md references missing file: {ref}"
        )


def test_skill_zip_builds_deterministically(tmp_path: Path) -> None:
    module = load_build_script()
    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"
    module.build_zip(SKILL_DIR, first)
    module.build_zip(SKILL_DIR, second)
    assert first.read_bytes() == second.read_bytes(), "skill.zip build is not deterministic"
    with zipfile.ZipFile(first) as zf:
        names = zf.namelist()
        assert "memit/SKILL.md" in names
        assert "memit/skill.json" in names
        assert names == sorted(names), "zip entries must be sorted"
        assert all(name.startswith("memit/") for name in names)


def test_skill_json_matches_live_contract(tmp_path: Path) -> None:
    import sys

    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    from wiki.contract import API_VERSION, FIELD_COUNT, SCHEMA_VERSION

    module = load_build_script()
    out_path = tmp_path / "skill.zip"
    manifest = module.build_zip(SKILL_DIR, out_path)
    assert manifest["name"] == "memit"
    assert manifest["api_version"] == API_VERSION
    assert manifest["schema_version"] == SCHEMA_VERSION
    assert manifest["field_count"] == FIELD_COUNT
    with zipfile.ZipFile(out_path) as zf:
        embedded = json.loads(zf.read("memit/skill.json").decode("utf-8"))
    assert embedded == manifest
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
    assert len(digest) == 64
