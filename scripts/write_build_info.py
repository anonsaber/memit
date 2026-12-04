"""Generate src/wiki/build_info.py from Git metadata prior to Worker deployment.

# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
"""

from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TARGET_FILE = PROJECT_ROOT / "src" / "wiki" / "build_info.py"


def read_git_value(args: list[str]) -> str:
    """Run a read-only git command and return stripped stdout."""
    result = subprocess.run(
        ["git", *args],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def collect_build_info() -> dict[str, str]:
    """Collect commit metadata and UTC deployment timestamp."""
    commit_sha = os.environ.get("GITHUB_SHA") or read_git_value(["rev-parse", "HEAD"])
    commit_short = read_git_value(["rev-parse", "--short", commit_sha])
    commit_subject = read_git_value(["log", "-1", "--format=%s", commit_sha])
    commit_time = read_git_value(["log", "-1", "--format=%cI", commit_sha])
    git_ref = (
        os.environ.get("GITHUB_REF_NAME")
        or read_git_value(["rev-parse", "--abbrev-ref", "HEAD"])
    )
    deployed_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "service": "memit",
        "commit_sha": commit_sha,
        "commit_short": commit_short,
        "commit_subject": commit_subject,
        "commit_time": commit_time,
        "git_ref": git_ref,
        "deployed_at": deployed_at,
    }


def render_module(info: dict[str, str]) -> str:
    """Render deterministic Python module source for BUILD_INFO."""
    formatted = json.dumps(info, indent=4, ensure_ascii=False)
    return (
        '"""Build and deployment metadata generated prior to Worker deployment.\n\n'
        "# [PLANS]: 1. Establish a reproducible Python Workers development environment "
        "and verify official MCP SDK and validation dependencies against the target "
        'runtime and free-tier CPU limits.\n"""\n\n'
        "from __future__ import annotations\n\n"
        f"BUILD_INFO: dict[str, str] = {formatted}\n"
    )


def main() -> int:
    """Write current Git build metadata into src/wiki/build_info.py."""
    info = collect_build_info()
    TARGET_FILE.write_text(render_module(info), encoding="utf-8")
    print(f"[build_info] Wrote {TARGET_FILE} for commit {info['commit_short']} ({info['git_ref']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
