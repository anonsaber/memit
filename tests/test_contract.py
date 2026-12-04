"""TDD regression tests for the Horizontal-Vertical Weaving (连横合纵) universal flat v1 contract.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.
"""

from __future__ import annotations

import copy
from typing import Any

from wiki.contract import (
    FIELD_COUNT,
    FIELD_REGISTRY,
    PAGE_SCHEMA,
    REGISTERED_RELATION_TYPES,
    FieldSpec,
    build_mcp_instructions,
    build_page_schema,
    validate_page,
    validate_page_transition,
)


def make_valid_pdf_install_page() -> dict[str, Any]:
    """Create a valid 51-field universal flat v1 installation note citing page 7 of a PDF."""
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
        "applicability_status": "known",
        "applicability_description": "Applies to Rocky Linux 9 x86_64 hosts with root dnf access.",
        "applicability_source_ids": ["src-pdf-p7"],
        "context_conditions": [
            "os: Rocky Linux 9.x [^src-pdf-p7]",
        ],
        "symptoms": [],
        "error_messages": [],
        "components": [
            "epel-release RPM package provides Extra Packages for Enterprise Linux. [^src-pdf-p7]",
        ],
        "prerequisites": [
            "CRB repository should be enabled for full EPEL package compatibility. [^src-pdf-p7]",
        ],
        "dependencies": [
            "dnf package manager [^src-pdf-p7]",
        ],
        "required_access": [
            "Root or sudo privileges on target host [^src-pdf-p7]",
        ],
        "steps": [
            "#blk-install-cmd Install the epel-release repository package. [^src-pdf-p7]",
        ],
        "configuration": [],
        "verification": [
            "[passed] Run dnf repolist and check epel entry is enabled. => epel repository appears in enabled repo list. [^src-obs-run1]",
        ],
        "rollback": [],
        "failure_modes": [],
        "constraints": [],
        "claims": [
            "[观察] #blk-install-cmd epel-release installs cleanly via dnf on Rocky Linux 9. [^src-pdf-p7,src-obs-run1]",
        ],
        "decisions": [],
        "alternatives": [],
        "conflicts": [],
        "open_questions": [],
        "review_triggers": [
            "Rocky Linux 9 reaches end of active maintenance. [^src-pdf-p7]",
        ],
        "relations": [
            "depends_on:page-rocky9-crb",
        ],
        "changed_blocks": ["blk-overview", "blk-install-cmd", "blk-pdf-asset"],
        "update_reason": "建页",
        "affected_pages": [],
        "review_by": "2027-06-04",
        "review_basis": "Rocky Linux 9 minor release cycle is roughly 6 months.",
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
        "text_blocks": [
            {
                "id": "blk-overview",
                "position": 1,
                "role": "摘要",
                "text": "Vendor guide page 7 specifies installing epel-release with dnf.",
                "source_ids": ["src-pdf-p7"],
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
                "asset_id": "asset-manual-pdf",
                "source_ids": ["src-pdf-p7"],
            }
        ],
        "inclusion_blocks": [],
    }


def test_schema_declares_all_51_universal_flat_fields_with_zero_multi_level_nesting() -> None:
    """Contract schema must enforce all 51 universal flat fields with max depth <= 1."""
    assert FIELD_COUNT == 51
    assert len(PAGE_SCHEMA["properties"]) == FIELD_COUNT
    assert len(PAGE_SCHEMA["required"]) == FIELD_COUNT
    assert PAGE_SCHEMA["additionalProperties"] is False

    for prop_name, prop_schema in PAGE_SCHEMA["properties"].items():
        assert prop_schema.get("type") != "object", f"Unexpected top-level object: {prop_name}"
        if prop_schema.get("type") == "array":
            item_schema = prop_schema["items"]
            if item_schema.get("type") == "object":
                for sub_name, sub_schema in item_schema["properties"].items():
                    assert sub_schema.get("type") != "object", (
                        f"Multi-level nesting detected at {prop_name}[].{sub_name}"
                    )


def test_non_technical_domain_page_passes_cleanly() -> None:
    """Non-technical SOP/policy pages pass without being forced into ops-specific fields."""
    page = make_valid_pdf_install_page()
    page["page_id"] = "page-expense-policy"
    page["title"] = "员工差旅财务报销流程"
    page["page_kind"] = "流程"
    page["purpose"] = "规范员工出差后的发票提交与审批报销步骤。"
    page["summary"] = "出差结束后 7 个工作日内提交电子发票与行程单，经直属主管和财务复核后打款。"
    page["tags"] = ["财务报销", "差旅", "oa-flow"]
    page["context_conditions"] = ["适用对象: 正式员工 [^src-pdf-p7]"]
    page["steps"] = []
    page["claims"] = ["[引文] #blk-overview 财务制度要求 7 个工作日内提交报销申请。 [^src-pdf-p7]"]
    page["verification"] = []
    page["code_blocks"] = []
    page["asset_blocks"] = []
    page["changed_blocks"] = ["blk-overview"]
    assert validate_page(page) == []


