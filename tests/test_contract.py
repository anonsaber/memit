"""TDD regression tests for the 46-field Wiki contract and cross-reference validation.

# [PLANS]: 2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
# [ACCEPTANCE]: 1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
"""

from __future__ import annotations

import copy
from typing import Any

from wiki.contract import (
    PAGE_SCHEMA,
    REGISTERED_RELATION_TYPES,
    validate_page,
    validate_page_transition,
)


def make_valid_pdf_install_page() -> dict[str, Any]:
    """Create a valid 46-field installation note citing page 7 of a PDF."""
    return {
        "schema_version": 1,
        "page_id": "page-epel-install",
        "revision": 1,
        "recorded_at": "2026-12-04T10:00:00Z",
        "actor_id": "agent-writer-1",
        "policy_ref": "policy-public-read-default",
        "change_note": "Initial installation guide extracted from vendor PDF manual page 7.",
        "title": "Install EPEL Repository on Rocky Linux 9",
        "page_kind": "安装",
        "language": "zh-CN",
        "purpose": "Document verified EPEL repository installation commands and prerequisites.",
        "summary": "Install epel-release via dnf on Rocky Linux 9 and verify repository metadata.",
        "aliases": ["EPEL 9 安装"],
        "search_phrases": ["Rocky Linux 9 安装 EPEL", "dnf install epel-release"],
        "projects": ["infra-linux-base"],
        "categories": ["linux-packaging"],
        "tags": ["epel", "rocky-linux-9", "dnf"],
        "applicability": {
            "status": "known",
            "description": "Applies to Rocky Linux 9 x86_64 hosts with root dnf access.",
            "source_ids": ["src-pdf-p7"],
        },
        "symptoms": [],
        "error_messages": [],
        "components": [
            {"text": "epel-release RPM package provides Extra Packages for Enterprise Linux.", "source_ids": ["src-pdf-p7"]},
        ],
        "environments": [
            {"dimension": "os", "value": "Rocky Linux 9.x", "source_ids": ["src-pdf-p7"]},
        ],
        "prerequisites": [
            {"text": "CRB repository should be enabled for full EPEL package compatibility.", "source_ids": ["src-pdf-p7"]},
        ],
        "dependencies": [
            {"text": "dnf package manager", "source_ids": ["src-pdf-p7"]},
        ],
        "required_access": [
            {"text": "Root or sudo privileges on target host", "source_ids": ["src-pdf-p7"]},
        ],
        "steps": [
            {
                "block_id": "blk-install-cmd",
                "purpose": "Install the epel-release repository package.",
                "source_ids": ["src-pdf-p7"],
            }
        ],
        "configuration": [],
        "verification": [
            {
                "method": "Run dnf repolist and check epel entry is enabled.",
                "expected": "epel repository appears in enabled repo list.",
                "status": "passed",
                "source_ids": ["src-obs-run1"],
            }
        ],
        "rollback": [],
        "failure_modes": [],
        "constraints": [],
        "blocks": [
            {
                "id": "blk-overview",
                "kind": "text",
                "source_ids": ["src-pdf-p7"],
                "value": {
                    "role": "摘要",
                    "text": "Vendor guide page 7 specifies installing epel-release with dnf.",
                },
            },
            {
                "id": "blk-install-cmd",
                "kind": "code",
                "source_ids": ["src-pdf-p7"],
                "value": {
                    "language": "bash",
                    "code": "sudo dnf install -y epel-release",
                },
            },
            {
                "id": "blk-pdf-asset",
                "kind": "asset",
                "source_ids": ["src-pdf-p7"],
                "value": {
                    "asset_id": "asset-manual-pdf",
                },
            },
        ],
        "sources": [
            {
                "id": "src-pdf-p7",
                "kind": "file",
                "ref": "asset-manual-pdf",
                "locator": "page 7",
            },
            {
                "id": "src-obs-run1",
                "kind": "observation",
                "ref": "obs-2026-12-04-rocky9",
                "locator": "2026-12-04T09:55:00Z",
            },
        ],
        "attachments": [
            {
                "asset_id": "asset-manual-pdf",
                "media_type": "application/pdf",
                "caption": "Vendor Linux installation manual PDF",
            }
        ],
        "claims": [
            {
                "statement": "epel-release installs cleanly via dnf on Rocky Linux 9.",
                "basis": "观察",
                "block_ids": ["blk-install-cmd"],
                "source_ids": ["src-pdf-p7", "src-obs-run1"],
            }
        ],
        "decisions": [],
        "alternatives": [],
        "conflicts": [],
        "open_questions": [],
        "relations": [
            {"type": "depends_on", "page_id": "page-rocky9-crb"},
        ],
        "changed_blocks": ["blk-overview", "blk-install-cmd", "blk-pdf-asset"],
        "update_reason": "建页",
        "affected_pages": [],
        "review_by": "2027-06-04",
        "review_basis": "Rocky Linux 9 minor release cycle is roughly 6 months.",
        "review_triggers": [
            {"text": "Rocky Linux 9 reaches end of active maintenance.", "source_ids": ["src-pdf-p7"]},
        ],
    }


