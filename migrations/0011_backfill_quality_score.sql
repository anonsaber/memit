-- Idempotently backfill quality_score = -1 on existing 36-field revisions.
-- [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation.
-- [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture.

UPDATE page_revisions
SET payload_json = json_set(payload_json, '$.quality_score', -1)
WHERE json_type(payload_json, '$.quality_score') IS NULL;
