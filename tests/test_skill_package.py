"""Skill package checks: frontmatter, references, deterministic build, contract sync.

These tests guard the distributable skill (``skill.zip`` served at
``/download/skill.zip``): if the contract, the endpoints, or the setup
steps change without updating ``skill/``, the package is stale and this
suite fails. The Worker builds the zip itself from the embedded module
(``src/wiki/skill_package.py``), so the suite also guards that the module
is in sync with ``skill/`` and that the Worker's zip matches the local
build.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import sys
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = PROJECT_ROOT / "skill"
BUILD_SCRIPT = PROJECT_ROOT / "scripts" / "build_skill_zip.py"
GENERATE_SCRIPT = PROJECT_ROOT / "scripts" / "generate_skill_package.py"

sys.path.insert(0, str(PROJECT_ROOT / "src"))


def load_build_script():
    """Load scripts/build_skill_zip.py as a module without importing the package."""
    spec = importlib.util.spec_from_file_location("build_skill_zip", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_generate_script():
    """Load scripts/generate_skill_package.py as a module."""
    spec = importlib.util.spec_from_file_location("generate_skill_package", GENERATE_SCRIPT)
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


def test_embedded_skill_package_in_sync(tmp_path: Path) -> None:
    """The committed src/wiki/skill_package.py must match skill/ exactly.

    A forgotten regeneration ships a stale skill, so this fails CI until
    the module is regenerated and committed with the skill change.
    """
    module = load_generate_script()
    regenerated = tmp_path / "skill_package.py"
    module.generate(SKILL_DIR, regenerated)
    committed = PROJECT_ROOT / "src" / "wiki" / "skill_package.py"
    assert committed.is_file(), "src/wiki/skill_package.py is required"
    assert regenerated.read_bytes() == committed.read_bytes(), (
        "src/wiki/skill_package.py is out of sync with skill/; "
        "run: uv run python scripts/generate_skill_package.py"
    )


def test_worker_zip_matches_local_build(tmp_path: Path) -> None:
    """The zip the Worker builds must match the local build file for file.

    Only the manifest's version/built_at may differ: the local build
    stamps the git commit, the Worker stamps the deployed commit from
    BUILD_INFO. Contract values in both manifests must agree.
    """
    from wiki.build_info import BUILD_INFO
    from wiki.skill_zip import build_skill_zip_bytes

    module = load_build_script()
    local_path = tmp_path / "skill.zip"
    module.build_zip(SKILL_DIR, local_path)
    with zipfile.ZipFile(local_path) as zf:
        local_entries = {name: zf.read(name) for name in zf.namelist()}
    worker_bytes = build_skill_zip_bytes()
    with zipfile.ZipFile(io.BytesIO(worker_bytes)) as zf:
        worker_entries = {name: zf.read(name) for name in zf.namelist()}
    assert sorted(worker_entries) == sorted(local_entries)
    for name in sorted(local_entries):
        if name == "memit/skill.json":
            continue
        assert worker_entries[name] == local_entries[name], f"entry differs: {name}"
    local_manifest = json.loads(local_entries["memit/skill.json"])
    worker_manifest = json.loads(worker_entries["memit/skill.json"])
    for key in ("api_version", "schema_version", "field_count"):
        assert worker_manifest[key] == local_manifest[key], f"manifest {key} differs"
    assert worker_manifest["version"] == BUILD_INFO.get("commit_sha", "local-dev")
    assert worker_manifest["version"], "manifest version must not be empty"