def test_schema_declares_all_46_fields() -> None:
    """Contract schema must enforce exactly 46 required top-level fields."""
    assert len(PAGE_SCHEMA["properties"]) == 46
    assert len(PAGE_SCHEMA["required"]) == 46
    assert PAGE_SCHEMA["additionalProperties"] is False


def test_valid_pdf_page_passes_validation() -> None:
    """A valid 46-field PDF installation page must pass with zero issues."""
    page = make_valid_pdf_install_page()
    assert validate_page(page) == []


def test_missing_extra_and_blank_fields_report_paths() -> None:
    """Missing keys, extra keys, and blank strings must all be reported together."""
    page = make_valid_pdf_install_page()
    del page["summary"]
    page["unexpected_extra_key"] = "forbidden"
    page["title"] = "   "

    issues = validate_page(page)
    paths = {item["path"] for item in issues}
    reasons = " | ".join(item["reason"] for item in issues)

    assert "$" in paths
    assert "$.title" in paths
    assert "summary" in reasons
    assert "unexpected_extra_key" in reasons


def test_dangling_source_block_and_asset_references_are_reported_together() -> None:
    """All dangling cross-references must be returned in a single pass with paths."""
    page = make_valid_pdf_install_page()
    page["applicability"]["source_ids"] = ["src-missing-1"]
    page["steps"][0]["block_id"] = "blk-missing"
    page["claims"][0]["block_ids"] = ["blk-missing-claim"]
    page["blocks"][2]["value"]["asset_id"] = "asset-missing"

    issues = validate_page(page)
    paths = {item["path"] for item in issues}

    assert "$.applicability.source_ids[0]" in paths
    assert "$.steps[0].block_id" in paths
    assert "$.claims[0].block_ids[0]" in paths
    assert "$.blocks[2].value.asset_id" in paths


def test_duplicate_identifiers_and_tags_are_rejected() -> None:
    """Duplicate tags, source IDs, block IDs, attachment IDs, and relations must fail."""
    page_tags = make_valid_pdf_install_page()
    page_tags["tags"] = ["epel", "epel"]
    assert any(item["path"] == "$.tags" for item in validate_page(page_tags))

    page_dups = make_valid_pdf_install_page()
    page_dups["sources"].append(copy.deepcopy(page_dups["sources"][0]))
    page_dups["blocks"].append(copy.deepcopy(page_dups["blocks"][0]))
    page_dups["attachments"].append(copy.deepcopy(page_dups["attachments"][0]))
    page_dups["relations"].append(copy.deepcopy(page_dups["relations"][0]))

    issues = validate_page(page_dups)
    paths = {item["path"] for item in issues}
    assert "$.sources[2].id" in paths
    assert "$.blocks[3].id" in paths
    assert "$.attachments[1].asset_id" in paths
    assert "$.relations[1]" in paths


def test_unknown_allowed_only_in_applicability_with_evidence() -> None:
    """Bare unknown outside applicability or unsubstantiated applicability unknown must fail."""
    valid_unknown = make_valid_pdf_install_page()
    valid_unknown["applicability"] = {
        "status": "unknown",
        "description": (
            "Checked vendor manual PDF page 7; it lists Rocky Linux 9 but does not state "
            "whether ARM64 packages are included."
        ),
        "source_ids": ["src-pdf-p7"],
    }
    assert validate_page(valid_unknown) == []

    bare_unknown = make_valid_pdf_install_page()
    bare_unknown["applicability"] = {
        "status": "unknown",
        "description": "未知",
        "source_ids": ["src-pdf-p7"],
    }
    bare_unknown["review_basis"] = "unknown"
    bare_unknown["components"][0]["text"] = "N/A"

    issues = validate_page(bare_unknown)
    paths = {item["path"] for item in issues}
    assert "$.applicability.description" in paths
    assert "$.review_basis" in paths
    assert "$.components[0].text" in paths


