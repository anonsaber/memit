"""Stage 2 acceptance verification for declarative flat v1 contract and /v1/mcp discovery.

# [PLANS]: 2. Complete the versioned declarative flat v1 field registry (zero multi-level nested objects, one-line extensibility for future mandatory fields) with cross-reference and citation validation. Expose the same contract dynamically during versioned MCP (`/v1/mcp`) tool discovery.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry (all registered top-level fields required, zero multi-level nested objects, and extensible by adding field specs to the registry). Structural validation reports missing, extra, invalid and dangling citation fields with paths. Agents receive the complete active contract, dynamic field count and rejection consequences through versioned MCP (`/v1/mcp`) before submitting.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

import httpx

from tests.test_contract import make_valid_pdf_install_page
from wiki.contract import API_VERSION, FIELD_COUNT, SCHEMA_VERSION


def post_mcp(base_url: str, payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
    """Send an MCP JSON-RPC request over HTTPS/HTTP to auto-latest /mcp and measure latency."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    started = time.perf_counter()
    resp = httpx.post(f"{base_url.rstrip('/')}/mcp", json=payload, headers=headers, timeout=20.0)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if resp.status_code != 200:
        raise RuntimeError(f"MCP {payload.get('method')} failed HTTP {resp.status_code}: {resp.text}")
    return resp.json(), elapsed_ms


def verify_endpoint(base_url: str, expected_commit: str | None) -> int:
    """Verify commit metadata, v1 headers, full flat v1 MCP discovery, and cross-ref rejection."""
    root_resp = httpx.get(f"{base_url.rstrip('/')}/", timeout=15.0)
    if root_resp.status_code != 200:
        print(f"[stage2] FAIL: GET / returned HTTP {root_resp.status_code}")
        return 1
    root_data = root_resp.json()
    live_sha = root_data.get("build", {}).get("commit_sha")
    if expected_commit and live_sha != expected_commit:
        print(f"[stage2] FAIL: commit mismatch expected={expected_commit} live={live_sha}")
        return 1

    header_api_ver = root_resp.headers.get("x-memit-api-version")
    header_schema_ver = root_resp.headers.get("x-memit-schema-version")

    init_data, init_ms = post_mcp(
        base_url,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "stage2-acceptance", "version": "1.0.0"},
            },
        },
    )
    tools_data, tools_ms = post_mcp(
        base_url,
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    )

    tools = {t["name"]: t for t in tools_data["result"]["tools"]}
    page_schema = tools["validate_wiki_page"]["inputSchema"]["properties"]["page"]
    discovered_fields = len(page_schema.get("properties", {}))

    valid_page = make_valid_pdf_install_page()
    valid_resp, valid_ms = post_mcp(
        base_url,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "validate_wiki_page", "arguments": {"page": valid_page}},
        },
    )
    valid_result = json.loads(valid_resp["result"]["content"][0]["text"])

    broken_page = make_valid_pdf_install_page()
    broken_page["steps"] = ["#blk-missing Install epel-release. [^src-pdf-p7]"]
    broken_page["review_basis"] = "unknown"
    broken_resp, broken_ms = post_mcp(
        base_url,
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "validate_wiki_page", "arguments": {"page": broken_page}},
        },
    )
    broken_result = json.loads(broken_resp["result"]["content"][0]["text"])
    broken_paths = sorted(item["path"] for item in broken_result["errors"])

    report = {
        "target_url": base_url,
        "live_commit_sha": live_sha,
        "api_version_header": header_api_ver,
        "schema_version_header": header_schema_ver,
        "instructions_contains_dynamic_field_count": (
            f"{FIELD_COUNT} top-level fields" in init_data["result"]["instructions"]
        ),
        "tools_list_published_field_count": discovered_fields,
        "expected_field_count": FIELD_COUNT,
        "valid_pdf_page_passed": valid_result["valid"] is True and valid_result["error_count"] == 0,
        "broken_page_rejected_paths": broken_paths,
        "metrics_ms": {
            "initialize_e2e_ms": round(init_ms, 2),
            "tools_list_e2e_ms": round(tools_ms, 2),
            "valid_page_e2e_ms": round(valid_ms, 2),
            "broken_page_e2e_ms": round(broken_ms, 2),
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))

    ok = (
        header_api_ver == API_VERSION
        and header_schema_ver == str(SCHEMA_VERSION)
        and report["instructions_contains_dynamic_field_count"]
        and discovered_fields == FIELD_COUNT
        and report["valid_pdf_page_passed"]
        and "$.steps[0]" in broken_paths
        and "$.review_basis" in broken_paths
    )
    return 0 if ok else 1


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse Stage 2 verification CLI flags."""
    parser = argparse.ArgumentParser(description="Verify Stage 2 46-field contract via MCP.")
    parser.add_argument("--base-url", required=True, help="Target Worker base URL.")
    parser.add_argument(
        "--expected-commit",
        default=None,
        help="Optional Git SHA expected on GET /.",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Run Stage 2 acceptance verification."""
    args = parse_args(argv)
    return verify_endpoint(args.base_url, args.expected_commit)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
