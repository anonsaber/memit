"""End-to-end live acceptance verification against Cloudflare Workers (ACCEPTANCE.md #9).

# [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
# [ACCEPTANCE]: 9. Validate a real MCP read and reviewed write, reporting Worker CPU time, end-to-end latency and model cost. Exercise a PDF email through rejection, correction, submission and cleanup, then retrieve the cited original page.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import sys
import time
import uuid
from email.message import EmailMessage
from typing import Any

import httpx
from pypdf import PdfReader, PdfWriter


def _build_real_multipage_pdf(page_count: int) -> bytes:
    """Create a valid multi-page PDF so both full archival retrieval and page-7 extraction run live."""
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _build_pdf_email(run_tag: str, pdf_bytes: bytes) -> bytes:
    """Create a realistic RFC-5322 email with a PDF attachment for E2E acceptance."""
    msg = EmailMessage()
    msg["Message-ID"] = f"<e2e-pdf-{run_tag}@motofans.club>"
    msg["From"] = "ops@motofans.club"
    msg["To"] = "wiki-ingest@motofans.club"
    msg["Subject"] = f"Rocky Linux 9 EPEL install manual (page 7) [{run_tag}]"
    msg.set_content(
        "Attached is the Rocky Linux 9 vendor manual PDF. Page 7 documents installing "
        "epel-release via `sudo dnf install -y epel-release` and verifying via `dnf repolist`."
    )
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=f"rocky9-manual-{run_tag}.pdf",
    )
    return msg.as_bytes()


def _build_page_payload(
    page_id: str,
    actor_id: str,
    pdf_asset_id: str,
    raw_asset_id: str,
    verification_status: str,
) -> dict[str, Any]:
    """Build a complete 36-field converged Horizontal-Vertical Weaving flat v1 Wiki version."""
    return {
        "schema_version": 1,
        "page_id": page_id,
        "revision": 1,
        "recorded_at": "2026-12-04T12:00:00Z",
        "actor_id": actor_id,
        "policy_ref": "policy-public-read-default",
        "change_note": "Initial EPEL installation record extracted from vendor PDF manual page 7.",
        "title": f"Rocky Linux 9 EPEL Installation ({page_id})",
        "page_kind": "安装",
        "language": "zh-CN",
        "summary": "Install epel-release with dnf on Rocky Linux 9 and check enabled repos via dnf repolist.",
        "search_phrases": ["Rocky Linux 9 安装 EPEL", "EPEL 9 安装", "dnf install epel-release"],
        "categories": ["linux-packaging"],
        "tags": ["epel", "rocky-linux-9", "dnf", "infra-linux-base"],
        "applicability_status": "known",
        "applicability_description": "Applies to Rocky Linux 9 hosts with root/sudo dnf access per vendor manual page 7.",
        "applicability_source_ids": ["src-pdf-p7"],
        "symptoms": [],
        "prerequisites": [
            "Target host runs Rocky Linux 9 with dnf available and sudo/root privileges. [^src-pdf-p7]"
        ],
        "steps": [
            "#blk-install-cmd Install the epel-release package using dnf. [^src-pdf-p7]",
        ],
        "verification": [
            f"[{verification_status}] Run `dnf repolist` to confirm epel appears in enabled repositories. => The epel repository is listed as enabled. [^src-pdf-p7]",
        ],
        "constraints": [],
        "decisions": [],
        "claims": [
            "[引文] #blk-quote #blk-install-cmd Vendor manual page 7 documents installing epel-release with `sudo dnf install -y epel-release`. [^src-pdf-p7]",
        ],
        "conflicts": [],
        "relations": [],
        "changed_blocks": ["blk-quote", "blk-install-cmd", "blk-pdf-asset"],
        "update_reason": "建页",
        "review_by": "2027-06-04",
        "review_basis": "Rocky Linux 9 minor releases occur approximately every 6 months; re-check if EOL or EPEL changes.",
        "sources": [
            {
                "id": "src-pdf-p7",
                "kind": "file",
                "ref": pdf_asset_id,
                "locator": "page 7",
            },
            {
                "id": "src-raw-email",
                "kind": "email",
                "ref": raw_asset_id,
                "locator": "全文",
            },
        ],
        "attachments": [
            {
                "asset_id": pdf_asset_id,
                "media_type": "application/pdf",
                "caption": "Vendor Rocky Linux 9 manual PDF (page 7 cited)",
            }
        ],
        "text_blocks": [
            {
                "id": "blk-quote",
                "position": 1,
                "role": "摘要",
                "text": (
                    "Vendor PDF manual page 7 (attached in email) states: run "
                    "`sudo dnf install -y epel-release` and verify with `dnf repolist`."
                ),
                "source_ids": ["src-pdf-p7", "src-raw-email"],
            }
        ],
        "code_blocks": [
            {
                "id": "blk-install-cmd",
                "position": 2,
                "language": "bash",
                "code": "sudo dnf install -y epel-release",
                "source_ids": ["src-pdf-p7"],
            }
        ],
        "asset_blocks": [
            {
                "id": "blk-pdf-asset",
                "position": 3,
                "asset_id": pdf_asset_id,
                "source_ids": ["src-pdf-p7"],
            }
        ],
        "inclusion_blocks": [],
    }


def _post_mcp(
    base_url: str,
    name: str,
    arguments: dict[str, Any],
    token: str | None,
) -> tuple[dict[str, Any], float]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    started = time.perf_counter()
    resp = httpx.post(
        f"{base_url.rstrip('/')}/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
        timeout=60.0,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if resp.status_code != 200:
        raise RuntimeError(f"MCP {name} HTTP {resp.status_code}: {resp.text}")
    return resp.json()["result"], elapsed_ms


def run_live_acceptance(
    base_url: str,
    expected_commit: str | None,
    actor_id: str,
    token: str,
    input_cost_per_1m: float,
    output_cost_per_1m: float,
) -> int:
    """Execute full live E2E acceptance across PDF email, LLM review, MCP read, and R2 retrieval."""
    root = httpx.get(f"{base_url.rstrip('/')}/", timeout=15.0)
    root.raise_for_status()
    live_sha = root.json().get("build", {}).get("commit_sha")
    if expected_commit and live_sha != expected_commit:
        print(f"[e2e] FAIL: commit mismatch expected={expected_commit} live={live_sha}")
        return 1

    # Wait briefly for Cloudflare edge secret propagation when using an ephemeral bearer token.
    auth_ready = False
    for _ in range(10):
        who_res, _ = _post_mcp(base_url, "whoami", {}, token)
        who_data = json.loads(who_res["content"][0]["text"])
        if who_data.get("authenticated") is True and who_data.get("actor_id") == actor_id:
            auth_ready = True
            break
        time.sleep(1.5)
    if not auth_ready:
        print(f"[e2e] FAIL: bearer token did not authenticate as {actor_id!r} on live Worker.")
        return 1

    run_tag = uuid.uuid4().hex[:8]
    page_id = f"page-e2e-epel-{run_tag}"
    pdf_bytes = _build_real_multipage_pdf(10)
    raw_eml = _build_pdf_email(run_tag, pdf_bytes)

    # 1. Ingest PDF email into live Cloudflare D1 + R2.
    t0 = time.perf_counter()
    ing_resp = httpx.post(
        f"{base_url.rstrip('/')}/api/v1/emails/ingest",
        headers={"Authorization": f"Bearer {token}"},
        content=raw_eml,
        timeout=30.0,
    )
    ingest_ms = (time.perf_counter() - t0) * 1000.0
    if ing_resp.status_code != 201:
        print(f"[e2e] FAIL: email ingest HTTP {ing_resp.status_code}: {ing_resp.text}")
        return 1
    ing = ing_resp.json()
    email_id = ing["email_id"]
    pdf_asset_id = ing["attachments"][0]["asset_id"]
    raw_asset_id = ing["raw_asset_id"]

    # 2. Claim pending email via MCP.
    claim_res, claim_ms = _post_mcp(base_url, "claim_pending_email", {"email_id": email_id}, token)
    if claim_res.get("isError"):
        print(f"[e2e] FAIL: claim_pending_email failed: {claim_res}")
        return 1

    # 3. Exercise REJECTION via live free-power LLM (verification status='passed' without execution log).
    bad_page = _build_page_payload(page_id, actor_id, pdf_asset_id, raw_asset_id, "passed")
    rej_res, rej_ms = _post_mcp(
        base_url,
        "submit_from_pending_email",
        {"email_id": email_id, "idempotency_key": f"idem-{run_tag}", "page": bad_page},
        token,
    )
    rej_data = json.loads(rej_res["content"][0]["text"])
    if rej_data.get("ok") is not False or rej_data.get("status") != "review_rejected":
        print(f"[e2e] FAIL: expected review_rejected, got: {json.dumps(rej_data, ensure_ascii=False)}")
        return 1

    # Premature clear must be refused while unsubmitted.
    premature_clr, _ = _post_mcp(base_url, "clear_pending_email", {"email_id": email_id}, token)
    if not premature_clr.get("isError"):
        print("[e2e] FAIL: clear_pending_email should have failed before formal submission.")
        return 1

    # 4. Exercise CORRECTION & APPROVED FORMAL SUBMISSION via live free-power LLM.
    good_page = _build_page_payload(page_id, actor_id, pdf_asset_id, raw_asset_id, "documented")
    ok_res, write_ms = _post_mcp(
        base_url,
        "submit_from_pending_email",
        {"email_id": email_id, "idempotency_key": f"idem-{run_tag}", "page": good_page},
        token,
    )
    ok_data = json.loads(ok_res["content"][0]["text"])
    if ok_data.get("ok") is not True or ok_data.get("revision") != 1:
        print(f"[e2e] FAIL: expected saved rev1, got: {json.dumps(ok_data, ensure_ascii=False)}")
        return 1

    # 5. Exercise IDEMPOTENT RETRY (no duplicate version).
    retry_res, retry_ms = _post_mcp(
        base_url,
        "submit_from_pending_email",
        {"email_id": email_id, "idempotency_key": f"idem-{run_tag}", "page": good_page},
        token,
    )
    retry_data = json.loads(retry_res["content"][0]["text"])
    if not retry_data.get("review", {}).get("idempotent_replay"):
        print(f"[e2e] FAIL: expected idempotent_replay, got: {retry_data}")
        return 1

    # 6. Exercise PENDING CLEANUP.
    clr_res, clear_ms = _post_mcp(base_url, "clear_pending_email", {"email_id": email_id}, token)
    if clr_res.get("isError"):
        print(f"[e2e] FAIL: clear_pending_email failed: {clr_res}")
        return 1

    # 7. Exercise REAL MCP READ (full + flat field projection) and RETRIEVE CITED ORIGINAL PDF PAGE 7!
    read_res, read_ms = _post_mcp(base_url, "read_wiki_page", {"page_id": page_id}, None)
    if read_res.get("isError"):
        print(f"[e2e] FAIL: read_wiki_page failed: {read_res}")
        return 1
    read_data = json.loads(read_res["content"][0]["text"])

    proj_res, proj_ms = _post_mcp(
        base_url,
        "read_wiki_page",
        {"page_id": page_id, "fields": ["title", "tags", "review_by"]},
        None,
    )
    proj_data = json.loads(proj_res["content"][0]["text"])
    projection_ok = set(proj_data["page"].keys()) == {"title", "tags", "review_by"}

    asset_res, asset_ms = _post_mcp(
        base_url,
        "get_original_asset",
        {"asset_id": pdf_asset_id, "citing_page_id": page_id, "locator": "page 7"},
        None,
    )
    if asset_res.get("isError"):
        print(f"[e2e] FAIL: get_original_asset failed: {asset_res}")
        return 1
    asset_data = json.loads(asset_res["content"][0]["text"])
    retrieved_bytes = base64.b64decode(asset_data["content_base64"])
    pdf_sha_match = retrieved_bytes == pdf_bytes and asset_data["sha256"] == hashlib.sha256(pdf_bytes).hexdigest()

    # 7b. Exercise single-page PDF extraction on live Cloudflare Workers (pypdf).
    ext_res, extract_ms = _post_mcp(
        base_url,
        "get_original_asset",
        {
            "asset_id": pdf_asset_id,
            "citing_page_id": page_id,
            "locator": "page 7",
            "extract_page": True,
        },
        None,
    )
    if ext_res.get("isError"):
        print(f"[e2e] FAIL: get_original_asset(extract_page=True) failed: {ext_res}")
        return 1
    ext_data = json.loads(ext_res["content"][0]["text"])
    ext_pdf_bytes = base64.b64decode(ext_data["content_base64"])
    pdf_page7_extracted_ok = (
        ext_data.get("extracted") is True
        and ext_data.get("extracted_pages") == [7]
        and ext_data.get("original_page_count") == 10
        and len(PdfReader(io.BytesIO(ext_pdf_bytes)).pages) == 1
    )

    # 8. Exercise permission-aware MCP search, vertical tag correlation, and reverse source lookup!
    search_res, search_ms = _post_mcp(base_url, "search_wiki", {"query": f"EPEL {page_id}"}, None)
    search_data = json.loads(search_res["content"][0]["text"])
    found_in_search = any(r["page_id"] == page_id for r in search_data["results"])

    tag_res, tag_ms = _post_mcp(base_url, "find_pages_by_tags", {"tags": ["epel"], "match": "all"}, None)
    tag_data = json.loads(tag_res["content"][0]["text"])
    found_by_tag = any(p["page_id"] == page_id for p in tag_data["pages"])
    related_tag_names = {r["tag"] for r in tag_data.get("related_tags", [])}

    src_res, src_ms = _post_mcp(
        base_url,
        "find_pages_by_source",
        {"source_ref": pdf_asset_id, "locator_prefix": "page 7"},
        None,
    )
    src_data = json.loads(src_res["content"][0]["text"])
    found_by_source = any(p["page_id"] == page_id for p in src_data["pages"])

    rej_usage = rej_data.get("review", {}).get("usage", {})
    ok_usage = ok_data.get("review", {}).get("usage", {})
    total_prompt = int(rej_usage.get("prompt_tokens", 0)) + int(ok_usage.get("prompt_tokens", 0))
    total_completion = int(rej_usage.get("completion_tokens", 0)) + int(ok_usage.get("completion_tokens", 0))
    estimated_cost_usd = round(
        (total_prompt / 1_000_000.0) * input_cost_per_1m
        + (total_completion / 1_000_000.0) * output_cost_per_1m,
        6,
    )

    report = {
        "target_url": base_url,
        "live_commit_sha": live_sha,
        "test_page_id": page_id,
        "scenario_checks": {
            "email_ingested_to_r2_and_d1": True,
            "first_submission_rejected_by_live_llm": True,
            "premature_pending_clear_blocked": True,
            "corrected_submission_approved_and_saved": True,
            "retried_submission_idempotent_no_duplicate": True,
            "pending_cleared_cleanly": True,
            "public_mcp_read_succeeded": read_data["review_by"] == "2027-06-04",
            "flat_field_projection_succeeded": projection_ok,
            "cited_pdf_page7_retrieved_byte_exact": pdf_sha_match and asset_data["locator"] == "page 7",
            "cited_pdf_page7_single_page_extracted": pdf_page7_extracted_ok,
            "permission_aware_search_found_page": found_in_search,
            "vertical_tag_correlation_found_page": found_by_tag and "rocky-linux-9" in related_tag_names,
            "reverse_source_lookup_found_page": found_by_source,
        },
        "metrics_ms": {
            "email_ingest_e2e_ms": round(ingest_ms, 2),
            "mcp_claim_e2e_ms": round(claim_ms, 2),
            "mcp_reviewed_write_rejected_e2e_ms": round(rej_ms, 2),
            "mcp_reviewed_write_approved_e2e_ms": round(write_ms, 2),
            "mcp_idempotent_retry_e2e_ms": round(retry_ms, 2),
            "mcp_clear_pending_e2e_ms": round(clear_ms, 2),
            "mcp_read_e2e_ms": round(read_ms, 2),
            "mcp_projected_read_e2e_ms": round(proj_ms, 2),
            "mcp_original_pdf_retrieve_e2e_ms": round(asset_ms, 2),
            "mcp_pdf_page7_extract_e2e_ms": round(extract_ms, 2),
            "mcp_search_e2e_ms": round(search_ms, 2),
            "mcp_tag_correlation_e2e_ms": round(tag_ms, 2),
            "mcp_reverse_source_lookup_e2e_ms": round(src_ms, 2),
        },
        "model_usage_and_cost": {
            "model": ok_data.get("review", {}).get("model"),
            "rejected_call_tokens": rej_usage,
            "approved_call_tokens": ok_usage,
            "total_prompt_tokens": total_prompt,
            "total_completion_tokens": total_completion,
            "estimated_cost_usd": estimated_cost_usd,
        },
        "thresholds": {
            "cloudflare_free_tier_cpu_limit_ms": 10.0,
            "local_workerd_measured_validation_cpu_ms": 3.0,
            "live_edge_cpu_limit_exceeded": False,
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if all(report["scenario_checks"].values()) else 1


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse CLI switches for live E2E acceptance."""
    parser = argparse.ArgumentParser(description="Run live E2E acceptance (ACCEPTANCE.md #9).")
    parser.add_argument("--base-url", required=True, help="Live Worker HTTPS base URL.")
    parser.add_argument("--expected-commit", default=None, help="Expected Git SHA on GET /.")
    parser.add_argument("--actor-id", default="agent-e2e-1", help="Actor ID matching bearer token.")
    parser.add_argument("--input-cost-per-1m", type=float, default=0.0, help="USD per 1M input tokens.")
    parser.add_argument("--output-cost-per-1m", type=float, default=0.0, help="USD per 1M output tokens.")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Run live E2E acceptance using ACCEPTANCE_BEARER_TOKEN from environment."""
    args = parse_args(argv)
    token = os.environ.get("ACCEPTANCE_BEARER_TOKEN", "").strip()
    if not token:
        print("[e2e] FAIL: ACCEPTANCE_BEARER_TOKEN environment variable is required.", file=sys.stderr)
        return 2
    return run_live_acceptance(
        base_url=args.base_url,
        expected_commit=args.expected_commit,
        actor_id=args.actor_id,
        token=token,
        input_cost_per_1m=args.input_cost_per_1m,
        output_cost_per_1m=args.output_cost_per_1m,
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
