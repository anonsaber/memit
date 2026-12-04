# Structured Data

This draft defines every field of each formal Wiki version. All 46 top-level fields are required. The server rejects missing or extra fields and incorrect types. Raw email follows the pending workflow until an agent prepares a formal version. All fields are supplied and maintained by an AI agent.

## Version and permissions

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| schema_version | integer | Contract version, initially 1, used to interpret history. |
| page_id | string | Stable page identifier retained across renames and revisions. |
| revision | positive integer | Per-page version starting at 1. Updates declare their base version to prevent concurrent overwrites. |
| recorded_at | timestamp | Agent-declared UTC version timestamp. |
| actor_id | string | Writer's stable identifier, which must match the authenticated identity. |
| policy_ref | string | Reference to the authorized permission policy. Historical versions and fragments require authorization too. |
| change_note | string | Changes and supporting rationale, or the reason for initial creation. |

## Subject and discovery

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| title | string | Independently recognizable topic title. |
| page_kind | enum | Primary purpose: 安装, 排障, 配置, 决策, 参考 or 项目记录. |
| language | string | Primary language tag, such as zh-CN. |
| purpose | string | Problem addressed and reason for recording. |
| summary | string | One to three sentences describing the problem and conclusion. |
| aliases | string array | Previous names, abbreviations and documented alternatives. |
| search_phrases | string array | User-oriented search questions, at least one. |
| projects | string array | Applicable or affected projects. |
| categories | string array | Registered category identifiers. |
| tags | string array | Canonical, deduplicated tag identifiers. |

## Applicability and operations

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| applicability | object | Applicable environments, versions or prerequisites, as defined below. |
| symptoms | evidence-item array | Observable symptoms and their conditions. |
| error_messages | evidence-item array | Original searchable error text or codes. |
| components | evidence-item array | Services, packages and modules and their roles. |
| environments | environment-item array | Known OS, architecture, runtime or version constraints. |
| prerequisites | evidence-item array | Conditions required before execution. |
| dependencies | evidence-item array | Dependencies and supported version requirements. |
| required_access | evidence-item array | Access needed in the target environment, separate from Wiki read permissions. |
| steps | step array | Ordered references to operation blocks. |
| configuration | evidence-item array | Configuration keys, locations and reasons for values. Use placeholders for credentials. |
| verification | check-item array | Verification method, expected result and whether it was actually executed. |
| rollback | step array | Evidence-backed ordered reversal or recovery steps. |
| failure_modes | evidence-item array | Known failure conditions and symptoms. |
| constraints | evidence-item array | Explicit restrictions, exceptions and unsupported combinations. |

## Content, sources and analysis

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| blocks | array | Ordered content with at least one block. Block IDs are stable reference anchors. |
| sources | array | At least one source, including raw email, attachment, web page or personal observation. |
| attachments | array | Associated originals and display purposes. Versions can share attachments. |
| claims | claim-item array | Independently checkable conclusions linked to blocks and evidence. |
| decisions | decision-item array | Chosen approach, rationale and evidence. |
| alternatives | evidence-item array | Alternatives actually considered and their tradeoffs. |
| conflicts | conflict-item array | Unresolved or explained source disagreements. |
| open_questions | evidence-item array | Specific questions left by the material and their sources. |

## Relationships and maintenance

| Field | Type | Purpose and constraints |
| --- | --- | --- |
| relations | array | Relationships to other pages for graph maintenance. |
| changed_blocks | string array | Added, changed or removed block IDs. Initial submission lists all blocks. |
| update_reason | enum | One of 建页, 新资料, 纠错, 环境变化, 关系整理 or 元数据维护. |
| affected_pages | string array | Pages known to be affected and needing reference checks. |
| review_by | date | Estimated validity date for readers. |
| review_basis | string | Reason for the estimate, including version, release cycle or other basis. |
| review_triggers | evidence-item array | Specific changes that should prompt rechecking, such as upstream ending support. |

