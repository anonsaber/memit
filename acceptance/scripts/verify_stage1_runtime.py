"""Stage 1 acceptance verification for Python Workers, MCP SDK and CPU limits.

# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes Python Workers and the official Python SDK. The LLM endpoint and model are configurable through an OpenAI-compatible interface. Redis and an external executor remain conditional choices.
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

FREE_TIER_CPU_LIMIT_MS = 10.0
PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / ".logs"


def find_free_port() -> int:
    """Allocate an available TCP port inside the container for local workerd."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def run_step(command: list[str], log_path: Path) -> subprocess.CompletedProcess[str]:
    """Run a command, capture full output to a log file, and return the result."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    log_path.write_text(
        f"$ {' '.join(command)}\n\n--- STDOUT ---\n{result.stdout}\n--- STDERR ---\n{result.stderr}\n",
        encoding="utf-8",
    )
    return result


def wait_for_health(
    base_url: str,
    timeout_seconds: float,
    proc: subprocess.Popen[str],
) -> dict[str, Any]:
    """Poll /v1/health until the local Python Worker responds, exits, or timeout expires."""
    deadline = time.monotonic() + timeout_seconds
    last_error = "no response"
    while time.monotonic() < deadline:
        exit_code = proc.poll()
        if exit_code is not None:
            raise RuntimeError(f"Worker process exited prematurely with code {exit_code}")
        try:
            response = httpx.get(f"{base_url}/v1/health", timeout=30.0)
            if response.status_code == 200:
                return response.json()
            last_error = f"HTTP {response.status_code}: {response.text}"
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
        time.sleep(0.5)
    raise TimeoutError(f"Worker did not become healthy within {timeout_seconds}s: {last_error}")


def post_mcp_jsonrpc(base_url: str, payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
    """Send a JSON-RPC request to the auto-latest /mcp Streamable HTTP endpoint."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    started = time.perf_counter()
    response = httpx.post(f"{base_url}/mcp", json=payload, headers=headers, timeout=15.0)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if response.status_code != 200:
        raise RuntimeError(
            f"MCP request {payload.get('method')} failed with HTTP {response.status_code}: {response.text}"
        )
    return response.json(), elapsed_ms


def run_runtime_probe(skip_sync: bool, startup_timeout: float) -> int:
    """Execute pywrangler sync, start workerd, and verify MCP + validation latency."""
    if not skip_sync:
        sync_log = LOG_DIR / "stage1-pywrangler-sync.log"
        print("[stage1] Running pywrangler sync...")
        sync_res = run_step(["uv", "run", "pywrangler", "sync"], sync_log)
        if sync_res.returncode != 0:
            print(f"[stage1] pywrangler sync FAILED (exit={sync_res.returncode}). Full log:")
            print(sync_log.read_text(encoding="utf-8"))
            return 1
        print("[stage1] pywrangler sync succeeded.")

    port = find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    dev_log = LOG_DIR / "stage1-pywrangler-dev.log"
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    print(f"[stage1] Starting local Python Worker via wrangler dev on port {port}...")
    dev_cmd = ["wrangler", "dev", "--port", str(port), "--ip", "127.0.0.1", "--local"]
    with dev_log.open("w", encoding="utf-8", buffering=1) as log_file:
        proc = subprocess.Popen(
            dev_cmd,
            cwd=PROJECT_ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            health = wait_for_health(base_url, startup_timeout, proc)
            print(f"[stage1] /v1/health OK: {json.dumps(health, ensure_ascii=False)}")

            root_resp = httpx.get(f"{base_url}/", timeout=10.0)
            if root_resp.status_code != 200:
                raise RuntimeError(f"GET / failed with HTTP {root_resp.status_code}: {root_resp.text}")
            root_payload = root_resp.json()
            print(f"[stage1] / OK: {json.dumps(root_payload, ensure_ascii=False)}")

            init_resp, init_ms = post_mcp_jsonrpc(
                base_url,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "stage1-verifier", "version": "0.1.0"},
                    },
                },
            )
            tools_resp, tools_ms = post_mcp_jsonrpc(
                base_url,
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            validate_resp, validate_ms = post_mcp_jsonrpc(
                base_url,
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "validate_wiki_page",
                        "arguments": {"page": {}},
                    },
                },
            )

            # Warm second measurement to separate first-request overhead from steady state.
            warm_resp, warm_ms = post_mcp_jsonrpc(
                base_url,
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "validate_wiki_page",
                        "arguments": {"page": {}},
                    },
                },
            )

            tools = tools_resp.get("result", {}).get("tools", [])
            tool_names = [tool["name"] for tool in tools]
            instructions = init_resp.get("result", {}).get("instructions", "")

            warm_content_text = warm_resp["result"]["content"][0]["text"]
            warm_payload = json.loads(warm_content_text)
            validation_cpu_ms = float(warm_payload["validation_ms"])

            field_count = int(health.get("field_count") or 0)
            report = {
                "runtime": health.get("runtime"),
                "api_version": health.get("api_version"),
                "schema_version": health.get("schema_version"),
                "field_count": field_count,
                "mcp_instructions_present": f"{field_count} top-level fields" in instructions,
                "discovered_tools": tool_names,
                "metrics_ms": {
                    "initialize_e2e_ms": round(init_ms, 3),
                    "tools_list_e2e_ms": round(tools_ms, 3),
                    "validate_cold_e2e_ms": round(validate_ms, 3),
                    "validate_warm_e2e_ms": round(warm_ms, 3),
                    "validate_handler_ms": validation_cpu_ms,
                },
                "thresholds_ms": {
                    "cloudflare_free_tier_cpu_limit_ms": FREE_TIER_CPU_LIMIT_MS,
                },
                "within_free_tier_cpu_budget": validation_cpu_ms < FREE_TIER_CPU_LIMIT_MS,
                "first_call_error_count": json.loads(
                    validate_resp["result"]["content"][0]["text"]
                )["error_count"],
            }
            print("[stage1] Acceptance Report:")
            print(json.dumps(report, indent=2, ensure_ascii=False))

            if not report["mcp_instructions_present"]:
                print(f"[stage1] FAIL: MCP instructions missing required {field_count}-field guidance.")
                return 1
            if "validate_wiki_page" not in tool_names or "get_wiki_contract" not in tool_names:
                print("[stage1] FAIL: Expected MCP tools not discovered.")
                return 1
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"[stage1] ERROR: {exc}")
            print("[stage1] Full pywrangler dev log:")
            print(dev_log.read_text(encoding="utf-8"))
            return 1
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse CLI switches for Stage 1 runtime verification."""
    parser = argparse.ArgumentParser(description="Verify Stage 1 Python Workers + MCP runtime.")
    parser.add_argument(
        "--skip-sync",
        action="store_true",
        help="Skip pywrangler sync when python_modules is already populated.",
    )
    parser.add_argument(
        "--startup-timeout",
        type=float,
        default=45.0,
        help="Seconds to wait for pywrangler dev to serve /health.",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Run Stage 1 verification from CLI."""
    args = parse_args(argv)
    return run_runtime_probe(skip_sync=args.skip_sync, startup_timeout=args.startup_timeout)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