def test_canonical_free_style_tag_validation() -> None:
    """Tags allow free-style lowercase/CJK slugs (centos7, jenkins, jdk, 财务报销) and reject bad style."""
    ok_page = make_valid_pdf_install_page()
    ok_page["tags"] = ["centos7", "jenkins", "jdk", "jdk-17", "财务报销"]
    assert validate_page(ok_page) == []

    empty_tags = make_valid_pdf_install_page()
    empty_tags["tags"] = []
    assert any(item["path"] == "$.tags" for item in validate_page(empty_tags))

    for bad_tag in ("Jenkins", "centos 7", "jenkins_ci", "#jdk", "-leading", "trailing-"):
        bad_page = make_valid_pdf_install_page()
        bad_page["tags"] = [bad_tag]
        issues = validate_page(bad_page)
        assert issues, f"Expected malformed tag {bad_tag!r} to be rejected"
        assert any("$.tags" in item["path"] for item in issues)


def test_declarative_registry_one_line_extensibility() -> None:
    """Adding one FieldSpec dynamically updates generated JSON Schema and MCP instructions."""
    extended_registry = (
        *FIELD_REGISTRY,
        FieldSpec(
            name="owner_team",
            kind="scalar_str",
            description="Responsible owner or team identifier.",
            allow_unknown=False,
            allow_empty=False,
            unique_items=False,
            enum_values=(),
            schema_override=None,
        ),
    )
    extended_schema = build_page_schema(extended_registry)
    extended_instructions = build_mcp_instructions(extended_registry)

    assert len(extended_schema["properties"]) == FIELD_COUNT + 1
    assert "owner_team" in extended_schema["required"]
    assert f"{FIELD_COUNT + 1} top-level fields" in extended_instructions


def test_valid_pdf_page_passes_validation() -> None:
    """A valid 51-field flat v1 PDF installation page must pass with zero issues."""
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
    """All dangling flat citations, anchors, and asset refs must be reported in one pass."""
    page = make_valid_pdf_install_page()
    page["applicability_source_ids"] = ["src-missing-1"]
    page["context_conditions"] = ["os: Rocky Linux 9 [^src-missing-2]"]
    page["steps"] = ["#blk-missing Install epel-release. [^src-pdf-p7]"]
    page["claims"] = ["[观察] #blk-missing-claim Verified on host. [^src-pdf-p7]"]
    page["asset_blocks"][0]["asset_id"] = "asset-missing"

    issues = validate_page(page)
    paths = {item["path"] for item in issues}

    assert "$.applicability_source_ids" in paths
    assert "$.context_conditions[0]" in paths
    assert "$.steps[0]" in paths
    assert "$.claims[0]" in paths
    assert "$.asset_blocks[0].asset_id" in paths


def test_duplicate_identifiers_positions_and_tags_are_rejected() -> None:
    """Duplicate tags, source IDs, block IDs/positions across arrays, attachment IDs, and relations fail."""
    page_tags = make_valid_pdf_install_page()
    page_tags["tags"] = ["epel", "epel"]
    assert any(item["path"] == "$.tags" for item in validate_page(page_tags))

    page_dups = make_valid_pdf_install_page()
    page_dups["sources"].append(copy.deepcopy(page_dups["sources"][0]))
    page_dups["code_blocks"].append(
        {
            "id": "blk-overview",
            "position": 1,
            "language": "bash",
            "code": "echo hi",
            "source_ids": ["src-pdf-p7"],
        }
    )
    page_dups["attachments"].append(copy.deepcopy(page_dups["attachments"][0]))
    page_dups["relations"] = ["depends_on:page-rocky9-crb", "depends_on:page-rocky9-crb"]

    assert any(item["path"] == "$.relations" for item in validate_page(page_dups))

    page_dups["relations"] = ["depends_on:page-rocky9-crb"]
    issues = validate_page(page_dups)
    paths = {item["path"] for item in issues}
    assert "$.sources[2].id" in paths
    assert "$.code_blocks[1].id" in paths
    assert "$.code_blocks[1].position" in paths
    assert "$.attachments[1].asset_id" in paths


