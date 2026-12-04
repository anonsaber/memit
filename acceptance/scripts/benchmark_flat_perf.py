"""Large-text and concurrent stress benchmark for Memit flat v1 Worker (<= 5 min).

# [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes Python Workers and the official Python SDK. The LLM endpoint and model are configurable through an OpenAI-compatible interface. Redis and an external executor remain conditional choices.
# [ACCEPTANCE]: 9. Validate a real MCP read and reviewed write, reporting Worker CPU time, end-to-end latency and model cost. Exercise a PDF email through rejection, correction, submission and cleanup, then retrieve the cited original page.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import io
import json
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from pypdf import PdfWriter

from tests.test_contract import make_valid_pdf_install_page
from wiki.pdf_extract import extract_pdf_pages

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / ".logs"
FREE_TIER_CPU_LIMIT_MS = 10.0


def _build_large_text_page(target_kb: int) -> dict[str, Any]:
    """Generate a valid 36-field flat v1 page with ~target_kb of prose, code blocks, and cited facts."""
    page = make_valid_pdf_install_page()
    page["page_id"] = "page-bench-large"
    page["title"] = f"Large-Text Stress Benchmark Page ({target_kb} KB)"
    paragraph = (
        "Rocky Linux 9 and CentOS 7 migration guide covering Jenkins, JDK 17, dnf repository "
        "metadata, TLS mirror verification, and operational rollback verification notes. "
    ) * 10  # ~1.6 KB per text block

    block_count = max(10, target_kb // 2)
    text_blocks: list[dict[str, Any]] = []
    code_blocks: list[dict[str, Any]] = []
    changed_blocks: list[str] = ["blk-pdf-asset"]
    steps: list[str] = []
    claims: list[str] = []
    symptoms: list[str] = []

    pos = 1
    for i in range(block_count):
        t_id = f"blk-text-{i:03d}"
        text_blocks.append(
            {
                "id": t_id,
                "position": pos,
                "role": "摘要",
                "text": f"[Section {i}] {paragraph}",
                "source_ids": ["src-pdf-p7"],
            }
        )
        changed_blocks.append(t_id)
        pos += 1

        if i < 10:
            c_id = f"blk-code-{i:03d}"
            code_blocks.append(
                {
                    "id": c_id,
                    "position": pos,
                    "language": "bash",
                    "code": f"sudo dnf install -y epel-release && dnf repolist --enabled # step {i}",
                    "source_ids": ["src-pdf-p7"],
                }
            )
            changed_blocks.append(c_id)
            steps.append(f"#{c_id} Execute benchmark install/check step {i}. [^src-pdf-p7]")
            claims.append(f"[引文] #{t_id} #{c_id} Section {i} verifies step {i}. [^src-pdf-p7]")
            symptoms.append(f"Symptom cue {i}: dnf mirror timeout during package check {i}. [^src-pdf-p7]")
            pos += 1

    page["asset_blocks"][0]["position"] = pos
    page["text_blocks"] = text_blocks
    page["code_blocks"] = code_blocks
    page["steps"] = steps
    page["claims"] = claims
    page["symptoms"] = symptoms
    page["changed_blocks"] = changed_blocks
    return page


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(base_url: str, timeout_s: float, proc: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + timeout_s
    last_err = "no response"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"workerd exited prematurely with code {proc.poll()}")
        try:
            r = httpx.get(f"{base_url}/v1/health", timeout=20.0)
            if r.status_code == 200:
                return
            last_err = f"HTTP {r.status_code}"
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
        time.sleep(0.5)
    raise TimeoutError(f"workerd health timeout after {timeout_s}s: {last_err}")


async def _run_benchmark_against(base_url: str, concurrency: int, large_kb: int) -> dict[str, Any]:
    mcp_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    small_page = make_valid_pdf_install_page()
    large_page = _build_large_text_page(large_kb)
    small_bytes = len(json.dumps(small_page, ensure_ascii=False).encode("utf-8"))
    large_bytes = len(json.dumps(large_page, ensure_ascii=False).encode("utf-8"))

    async with httpx.AsyncClient(timeout=30.0) as client:
        # 1. Warm typical validate_wiki_page.
        t0 = time.perf_counter()
        small_resp = await client.post(
            f"{base_url}/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "validate_wiki_page", "arguments": {"page": small_page}},
            },
        )
        small_e2e_ms = (time.perf_counter() - t0) * 1000.0
        small_data = json.loads(small_resp.json()["result"]["content"][0]["text"])

        # 2. Large-text (~50 KB) validate_wiki_page.
        t1 = time.perf_counter()
        large_resp = await client.post(
            f"{base_url}/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "validate_wiki_page", "arguments": {"page": large_page}},
            },
        )
        large_e2e_ms = (time.perf_counter() - t1) * 1000.0
        large_data = json.loads(large_resp.json()["result"]["content"][0]["text"])

        # 3. Concurrent burst (N parallel requests across /v1/health, /mcp validate, /mcp tools/list).
        async def _burst_call(i: int) -> tuple[bool, float]:
            started = time.perf_counter()
            try:
                if i % 3 == 0:
                    resp = await client.get(f"{base_url}/v1/health")
                elif i % 3 == 1:
                    resp = await client.post(
                        f"{base_url}/mcp",
                        headers=mcp_headers,
                        json={"jsonrpc": "2.0", "id": 100 + i, "method": "tools/list", "params": {}},
                    )
                else:
                    p = copy.deepcopy(small_page)
                    p["page_id"] = f"page-burst-{i}"
                    resp = await client.post(
                        f"{base_url}/mcp",
                        headers=mcp_headers,
                        json={
                            "jsonrpc": "2.0",
                            "id": 200 + i,
                            "method": "tools/call",
                            "params": {"name": "validate_wiki_page", "arguments": {"page": p}},
                        },
                    )
                return resp.status_code == 200, (time.perf_counter() - started) * 1000.0
            except Exception:  # noqa: BLE001
                return False, (time.perf_counter() - started) * 1000.0

        burst_results = await asyncio.gather(*(_burst_call(i) for i in range(concurrency)))

    latencies = [lat for _, lat in burst_results]
    errors = sum(1 for ok, _ in burst_results if not ok)

    # 4. Measure pure-Python pypdf 10-page single-page extraction CPU time locally.
    writer = PdfWriter()
    for _ in range(10):
        writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    pdf_10p = buf.getvalue()
    t_pdf = time.perf_counter()
    extracted = extract_pdf_pages(pdf_10p, "page 7")
    pdf_extract_ms = (time.perf_counter() - t_pdf) * 1000.0

    small_cpu = float(small_data["validation_ms"])
    large_cpu = float(large_data["validation_ms"])

    return {
        "target_url": base_url,
        "typical_page": {
            "payload_bytes": small_bytes,
            "valid": small_data["valid"],
            "handler_cpu_ms": round(small_cpu, 3),
            "e2e_ms": round(small_e2e_ms, 2),
        },
        "large_text_page": {
            "payload_bytes": large_bytes,
            "block_count": len(large_page["text_blocks"]) + len(large_page["code_blocks"]) + 1,
            "valid": large_data["valid"],
            "handler_cpu_ms": round(large_cpu, 3),
            "e2e_ms": round(large_e2e_ms, 2),
        },
        "concurrent_burst": {
            "concurrency": concurrency,
            "error_count": errors,
            "p50_ms": _percentile(latencies, 50),
            "p95_ms": _percentile(latencies, 95),
            "max_ms": round(max(latencies), 2) if latencies else 0.0,
            "mean_ms": round(statistics.mean(latencies), 2) if latencies else 0.0,
        },
        "pdf_page7_extract": {
            "input_pages": extracted.total_pages,
            "input_bytes": len(pdf_10p),
            "extracted_bytes": len(extracted.extracted_pdf_bytes),
            "local_cpu_ms": round(pdf_extract_ms, 3),
        },
        "thresholds": {
            "cloudflare_free_tier_cpu_limit_ms": FREE_TIER_CPU_LIMIT_MS,
            "typical_within_cpu_budget": small_cpu < FREE_TIER_CPU_LIMIT_MS,
            "large_text_within_cpu_budget": large_cpu < FREE_TIER_CPU_LIMIT_MS,
            "zero_burst_errors": errors == 0,
        },
    }


def main(argv: list[str]) -> int:
    """Run large-text and concurrent benchmark against local workerd or remote Worker URL."""
    parser = argparse.ArgumentParser(description="Benchmark Memit flat v1 large-text & concurrency.")
    parser.add_argument("--base-url", default=None, help="Existing Worker URL to benchmark.")
    parser.add_argument("--concurrency", type=int, default=20, help="Concurrent burst size.")
    parser.add_argument("--large-kb", type=int, default=50, help="Large-text payload size in KB.")
    parser.add_argument("--startup-timeout", type=float, default=150.0, help="Local workerd timeout.")
    args = parser.parse_args(argv)

    if args.base_url:
        report = asyncio.run(
            _run_benchmark_against(args.base_url.rstrip("/"), args.concurrency, args.large_kb)
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        th = report["thresholds"]
        return 0 if (th["typical_within_cpu_budget"] and th["large_text_within_cpu_budget"] and th["zero_burst_errors"]) else 1

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    dev_log = LOG_DIR / "bench-workerd.log"
    with dev_log.open("w", encoding="utf-8", buffering=1) as lf:
        proc = subprocess.Popen(
            ["wrangler", "dev", "--port", str(port), "--ip", "127.0.0.1", "--local"],
            cwd=PROJECT_ROOT,
            stdin=subprocess.DEVNULL,
            stdout=lf,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            _wait_for_health(base_url, args.startup_timeout, proc)
            report = asyncio.run(_run_benchmark_against(base_url, args.concurrency, args.large_kb))
            print(json.dumps(report, indent=2, ensure_ascii=False))
            th = report["thresholds"]
            return 0 if (th["typical_within_cpu_budget"] and th["large_text_within_cpu_budget"] and th["zero_burst_errors"]) else 1
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
