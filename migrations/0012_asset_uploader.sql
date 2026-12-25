-- Track direct-uploaded asset ownership for standalone attachment uploads (HTTP / MCP)
ALTER TABLE assets ADD COLUMN uploaded_by TEXT;