## Composite fields

All listed keys are required and identifiers are nonempty strings.

- applicability contains status, description and source_ids. Status is known or unknown. Known describes the scope. Unknown explains locations checked and why the value cannot be determined, with source IDs locating the evidence.
- Each source contains id, kind, ref and locator. Kind is email, file, web, observation or wiki_revision. Ref identifies a retrievable original, observation or exact revision. Locator identifies the page, section, email paragraph or timestamp. Use “全文” for an entire record. Source IDs in content must refer to this version's sources.
- Each attachment contains asset_id, media_type and caption. Asset IDs identify retained originals. Evidence also requires a source location.
- Each block contains id, kind, source_ids and value. Kind is text, code, asset or inclusion. Text value contains role and text, with role 原文, 摘要, 观察 or 推断. Code value contains language and code. Asset value contains asset_id referencing this page's attachment. Inclusion value contains page_id, block_id and revision. The server checks the target and read permissions. A moved block retains its ID, and a removed ID cannot be reused.
- Each relation contains type and page_id referencing registered relation type and target. External agents update persisted relationships and graphs through MCP, background agents through the internal API.

## Array member keys

Every key is required. Unless stated otherwise, text is nonempty. source_ids contains at least one source from this version. block_id and block_ids identify blocks in this version. Deleted changed_blocks IDs must exist in the previous version.

| Member | Keys | Rules |
| --- | --- | --- |
| Evidence | text, source_ids | One verifiable fact, condition or question. |
| Environment | dimension, value, source_ids | Dimension identifies OS, architecture or version; value preserves its precise range. |
| Step | block_id, purpose, source_ids | Purpose describes the result; commands reside in the block. |
| Check | method, expected, status, source_ids | Status is documented, passed or failed. Passed and failed must point to an actual execution record. |
| Decision | choice, reason, source_ids | The chosen approach and rationale. |
| Claim | statement, basis, block_ids, source_ids | Basis is 引文, 观察 or 推断. At least one block is required. |
| Conflict | description, status, source_ids | Status is open or resolved. At least two locatable sources are required; resolved descriptions explain the evidence. |

All arrays must be present. Empty arrays mean the material contains no recorded items in that category. Empty rollback does not establish that an operation is reversible or needs no rollback. Agents must not invent operations, results or sources. The server checks types and references and checks whether explicitly documented items were omitted.

## MCP guidance before the first submission

Connection instructions must state that every field is required. Tool discovery repeats that requirement and the rejection consequences, and publishes every top-level and nested required key, types, enums, evidence requirements, empty-array and unknown rules.

Tell the agent: “Submit all 46 top-level fields and every required nested key. Use source-backed facts. Use empty arrays or evidence-backed unknown only where the contract permits. Missing or extra fields, fabricated facts or sources, and filler cause the entire submission to be rejected without creating a formal version. Correct the returned paths and reasons and resubmit.” The count and rules must match the current tool contract.

Acceptance checks whether a newly connected agent can identify required fields, permitted empty values and rejection consequences before its first write. Return all issues discovered in the current pass together.

## Submission and acceptance

Agents create and maintain all 46 fields, including identifiers, timestamps, revision numbers and policy references. External agents submit through MCP; background agents may call the internal API. Both use the same contract, published by MCP. The server updates stored data from agent submissions and automatically authenticates, validates and reviews both paths. Passing submissions are saved without human approval. Missing or invalid fields, content review failure or version conflicts are returned to the agent for correction. Extra keys and blank strings are rejected. Empty attachments, categories, tags or relations are reviewed against source material. Only applicability currently permits an evidence-backed structured unknown.

Accept using an installation note citing page 7 of a PDF. After clearing pending email, the source still locates the original page. After a new revision, the old revision retains its referenced source version. Reject unknown keys, missing keys, dangling references and unsupported unknown values with field paths and reasons.
