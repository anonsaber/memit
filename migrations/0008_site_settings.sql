-- [PLANS]: 8. Support runtime site settings managed through the /admin setup wizard in D1.
-- [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The LLM endpoint and model are configurable through an OpenAI-compatible interface.

CREATE TABLE IF NOT EXISTS site_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
