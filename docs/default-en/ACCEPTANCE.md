# Acceptance Criteria

The product requirements and the complete version contract are in [REQUIREMENTS.md](REQUIREMENTS.md) and [STRUCTURED_DATA.md](STRUCTURED_DATA.md). Their requirements apply to their respective implementation stages. A criterion is complete only when its behavior has been executed and verified.

1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
7. Background maintenance supports unattended updates of content, tags and relationships. Factual changes require evidence and automated review. The validity date is presented to readers without requiring reminders.
8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes Python Workers and the official Python SDK. The LLM endpoint and model are configurable through an OpenAI-compatible interface. Redis and an external executor remain conditional choices.
9. Validate a real MCP read and reviewed write, reporting Worker CPU time, end-to-end latency and model cost. Exercise a PDF email through rejection, correction, submission and cleanup, then retrieve the cited original page.
