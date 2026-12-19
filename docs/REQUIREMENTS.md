# Basic Requirements

See [STRUCTURED_DATA.md](STRUCTURED_DATA.md) for the formal version contract.

## Problem statement (condensed pain points)

Knowledge capture fails in practice for eleven recurring reasons, which Memit's contract answers field by field: optional fields are never completed (everything is required); context is lost months later (every page records what problem it solved and why it was kept); writing burden (agents, not humans, fill the contract); isolated records (tags, relations, and graph weaving); repeated work (similar-page search before write); mixed media (asset and PDF handling with original retention); lost provenance (evidence citations with locators); content expiry (mandatory estimated validity date, shown without reminders); tag drift (canonical slug rules); scattered subjects (one page per subject, merged not appended); lost exploration (chat/terminal output becomes a wiki page). Traceability demands every change keep a version with rationale, and reuse demands stable fragment anchors rather than line-number references. Full scenarios: git history of `PAIN_POINTS.md` (removed 2026-12-19).

## Access

The current phase does not include a full wiki reader/editor frontend (`GET /` serves a bilingual landing page for browsers, and `/api/v1/auth/*` serves minimal HTML pages for email verification and password reset).

Deploy the Wiki on Cloudflare with MCP, email and HTTP API entry points. AI clients access a standard MCP endpoint over HTTPS. Users send material to an address. Other programs use HTTPS to query or submit raw material for processing.

Email Routing is planned to deliver messages to an Email Worker. A shared Wiki API for the email and MCP services is a candidate design.

## Submission and email processing

Agents generate, complete and modify formal data. External agents submit through MCP. Background agents can call the internal Wiki API directly. Both paths use automated checks for authorization, fields and versions, and invoke the configured server-side LLM under content-review rules. Accepted submissions are saved automatically. Rejections identify fields, reasons and needed material. Unavailable review can be retried.

“Unknown” is an exception explicitly allowed per field. It requires identifying checked material, the exact source location and why it cannot establish the value. For example, a manual may list supported OS versions without specifying CPU architecture. A bare claim that nothing was found, repeated generic explanations or fabricated sources must be rejected. Every submission requires an estimated validity date and supporting rationale, displayed without reminders.

The Email Worker stores original emails and attachments in pending. An authorized agent claims and organizes them through MCP and submits under the formal write rules. Pending data is cleared only after the version is saved and cited originals can be retrieved independently. PDF references identify the original version and page. Failed reviews retain pending data. Repeated claims, submissions and cleanup must not create duplicate versions or delete evidence.

MCP informs agents upon connection that every field in the current contract is required. Tool discovery exposes the full input structure, constraints and rejection conditions. Fabricated values, false evidence or filler cause rejection of the entire submission without a formal version. Agents must correct the returned issues and resubmit.

MCP exposes discoverable input and output descriptions for body content, code, attachments, source locations and cross-page references. Read results distinguish original material, summaries and inference and allow retrieval of authorized originals.

## Identity and authorization

A decoupled identity system supports replaceable adapters for local accounts, OpenID Connect (OIDC), static tokens, or other authentication systems. Provider-specific implementations stay outside the main service.

A unified local user source uses platform-unique lowercase email addresses (`email`) and supports local password authentication (`email + password`), self-service registration, outbound JMAP email verification and password reset (`/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/auth/verify-email`, `/api/v1/auth/password-reset/request`, `/api/v1/auth/password-reset/confirm`, `/api/v1/auth/password-reset/form`, `/api/v1/users/me`, `/api/v1/users/me/password`, `/api/v1/users/me/tokens`, `/api/v1/users/me/tokens/{token_id}`, and admin management at `/api/v1/admin/users`, `/api/v1/admin/users/{user_id}`, and `/api/v1/admin/test-email`). Unverified accounts (`email_verified = false`) can log in and read, but MCP writes, password changes, and password resets are blocked until the email is verified. When logging in via OIDC, the service matches the verified OIDC `email` against the local user record so both login paths resolve to the same `user_id` and roles; unknown verified OIDC emails are automatically provisioned as standard `user` accounts (unless self-service registration is disabled). Disabled users are blocked across local login, personal MCP tokens, and OIDC. MCP `whoami` reports `authenticated`, `is_admin`, `email`, `email_verified`, `verification_notice`, `display_name`, `source_ip`, `actor_id`, `roles`, and `provider` so MCP callers can reliably recognize administrators and verification status.

A decoupled extensible authorization system supports rules based on categories, tags and other forms and is configurable through MCP.

When a prompt does not specify a read scope and no applicable restriction exists, anyone may read, including anonymous users. Existing pages retain their read policy when an update does not mention permissions. Administrators may restrict access. Read, write, modify, delete, create, lock and unlock are independently authorized. Write does not automatically grant create or modify, and lock does not grant unlock. All entry points and background tasks check the relevant operation.

Conditional rules can combine a page's stable ID, authenticated user, source IP or CIDR and permitted operations. Each request uses the actual source IP established by the trusted entry point. Every condition must match. For example, a rule may permit user A to modify the EPEL installation page from 203.0.113.8. Other users, IPs, pages or delete operations do not match. Explicit read restrictions are needed to override public reading.

Automated tag, category and graph changes that alter visibility require separate permission-management authorization. Body, attachments, search, graph, references and history are access-checked. An ordinary maintenance agent must not expose restricted material through label changes.

## Versions, references and search

Each formal update creates a timeline version with change rationale. Stable anchors identify referenced page fragments. Current pages follow applicable updated source content, while historical versions reproduce the source version used at the time. Missing anchors or conflicting applicability are reported rather than resolving to unrelated content.

Background agents periodically inspect text, tags and relationships. Readers can still see a record and its validity date once the date is reached. Automatic changes to factual claims require new evidence and the usual review. Changes limited to tags or relations update the applicable scope.

Search supports finding records by symptoms or task descriptions. Similar submissions surface existing pages and reasons so an agent can decide whether to amend or create. Cross-source analysis retains conclusions and evidence to identify effects of source or version changes. If vector search is used, independently verify the embedding API and cost.

## Deployment and resources

Prefer Cloudflare free-tier resources, including Vectorize, D1, Durable Objects, Workers and Workers KV. R2 may store screenshots, configuration samples, logs and other attachments.

Use a configurable OpenAI-compatible LLM endpoint and model. Workers AI is not required. MCP must follow the official protocol. The Worker is TypeScript on Cloudflare Workers, using the official MCP TypeScript SDK (the original Python Workers implementation was retired after its runtime memory limits proved binding).

Synchronous MCP and API requests must fit free-tier HTTP CPU limits. Measure Worker CPU and end-to-end latency for typical reads, writes, larger text and external LLM calls. Use the results to decide which operations need splitting or asynchronous execution. [Cloudflare Workers limits](https://developers.cloudflare.com/workers/platform/limits/#cpu-time)

If a task cannot reasonably fit free-tier resources after measurement and splitting, an external executor such as a VPS process may claim work and write results through the Wiki API. The execution tool remains undecided. Avoid Redis where possible and consider it only for a specific unmet need.

## Acceptance scenarios

Measure CPU, end-to-end latency and model costs for a real MCP read and reviewed write. For email, exercise receipt of a PDF, rejection, correction, formal submission and pending cleanup, and verify that the cited original page remains retrievable.