def test_unknown_allowed_only_on_applicability_with_evidence() -> None:
    """Evidence-backed unknown passes on applicability; bare unknown/placeholder elsewhere fails."""
    valid_unknown = make_valid_pdf_install_page()
    valid_unknown["applicability_status"] = "unknown"
    valid_unknown["applicability_description"] = (
        "Checked vendor manual PDF page 7; it lists Rocky Linux 9 but does not state "
        "whether ARM64 packages are included."
    )
    assert validate_page(valid_unknown) == []

    bare_unknown = make_valid_pdf_install_page()
    bare_unknown["applicability_status"] = "unknown"
    bare_unknown["applicability_description"] = "未知"
    bare_unknown["review_basis"] = "unknown"
    bare_unknown["components"] = ["unknown: not in manual [^src-pdf-p7]"]

    issues = validate_page(bare_unknown)
    paths = {item["path"] for item in issues}
    assert "$.applicability_description" in paths
    assert "$.review_basis" in paths
    assert "$.components[0]" in paths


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
    page["verification"] = [
        "[passed] Run dnf repolist => epel enabled [^src-web-docs]",
    ]

    issues = validate_page(page)
    assert any(item["path"] == "$.verification[0]" for item in issues)

    page["verification"] = [
        "[documented] Run dnf repolist => epel enabled [^src-web-docs]",
    ]
    assert validate_page(page) == []


def test_conflicts_require_two_distinct_locatable_sources() -> None:
    """Conflicts must cite at least two distinct source locations."""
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
        "[open] Manual copy disagrees with itself. [^src-pdf-p7,src-pdf-p7-copy]",
    ]
    issues = validate_page(page)
    assert any(item["path"] == "$.conflicts[0]" for item in issues)

    page["conflicts"] = [
        "[open] Manual page 7 and live observation disagree on repo name. [^src-pdf-p7,src-obs-run1]",
    ]
    assert validate_page(page) == []


def test_relations_and_self_inclusion_rules() -> None:
    """Unregistered relation types, self-relations, and self-inclusions must be rejected."""
    page = make_valid_pdf_install_page()
    page["relations"] = ["unregistered_rel:page-other"]
    assert any(item["path"] == "$.relations[0]" for item in validate_page(page))

    page2 = make_valid_pdf_install_page()
    page2["relations"] = [f"{REGISTERED_RELATION_TYPES[0]}:{page2['page_id']}"]
    page2["inclusion_blocks"].append(
        {
            "id": "blk-self-inc",
            "position": 4,
            "target_page_id": page2["page_id"],
            "target_block_id": "blk-overview",
            "target_revision": page2["revision"],
            "source_ids": ["src-pdf-p7"],
        }
    )
    page2["changed_blocks"].append("blk-self-inc")

    issues = validate_page(page2)
    paths = {item["path"] for item in issues}
    assert "$.relations[0]" in paths
    assert "$.inclusion_blocks[0]" in paths


def test_initial_changed_blocks_and_revision_transition_rules() -> None:
    """Initial revision lists all blocks; updates validate deletions and prevent retired ID reuse."""
    rev1 = make_valid_pdf_install_page()
    rev1_missing = copy.deepcopy(rev1)
    rev1_missing["changed_blocks"] = ["blk-overview"]
    assert any(item["path"] == "$.changed_blocks" for item in validate_page(rev1_missing))

    rev2 = copy.deepcopy(rev1)
    rev2["revision"] = 2
    rev2["update_reason"] = "纠错"
    rev2["change_note"] = "Removed redundant PDF asset block after review."
    rev2["asset_blocks"] = []
    rev2["changed_blocks"] = ["blk-pdf-asset"]
    assert validate_page_transition(rev2, rev1, frozenset()) == []

    rev2_bad_del = copy.deepcopy(rev2)
    rev2_bad_del["changed_blocks"] = ["blk-pdf-asset", "blk-never-existed"]
    assert any(
        item["path"] == "$.changed_blocks"
        for item in validate_page_transition(rev2_bad_del, rev1, frozenset())
    )

    rev3_reuse = copy.deepcopy(rev1)
    rev3_reuse["revision"] = 3
    rev3_reuse["update_reason"] = "新资料"
    rev3_reuse["change_note"] = "Attempted to reuse previously removed block ID."
    rev3_reuse["changed_blocks"] = ["blk-pdf-asset"]
    issues = validate_page_transition(rev3_reuse, rev2, frozenset({"blk-pdf-asset"}))
    assert any(item["path"] == "$.text_blocks" for item in issues)