def test_verification_passed_requires_execution_record_source() -> None:
    """Passed/failed verification cannot rely solely on wiki_revision or web sources."""
    page = make_valid_pdf_install_page()
    page["sources"].append(
        {
            "id": "src-web-docs",
            "kind": "web",
            "ref": "https://docs.fedoraproject.org/en-US/epel/",
            "locator": "section Quickstart",
        }
    )
    page["verification"][0]["source_ids"] = ["src-web-docs"]

    issues = validate_page(page)
    assert any(item["path"] == "$.verification[0].source_ids" for item in issues)

    page["verification"][0]["status"] = "documented"
    assert validate_page(page) == []


def test_conflicts_require_two_distinct_locatable_sources() -> None:
    """Conflicts must reference at least two distinct source locations."""
    page = make_valid_pdf_install_page()
    page["sources"].append(
        {
            "id": "src-pdf-p7-copy",
            "kind": "file",
            "ref": "asset-manual-pdf",
            "locator": "page 7",
        }
    )
    page["conflicts"] = [
        {
            "description": "Manual copy disagrees with itself.",
            "status": "open",
            "source_ids": ["src-pdf-p7", "src-pdf-p7-copy"],
        }
    ]
    issues = validate_page(page)
    assert any(item["path"] == "$.conflicts[0].source_ids" for item in issues)

    page["conflicts"][0]["source_ids"] = ["src-pdf-p7", "src-obs-run1"]
    assert validate_page(page) == []


def test_relations_and_self_inclusion_rules() -> None:
    """Unregistered relation types, self-relations, and self-inclusions must be rejected."""
    page = make_valid_pdf_install_page()
    page["relations"] = [{"type": "unregistered_rel", "page_id": "page-other"}]
    assert any("$.relations[0].type" in item["path"] for item in validate_page(page))

    page2 = make_valid_pdf_install_page()
    page2["relations"] = [{"type": REGISTERED_RELATION_TYPES[0], "page_id": page2["page_id"]}]
    page2["blocks"].append(
        {
            "id": "blk-self-inc",
            "kind": "inclusion",
            "source_ids": ["src-pdf-p7"],
            "value": {
                "page_id": page2["page_id"],
                "block_id": "blk-overview",
                "revision": page2["revision"],
            },
        }
    )
    page2["changed_blocks"].append("blk-self-inc")

    issues = validate_page(page2)
    paths = {item["path"] for item in issues}
    assert "$.relations[0].page_id" in paths
    assert "$.blocks[3].value" in paths


def test_initial_changed_blocks_and_revision_transition_rules() -> None:
    """Initial revision lists all blocks; updates validate deletions and prevent retired ID reuse."""
    rev1 = make_valid_pdf_install_page()
    rev1_missing = copy.deepcopy(rev1)
    rev1_missing["changed_blocks"] = ["blk-overview"]
    assert any(item["path"] == "$.changed_blocks" for item in validate_page(rev1_missing))

    # Valid rev2: removes blk-pdf-asset, keeps blk-overview & blk-install-cmd, records removal.
    rev2 = copy.deepcopy(rev1)
    rev2["revision"] = 2
    rev2["update_reason"] = "纠错"
    rev2["change_note"] = "Removed redundant PDF asset block after review."
    rev2["blocks"] = [blk for blk in rev2["blocks"] if blk["id"] != "blk-pdf-asset"]
    rev2["changed_blocks"] = ["blk-pdf-asset"]
    assert validate_page_transition(rev2, rev1, frozenset()) == []

    # Invalid rev2: declares a deleted block ID that never existed in rev1.
    rev2_bad_del = copy.deepcopy(rev2)
    rev2_bad_del["changed_blocks"] = ["blk-pdf-asset", "blk-never-existed"]
    assert any(
        item["path"] == "$.changed_blocks"
        for item in validate_page_transition(rev2_bad_del, rev1, frozenset())
    )

    # Invalid rev3: attempts to reuse retired block ID blk-pdf-asset.
    rev3_reuse = copy.deepcopy(rev1)
    rev3_reuse["revision"] = 3
    rev3_reuse["update_reason"] = "新资料"
    rev3_reuse["change_note"] = "Attempted to reuse previously removed block ID."
    rev3_reuse["changed_blocks"] = ["blk-pdf-asset"]
    issues = validate_page_transition(rev3_reuse, rev2, frozenset({"blk-pdf-asset"}))
    assert any(item["path"] == "$.blocks" for item in issues)
