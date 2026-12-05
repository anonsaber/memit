-- Record local email verification state on unified users.
-- # [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
-- # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.

-- New local registrations start unverified (0) until the verification link
-- is opened; OIDC-provisioned accounts are verified by their identity
-- provider. Existing accounts predate verification and are backfilled as
-- verified. Apply once via `wrangler d1 migrations apply` (wrangler tracks
-- applied migrations; re-running this file raw would fail on duplicate
-- column, which is the standard SQLite limitation for ALTER TABLE).
ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0;
UPDATE users SET email_verified = 1;
