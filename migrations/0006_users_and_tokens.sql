-- Unified flat users and personal MCP/session token tables for local + OIDC email binding.
-- # [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
-- # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT,
    roles_json TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_tokens (
    token_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    token_kind TEXT NOT NULL,
    token_prefix TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT,
    last_used_at TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_user_tokens_hash ON user_tokens(token_hash);
CREATE INDEX IF NOT EXISTS idx_user_tokens_user_id ON user_tokens(user_id, created_at DESC);
