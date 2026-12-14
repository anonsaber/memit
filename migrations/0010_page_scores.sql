-- Flat page quality & evidence scores from Gemini Decisions periodic/on-demand evaluation.
-- [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
-- [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.

CREATE TABLE IF NOT EXISTS page_scores (
    page_id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    scorer_model TEXT NOT NULL,
    overall_score REAL NOT NULL,
    evidence_score REAL NOT NULL,
    grounding_score REAL NOT NULL,
    freshness_score REAL NOT NULL,
    needs_maintenance_prob REAL NOT NULL,
    confidence REAL NOT NULL,
    scored_at TEXT NOT NULL,
    next_review_at TEXT NOT NULL,
    FOREIGN KEY (page_id) REFERENCES pages(page_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_page_scores_next_review
    ON page_scores(next_review_at ASC);
