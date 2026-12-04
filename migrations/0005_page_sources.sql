-- Flat source-reference index for reverse impact lookup across pages (Horizontal-Vertical Weaving).
-- # [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
-- # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.

CREATE TABLE IF NOT EXISTS page_sources (
    page_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    source_locator TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (page_id, source_id),
    FOREIGN KEY (page_id) REFERENCES pages(page_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_page_sources_ref ON page_sources(source_ref, page_id);
