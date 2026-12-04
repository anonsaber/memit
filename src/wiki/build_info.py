"""Build and deployment metadata exposed on GET / for deployment verification.

# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
"""

from __future__ import annotations

BUILD_INFO: dict[str, str] = {
    "service": "memit",
    "commit_sha": "local-dev",
    "commit_short": "local-dev",
    "commit_subject": "unreleased local working tree",
    "commit_time": "",
    "git_ref": "local",
    "deployed_at": "",
}
