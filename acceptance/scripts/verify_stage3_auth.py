"""Stage 3 acceptance verification for decoupled identity and authorization over MCP.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import httpx


def post_mcp(base_url: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Send an MCP JSON-RPC call to the target Worker."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    resp = httpx.post(f"{base_url.rstrip('/')}/mcp", json=payload, headers=headers, timeout=20.0)
    if resp.status_code != 200:
        raise RuntimeError(f"MCP request failed HTTP {resp.status_code}: {resp.text}")
    return resp.json()["result"]


def verify_stage3(base_url: str, expected_commit: str | None) -> int:
    """Verify trusted source IP, public-read default, read restriction, and admin guard on live MCP."""
    root = httpx.get(f"{base_url.rstrip('/')}/", timeout=15.0)
    if root.status_code != 200:
        print(f"[stage3] FAIL: GET / returned HTTP {root.status_code}")
        return 1
    live_sha = root.json().get("build", {}).get("commit_sha")
    if expected_commit and live_sha != expected_commit:
        print(f"[stage3] FAIL: commit mismatch expected={expected_commit} live={live_sha}")
        return 1

    who_res = post_mcp(
        base_url,
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}},
    )
    who = json.loads(who_res["content"][0]["text"])

    pub_read_res = post_mcp(
        base_url,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "check_access",
                "arguments": {
                    "action": "read",
                    "page_id": "page-epel-install",
                    "categories": ["linux"],
                    "tags": ["epel"],
                    "read_restricted": False,
                },
            },
        },
    )
    pub_read = json.loads(pub_read_res["content"][0]["text"])

    restricted_read_res = post_mcp(
        base_url,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "check_access",
                "arguments": {
                    "action": "read",
                    "page_id": "page-secret",
                    "categories": ["security"],
                    "tags": ["internal"],
                    "read_restricted": True,
                },
            },
        },
    )
    restricted_read = json.loads(restricted_read_res["content"][0]["text"])

    anon_modify_res = post_mcp(
        base_url,
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "check_access",
                "arguments": {
                    "action": "modify",
                    "page_id": "page-epel-install",
                    "categories": ["linux"],
                    "tags": ["epel"],
                    "read_restricted": False,
                },
            },
        },
    )
    anon_modify = json.loads(anon_modify_res["content"][0]["text"])

    unauth_list_res = post_mcp(
        base_url,
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "list_access_rules", "arguments": {}},
        },
    )

    report = {
        "target_url": base_url,
        "live_commit_sha": live_sha,
        "whoami_authenticated": who["authenticated"],
        "whoami_source_ip_present": bool(who["source_ip"]),
        "public_read_default_allowed": pub_read["allowed"],
        "restricted_read_denied": not restricted_read["allowed"],
        "anonymous_modify_denied": not anon_modify["allowed"],
        "unauthenticated_policy_management_rejected": bool(unauth_list_res.get("isError")),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))

    ok = (
        report["whoami_authenticated"] is False
        and report["whoami_source_ip_present"] is True
        and report["public_read_default_allowed"] is True
        and report["restricted_read_denied"] is True
        and report["anonymous_modify_denied"] is True
        and report["unauthenticated_policy_management_rejected"] is True
    )
    return 0 if ok else 1


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse Stage 3 verification CLI flags."""
    parser = argparse.ArgumentParser(description="Verify Stage 3 identity and authorization over MCP.")
    parser.add_argument("--base-url", required=True, help="Target Worker base URL.")
    parser.add_argument("--expected-commit", default=None, help="Optional expected Git commit SHA.")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Run Stage 3 acceptance checks."""
    args = parse_args(argv)
    return verify_stage3(args.base_url, args.expected_commit)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
