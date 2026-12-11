#!/usr/bin/env python3
"""Check a memit deployment: GET / , GET /v1/health, GET /download/skill.zip.

Usage:
    python3 check_memit.py https://memit.<subdomain>.workers.dev

Exit code 0 when all three checks pass, 1 otherwise.
Standard library only (zero third-party dependencies); compatible with Python 3.6 through latest.
"""

import json
import sys
import urllib.error
import urllib.request
from typing import Dict, List, Tuple


def fetch(url: str, timeout: float = 15.0) -> Tuple[int, Dict[str, str], bytes]:
    """GET a URL, returning (status, headers, body) without raising on HTTP errors."""
    req = urllib.request.Request(
        url,
        method="GET",
        headers={"User-Agent": "memit-check/1.0", "Accept": "application/json, */*"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()), exc.read()
    except Exception as exc:  # network failure, DNS, TLS, timeout
        return 0, {}, str(exc).encode("utf-8")


def main(argv: List[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {argv[0]} <base-url>", file=sys.stderr)
        return 2
    base = argv[1].rstrip("/")
    ok = True

    status, _, body = fetch(f"{base}/")
    if status != 200:
        print(f"[FAIL] GET / -> HTTP {status}: {body[:200]!r}")
        return 1
    try:
        root = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        print(f"[FAIL] GET / -> HTTP 200 but body is not JSON: {body[:200]!r}")
        return 1
    build = root.get("build", {})
    print(
        f"[OK] GET / -> service={root.get('service')} "
        f"api={root.get('api_version')} schema={root.get('schema_version')} "
        f"fields={root.get('field_count')} commit={build.get('commit_short')}"
    )
    print(f"     endpoints: {json.dumps(root.get('endpoints', {}), ensure_ascii=False)}")

    status, _, body = fetch(f"{base}/v1/health")
    if status != 200:
        print(f"[FAIL] GET /v1/health -> HTTP {status}: {body[:200]!r}")
        ok = False
    else:
        try:
            health = json.loads(body.decode("utf-8"))
            print(
                f"[OK] GET /v1/health -> status={health.get('status')} "
                f"self_check={health.get('contract_self_check')} "
                f"probe_errors={health.get('probe_error_count')} "
                f"(expected {health.get('probe_expected_error_count')}) "
                f"probe_ms={health.get('probe_ms')}"
            )
        except json.JSONDecodeError:
            print(f"[FAIL] GET /v1/health -> HTTP 200 but body is not JSON: {body[:200]!r}")
            ok = False

    status, headers, _ = fetch(f"{base}/download/skill.zip")
    content_type = headers.get("Content-Type", "")
    if status == 200 and content_type.startswith("application/zip"):
        print("[OK] GET /download/skill.zip -> 200 application/zip")
    elif status == 404:
        print("[WARN] GET /download/skill.zip -> 404 (this Worker predates the skill download route; redeploy)")
    else:
        print(f"[FAIL] GET /download/skill.zip -> HTTP {status} Content-Type: {content_type!r}")
        ok = False

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
