"""Unified user and personal MCP/session token persistence (SQLite and Cloudflare D1).

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:  # sqlite3 loads only for local/SQLite paths, not D1 Workers.
    import sqlite3

from wiki.storage.bootstrap import ensure_d1_oauth_schema
from wiki.storage.d1_store import _extract_changes, _extract_rows, _to_py

UserStatus = Literal["active", "disabled"]
TokenKind = Literal["mcp", "session"]


@dataclass(frozen=True)
class UserRecord:
    """Flat domain record representing a unified platform user (local + OIDC email-bound)."""

    user_id: str
    email: str
    display_name: str
    password_hash: str | None
    roles: frozenset[str]
    status: UserStatus
    created_at: str
    updated_at: str
    # True once the email address was verified (verification link, or the
    # OIDC identity provider). Defaults True so rows read from a database
    # without migration 0007 behave as verified.
    email_verified: bool = True


@dataclass(frozen=True)
class UserTokenRecord:
    """Flat domain record representing a user-issued MCP or session Bearer token."""

    token_id: str
    user_id: str
    name: str
    token_kind: TokenKind
    token_prefix: str
    token_hash: str
    expires_at: str | None
    last_used_at: str | None
    revoked_at: str | None
    created_at: str


@dataclass(frozen=True)
class OAuthClientRecord:
    """Flat domain record representing an OAuth 2.0 client for Cloud MCP."""

    client_id: str
    owner_user_id: str | None
    client_name: str
    client_secret_prefix: str
    client_secret_hash: str
    redirect_uris_text: str
    revoked_at: str | None
    created_at: str


@dataclass(frozen=True)
class OAuthCodeRecord:
    """Flat domain record representing a single-use OAuth 2.0 authorization code."""

    code_hash: str
    client_id: str
    user_id: str
    redirect_uri: str
    scope: str
    code_challenge: str
    code_challenge_method: str
    expires_at: str
    used_at: str | None
    created_at: str


class DuplicateEmailError(RuntimeError):
    """Raised when attempting to create a user with an already-registered email."""


def _row_to_user(row: dict[str, Any]) -> UserRecord:
    raw_roles = json.loads(str(row["roles_json"]))
    return UserRecord(
        user_id=str(row["user_id"]),
        email=str(row["email"]),
        display_name=str(row["display_name"]),
        password_hash=str(row["password_hash"]) if row.get("password_hash") is not None else None,
        roles=frozenset(str(r) for r in raw_roles if str(r).strip()),
        status="disabled" if str(row["status"]) == "disabled" else "active",
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        # Missing column (migration 0007 not applied yet) reads as verified.
        email_verified=bool(row.get("email_verified", 1)),
    )


def _row_to_token(row: dict[str, Any]) -> UserTokenRecord:
    return UserTokenRecord(
        token_id=str(row["token_id"]),
        user_id=str(row["user_id"]),
        name=str(row["name"]),
        token_kind="session" if str(row["token_kind"]) == "session" else "mcp",
        token_prefix=str(row["token_prefix"]),
        token_hash=str(row["token_hash"]),
        expires_at=str(row["expires_at"]) if row.get("expires_at") is not None else None,
        last_used_at=str(row["last_used_at"]) if row.get("last_used_at") is not None else None,
        revoked_at=str(row["revoked_at"]) if row.get("revoked_at") is not None else None,
        created_at=str(row["created_at"]),
    )


def _row_to_oauth_client(row: dict[str, Any]) -> OAuthClientRecord:
    return OAuthClientRecord(
        client_id=str(row["client_id"]),
        owner_user_id=str(row["owner_user_id"]) if row.get("owner_user_id") is not None else None,
        client_name=str(row["client_name"]),
        client_secret_prefix=str(row["client_secret_prefix"]),
        client_secret_hash=str(row["client_secret_hash"]),
        redirect_uris_text=str(row["redirect_uris_text"]),
        revoked_at=str(row["revoked_at"]) if row.get("revoked_at") is not None else None,
        created_at=str(row["created_at"]),
    )


def _row_to_oauth_code(row: dict[str, Any]) -> OAuthCodeRecord:
    return OAuthCodeRecord(
        code_hash=str(row["code_hash"]),
        client_id=str(row["client_id"]),
        user_id=str(row["user_id"]),
        redirect_uri=str(row["redirect_uri"]),
        scope=str(row["scope"]),
        code_challenge=str(row["code_challenge"]),
        code_challenge_method=str(row["code_challenge_method"]),
        expires_at=str(row["expires_at"]),
        used_at=str(row["used_at"]) if row.get("used_at") is not None else None,
        created_at=str(row["created_at"]),
    )


class UserStore(Protocol):
    """Replaceable async persistence interface for unified users and personal MCP tokens."""

    async def count_users(self) -> int:
        """Return total number of registered users."""
        ...

    async def get_user_by_id(self, user_id: str) -> UserRecord | None:
        """Load a user by stable user_id."""
        ...

    async def get_user_by_email(self, email: str) -> UserRecord | None:
        """Load a user by normalized lowercase email."""
        ...

    async def create_user(self, user: UserRecord) -> UserRecord:
        """Persist a new user; raises DuplicateEmailError if email already exists."""
        ...

    async def create_initial_admin_user(self, user: UserRecord) -> UserRecord | None:
        """Atomically insert `user` only if `users` is empty; returns None if already non-empty."""
        ...

    async def update_user(
        self,
        user_id: str,
        display_name: str,
        roles: frozenset[str],
        status: UserStatus,
        password_hash: str | None,
        updated_at: str,
    ) -> UserRecord | None:
        """Update mutable user attributes and return updated UserRecord, or None if missing."""
        ...

    async def mark_email_verified(self, user_id: str) -> bool:
        """Mark the user's email verified; False when the email_verified column is absent.

        Returns False when migration 0007 has not been applied yet (no such
        column) or the user does not exist; the caller turns the missing-column
        case into a clear error instead of a crash.
        """
        ...

    async def list_users(self, limit: int) -> list[UserRecord]:
        """List users ordered by creation time descending."""
        ...

    async def create_token(self, token: UserTokenRecord) -> UserTokenRecord:
        """Persist a new hashed user token."""
        ...

    async def get_token_and_user_by_hash(
        self, token_hash: str
    ) -> tuple[UserTokenRecord, UserRecord] | None:
        """Lookup a token and its owning user in a single joined query."""
        ...

    async def touch_token_last_used(self, token_id: str, used_at: str) -> None:
        """Record the latest usage timestamp on a token."""
        ...

    async def list_tokens_for_user(
        self, user_id: str, include_revoked: bool
    ) -> list[UserTokenRecord]:
        """List tokens belonging to user_id."""
        ...

    async def revoke_token(
        self, token_id: str, owner_user_id: str | None, revoked_at: str
    ) -> bool:
        """Revoke a token (restricted to owner_user_id when provided)."""
        ...

    async def revoke_tokens_for_user(
        self, user_id: str, token_kind: TokenKind | None, revoked_at: str
    ) -> int:
        """Revoke all active tokens for user_id (optionally filtered by token_kind)."""
        ...

    async def purge_expired_tokens(self, now_iso: str) -> int:
        """Delete expired or long-revoked tokens from storage."""
        ...

    async def create_oauth_client(self, client: OAuthClientRecord) -> OAuthClientRecord:
        """Persist a new OAuth 2.0 client."""
        ...

    async def get_oauth_client(self, client_id: str) -> OAuthClientRecord | None:
        """Load an OAuth 2.0 client by client_id."""
        ...

    async def list_oauth_clients_for_user(
        self, owner_user_id: str, include_revoked: bool
    ) -> list[OAuthClientRecord]:
        """List OAuth 2.0 clients owned by owner_user_id."""
        ...

    async def revoke_oauth_client(
        self, client_id: str, owner_user_id: str | None, revoked_at: str
    ) -> bool:
        """Revoke an OAuth 2.0 client (restricted to owner_user_id when provided)."""
        ...

    async def create_oauth_code(self, code: OAuthCodeRecord) -> OAuthCodeRecord:
        """Persist a short-lived single-use OAuth 2.0 authorization code."""
        ...

    async def consume_oauth_code(self, code_hash: str, now_iso: str) -> OAuthCodeRecord | None:
        """Atomically mark an active authorization code used and return it, or None."""
        ...


class SqliteUserStore:
    """SQLite UserStore sharing the SqliteWikiStorage connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    async def count_users(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
        return int(row["cnt"]) if row is not None else 0

    async def get_user_by_id(self, user_id: str) -> UserRecord | None:
        row = self._conn.execute(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return _row_to_user(dict(row)) if row is not None else None

    async def get_user_by_email(self, email: str) -> UserRecord | None:
        row = self._conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (email.strip().lower(),),
        ).fetchone()
        return _row_to_user(dict(row)) if row is not None else None

    async def create_user(self, user: UserRecord) -> UserRecord:
        import sqlite3  # lazy: D1 Workers never load sqlite3

        roles_json = json.dumps(sorted(user.roles), ensure_ascii=False)
        try:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO users (
                        user_id, email, display_name, password_hash,
                        roles_json, status, email_verified, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user.user_id,
                        user.email.strip().lower(),
                        user.display_name,
                        user.password_hash,
                        roles_json,
                        user.status,
                        1 if user.email_verified else 0,
                        user.created_at,
                        user.updated_at,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicateEmailError(f"Email {user.email!r} is already registered.") from exc
        return user

    async def create_initial_admin_user(self, user: UserRecord) -> UserRecord | None:
        roles_json = json.dumps(sorted(user.roles), ensure_ascii=False)
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO users (
                    user_id, email, display_name, password_hash,
                    roles_json, status, email_verified, created_at, updated_at
                )
                SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?
                WHERE NOT EXISTS (SELECT 1 FROM users)
                """,
                (
                    user.user_id,
                    user.email.strip().lower(),
                    user.display_name,
                    user.password_hash,
                    roles_json,
                    user.status,
                    1 if user.email_verified else 0,
                    user.created_at,
                    user.updated_at,
                ),
            )
        return user if cur.rowcount == 1 else None

    async def update_user(
        self,
        user_id: str,
        display_name: str,
        roles: frozenset[str],
        status: UserStatus,
        password_hash: str | None,
        updated_at: str,
    ) -> UserRecord | None:
        roles_json = json.dumps(sorted(roles), ensure_ascii=False)
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE users
                SET display_name = ?, roles_json = ?, status = ?, password_hash = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (display_name, roles_json, status, password_hash, updated_at, user_id),
            )
        if cursor.rowcount != 1:
            return None
        return await self.get_user_by_id(user_id)

    async def mark_email_verified(self, user_id: str) -> bool:
        import sqlite3  # lazy: D1 Workers never load sqlite3

        try:
            with self._conn:
                cursor = self._conn.execute(
                    "UPDATE users SET email_verified = 1 WHERE user_id = ?",
                    (user_id,),
                )
        except sqlite3.OperationalError as exc:
            if "no such column" in str(exc):
                return False
            raise
        return cursor.rowcount == 1

    async def list_users(self, limit: int) -> list[UserRecord]:
        rows = self._conn.execute(
            "SELECT * FROM users ORDER BY created_at DESC LIMIT ?",
            (max(1, min(limit, 200)),),
        ).fetchall()
        return [_row_to_user(dict(row)) for row in rows]

    async def create_token(self, token: UserTokenRecord) -> UserTokenRecord:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO user_tokens (
                    token_id, user_id, name, token_kind, token_prefix, token_hash,
                    expires_at, last_used_at, revoked_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    token.token_id,
                    token.user_id,
                    token.name,
                    token.token_kind,
                    token.token_prefix,
                    token.token_hash,
                    token.expires_at,
                    token.last_used_at,
                    token.revoked_at,
                    token.created_at,
                ),
            )
        return token

    async def get_token_and_user_by_hash(
        self, token_hash: str
    ) -> tuple[UserTokenRecord, UserRecord] | None:
        row = self._conn.execute(
            """
            SELECT
                t.token_id AS t_token_id,
                t.user_id AS t_user_id,
                t.name AS t_name,
                t.token_kind AS t_token_kind,
                t.token_prefix AS t_token_prefix,
                t.token_hash AS t_token_hash,
                t.expires_at AS t_expires_at,
                t.last_used_at AS t_last_used_at,
                t.revoked_at AS t_revoked_at,
                t.created_at AS t_created_at,
                u.user_id AS u_user_id,
                u.email AS u_email,
                u.display_name AS u_display_name,
                u.password_hash AS u_password_hash,
                u.roles_json AS u_roles_json,
                u.status AS u_status,
                u.email_verified AS u_email_verified,
                u.created_at AS u_created_at,
                u.updated_at AS u_updated_at
            FROM user_tokens t
            JOIN users u ON u.user_id = t.user_id
            WHERE t.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if row is None:
            return None
        raw = dict(row)
        tok = _row_to_token(
            {k[2:]: v for k, v in raw.items() if k.startswith("t_")}
        )
        usr = _row_to_user(
            {k[2:]: v for k, v in raw.items() if k.startswith("u_")}
        )
        return tok, usr

    async def touch_token_last_used(self, token_id: str, used_at: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE user_tokens SET last_used_at = ? WHERE token_id = ?",
                (used_at, token_id),
            )

    async def list_tokens_for_user(
        self, user_id: str, include_revoked: bool
    ) -> list[UserTokenRecord]:
        if include_revoked:
            rows = self._conn.execute(
                "SELECT * FROM user_tokens WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM user_tokens
                WHERE user_id = ? AND revoked_at IS NULL
                ORDER BY created_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [_row_to_token(dict(row)) for row in rows]

    async def revoke_token(
        self, token_id: str, owner_user_id: str | None, revoked_at: str
    ) -> bool:
        with self._conn:
            if owner_user_id is None:
                cursor = self._conn.execute(
                    "UPDATE user_tokens SET revoked_at = ? WHERE token_id = ? AND revoked_at IS NULL",
                    (revoked_at, token_id),
                )
            else:
                cursor = self._conn.execute(
                    """
                    UPDATE user_tokens SET revoked_at = ?
                    WHERE token_id = ? AND user_id = ? AND revoked_at IS NULL
                    """,
                    (revoked_at, token_id, owner_user_id),
                )
        return cursor.rowcount == 1

    async def revoke_tokens_for_user(
        self, user_id: str, token_kind: TokenKind | None, revoked_at: str
    ) -> int:
        with self._conn:
            if token_kind is None:
                cursor = self._conn.execute(
                    "UPDATE user_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                    (revoked_at, user_id),
                )
            else:
                cursor = self._conn.execute(
                    """
                    UPDATE user_tokens SET revoked_at = ?
                    WHERE user_id = ? AND token_kind = ? AND revoked_at IS NULL
                    """,
                    (revoked_at, user_id, token_kind),
                )
        return int(cursor.rowcount)

    async def purge_expired_tokens(self, now_iso: str) -> int:
        with self._conn:
            cursor = self._conn.execute(
                """
                DELETE FROM user_tokens
                WHERE (expires_at IS NOT NULL AND expires_at <= ?)
                   OR (revoked_at IS NOT NULL AND revoked_at <= ?)
                """,
                (now_iso, now_iso),
            )
        return int(cursor.rowcount)

    async def create_oauth_client(self, client: OAuthClientRecord) -> OAuthClientRecord:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO oauth_clients (
                    client_id, owner_user_id, client_name,
                    client_secret_prefix, client_secret_hash, redirect_uris_text,
                    revoked_at, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    client.client_id,
                    client.owner_user_id,
                    client.client_name,
                    client.client_secret_prefix,
                    client.client_secret_hash,
                    client.redirect_uris_text,
                    client.revoked_at,
                    client.created_at,
                ),
            )
        return client

    async def get_oauth_client(self, client_id: str) -> OAuthClientRecord | None:
        row = self._conn.execute(
            "SELECT * FROM oauth_clients WHERE client_id = ?",
            (client_id,),
        ).fetchone()
        return _row_to_oauth_client(dict(row)) if row is not None else None

    async def list_oauth_clients_for_user(
        self, owner_user_id: str, include_revoked: bool
    ) -> list[OAuthClientRecord]:
        if include_revoked:
            rows = self._conn.execute(
                "SELECT * FROM oauth_clients WHERE owner_user_id = ? ORDER BY created_at DESC",
                (owner_user_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM oauth_clients
                WHERE owner_user_id = ? AND revoked_at IS NULL
                ORDER BY created_at DESC
                """,
                (owner_user_id,),
            ).fetchall()
        return [_row_to_oauth_client(dict(row)) for row in rows]

    async def revoke_oauth_client(
        self, client_id: str, owner_user_id: str | None, revoked_at: str
    ) -> bool:
        with self._conn:
            if owner_user_id is None:
                cursor = self._conn.execute(
                    "UPDATE oauth_clients SET revoked_at = ? WHERE client_id = ? AND revoked_at IS NULL",
                    (revoked_at, client_id),
                )
            else:
                cursor = self._conn.execute(
                    """
                    UPDATE oauth_clients SET revoked_at = ?
                    WHERE client_id = ? AND owner_user_id = ? AND revoked_at IS NULL
                    """,
                    (revoked_at, client_id, owner_user_id),
                )
        return cursor.rowcount == 1

    async def create_oauth_code(self, code: OAuthCodeRecord) -> OAuthCodeRecord:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO oauth_codes (
                    code_hash, client_id, user_id, redirect_uri, scope,
                    code_challenge, code_challenge_method, expires_at, used_at, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    code.code_hash,
                    code.client_id,
                    code.user_id,
                    code.redirect_uri,
                    code.scope,
                    code.code_challenge,
                    code.code_challenge_method,
                    code.expires_at,
                    code.used_at,
                    code.created_at,
                ),
            )
        return code

    async def consume_oauth_code(self, code_hash: str, now_iso: str) -> OAuthCodeRecord | None:
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE oauth_codes
                SET used_at = ?
                WHERE code_hash = ? AND used_at IS NULL AND expires_at > ?
                """,
                (now_iso, code_hash, now_iso),
            )
            if cursor.rowcount != 1:
                return None
            row = self._conn.execute(
                "SELECT * FROM oauth_codes WHERE code_hash = ?",
                (code_hash,),
            ).fetchone()
        return _row_to_oauth_code(dict(row)) if row is not None else None


class D1UserStore:
    """Cloudflare D1 UserStore for unified users and personal MCP tokens."""

    def __init__(self, db: Any) -> None:
        self._db = db
        self._oauth_schema_ensured = False

    async def _ensure_oauth_schema(self) -> None:
        if self._oauth_schema_ensured:
            return
        await ensure_d1_oauth_schema(self._db)
        self._oauth_schema_ensured = True

    async def count_users(self) -> int:
        row = _to_py(await self._db.prepare("SELECT COUNT(*) AS cnt FROM users").first())
        return int(row["cnt"]) if isinstance(row, dict) else 0

    async def get_user_by_id(self, user_id: str) -> UserRecord | None:
        row = _to_py(
            await self._db.prepare("SELECT * FROM users WHERE user_id = ?").bind(user_id).first()
        )
        return _row_to_user(row) if isinstance(row, dict) else None

    async def get_user_by_email(self, email: str) -> UserRecord | None:
        row = _to_py(
            await self._db.prepare("SELECT * FROM users WHERE email = ?")
            .bind(email.strip().lower())
            .first()
        )
        return _row_to_user(row) if isinstance(row, dict) else None

    async def create_user(self, user: UserRecord) -> UserRecord:
        roles_json = json.dumps(sorted(user.roles), ensure_ascii=False)
        try:
            await self._db.prepare(
                """
                INSERT INTO users (
                    user_id, email, display_name, password_hash,
                    roles_json, status, email_verified, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            ).bind(
                user.user_id,
                user.email.strip().lower(),
                user.display_name,
                user.password_hash,
                roles_json,
                user.status,
                1 if user.email_verified else 0,
                user.created_at,
                user.updated_at,
            ).run()
        except Exception as exc:  # noqa: BLE001
            if "UNIQUE" in str(exc) or "PRIMARY KEY" in str(exc):
                raise DuplicateEmailError(f"Email {user.email!r} is already registered.") from exc
            raise
        return user

    async def create_initial_admin_user(self, user: UserRecord) -> UserRecord | None:
        roles_json = json.dumps(sorted(user.roles), ensure_ascii=False)
        result = (
            await self._db.prepare(
                """
                INSERT INTO users (
                    user_id, email, display_name, password_hash,
                    roles_json, status, email_verified, created_at, updated_at
                )
                SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?
                WHERE NOT EXISTS (SELECT 1 FROM users)
                """
            )
            .bind(
                user.user_id,
                user.email.strip().lower(),
                user.display_name,
                user.password_hash,
                roles_json,
                user.status,
                1 if user.email_verified else 0,
                user.created_at,
                user.updated_at,
            )
            .run()
        )
        meta = _to_py(getattr(result, "meta", None))
        changes = int(meta.get("changes", 0)) if isinstance(meta, dict) else 0
        return user if changes == 1 else None

    async def update_user(
        self,
        user_id: str,
        display_name: str,
        roles: frozenset[str],
        status: UserStatus,
        password_hash: str | None,
        updated_at: str,
    ) -> UserRecord | None:
        roles_json = json.dumps(sorted(roles), ensure_ascii=False)
        res = await self._db.prepare(
            """
            UPDATE users
            SET display_name = ?, roles_json = ?, status = ?, password_hash = ?, updated_at = ?
            WHERE user_id = ?
            """
        ).bind(display_name, roles_json, status, password_hash, updated_at, user_id).run()
        if _extract_changes(res) != 1:
            return None
        return await self.get_user_by_id(user_id)

    async def mark_email_verified(self, user_id: str) -> bool:
        try:
            res = await self._db.prepare(
                "UPDATE users SET email_verified = 1 WHERE user_id = ?"
            ).bind(user_id).run()
        except Exception as exc:  # noqa: BLE001
            if "no such column" in str(exc):
                return False
            raise
        return _extract_changes(res) == 1

    async def list_users(self, limit: int) -> list[UserRecord]:
        rows = _extract_rows(
            await self._db.prepare("SELECT * FROM users ORDER BY created_at DESC LIMIT ?")
            .bind(max(1, min(limit, 200)))
            .all()
        )
        return [_row_to_user(row) for row in rows]

    async def create_token(self, token: UserTokenRecord) -> UserTokenRecord:
        await self._db.prepare(
            """
            INSERT INTO user_tokens (
                token_id, user_id, name, token_kind, token_prefix, token_hash,
                expires_at, last_used_at, revoked_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            token.token_id,
            token.user_id,
            token.name,
            token.token_kind,
            token.token_prefix,
            token.token_hash,
            token.expires_at,
            token.last_used_at,
            token.revoked_at,
            token.created_at,
        ).run()
        return token

    async def get_token_and_user_by_hash(
        self, token_hash: str
    ) -> tuple[UserTokenRecord, UserRecord] | None:
        row = _to_py(
            await self._db.prepare(
                """
                SELECT
                    t.token_id AS t_token_id,
                    t.user_id AS t_user_id,
                    t.name AS t_name,
                    t.token_kind AS t_token_kind,
                    t.token_prefix AS t_token_prefix,
                    t.token_hash AS t_token_hash,
                    t.expires_at AS t_expires_at,
                    t.last_used_at AS t_last_used_at,
                    t.revoked_at AS t_revoked_at,
                    t.created_at AS t_created_at,
                    u.user_id AS u_user_id,
                    u.email AS u_email,
                    u.display_name AS u_display_name,
                    u.password_hash AS u_password_hash,
                    u.roles_json AS u_roles_json,
                    u.status AS u_status,
                    u.email_verified AS u_email_verified,
                    u.created_at AS u_created_at,
                    u.updated_at AS u_updated_at
                FROM user_tokens t
                JOIN users u ON u.user_id = t.user_id
                WHERE t.token_hash = ?
                """
            )
            .bind(token_hash)
            .first()
        )
        if not isinstance(row, dict):
            return None
        tok = _row_to_token(
            {k[2:]: v for k, v in row.items() if k.startswith("t_")}
        )
        usr = _row_to_user(
            {k[2:]: v for k, v in row.items() if k.startswith("u_")}
        )
        return tok, usr

    async def touch_token_last_used(self, token_id: str, used_at: str) -> None:
        await self._db.prepare("UPDATE user_tokens SET last_used_at = ? WHERE token_id = ?").bind(
            used_at, token_id
        ).run()

    async def list_tokens_for_user(
        self, user_id: str, include_revoked: bool
    ) -> list[UserTokenRecord]:
        if include_revoked:
            rows = _extract_rows(
                await self._db.prepare(
                    "SELECT * FROM user_tokens WHERE user_id = ? ORDER BY created_at DESC"
                )
                .bind(user_id)
                .all()
            )
        else:
            rows = _extract_rows(
                await self._db.prepare(
                    """
                    SELECT * FROM user_tokens
                    WHERE user_id = ? AND revoked_at IS NULL
                    ORDER BY created_at DESC
                    """
                )
                .bind(user_id)
                .all()
            )
        return [_row_to_token(row) for row in rows]

    async def revoke_token(
        self, token_id: str, owner_user_id: str | None, revoked_at: str
    ) -> bool:
        if owner_user_id is None:
            res = await self._db.prepare(
                "UPDATE user_tokens SET revoked_at = ? WHERE token_id = ? AND revoked_at IS NULL"
            ).bind(revoked_at, token_id).run()
        else:
            res = await self._db.prepare(
                """
                UPDATE user_tokens SET revoked_at = ?
                WHERE token_id = ? AND user_id = ? AND revoked_at IS NULL
                """
            ).bind(revoked_at, token_id, owner_user_id).run()
        return _extract_changes(res) == 1

    async def revoke_tokens_for_user(
        self, user_id: str, token_kind: TokenKind | None, revoked_at: str
    ) -> int:
        if token_kind is None:
            res = await self._db.prepare(
                "UPDATE user_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL"
            ).bind(revoked_at, user_id).run()
        else:
            res = await self._db.prepare(
                """
                UPDATE user_tokens SET revoked_at = ?
                WHERE user_id = ? AND token_kind = ? AND revoked_at IS NULL
                """
            ).bind(revoked_at, user_id, token_kind).run()
        return _extract_changes(res)

    async def purge_expired_tokens(self, now_iso: str) -> int:
        res = await self._db.prepare(
            """
            DELETE FROM user_tokens
            WHERE (expires_at IS NOT NULL AND expires_at <= ?)
               OR (revoked_at IS NOT NULL AND revoked_at <= ?)
            """
        ).bind(now_iso, now_iso).run()
        return _extract_changes(res)

    async def create_oauth_client(self, client: OAuthClientRecord) -> OAuthClientRecord:
        await self._ensure_oauth_schema()
        await self._db.prepare(
            """
            INSERT INTO oauth_clients (
                client_id, owner_user_id, client_name,
                client_secret_prefix, client_secret_hash, redirect_uris_text,
                revoked_at, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            client.client_id,
            client.owner_user_id,
            client.client_name,
            client.client_secret_prefix,
            client.client_secret_hash,
            client.redirect_uris_text,
            client.revoked_at,
            client.created_at,
        ).run()
        return client

    async def get_oauth_client(self, client_id: str) -> OAuthClientRecord | None:
        await self._ensure_oauth_schema()
        row = _to_py(
            await self._db.prepare("SELECT * FROM oauth_clients WHERE client_id = ?")
            .bind(client_id)
            .first()
        )
        return _row_to_oauth_client(row) if isinstance(row, dict) else None

    async def list_oauth_clients_for_user(
        self, owner_user_id: str, include_revoked: bool
    ) -> list[OAuthClientRecord]:
        await self._ensure_oauth_schema()
        if include_revoked:
            rows = _extract_rows(
                await self._db.prepare(
                    "SELECT * FROM oauth_clients WHERE owner_user_id = ? ORDER BY created_at DESC"
                )
                .bind(owner_user_id)
                .all()
            )
        else:
            rows = _extract_rows(
                await self._db.prepare(
                    """
                    SELECT * FROM oauth_clients
                    WHERE owner_user_id = ? AND revoked_at IS NULL
                    ORDER BY created_at DESC
                    """
                )
                .bind(owner_user_id)
                .all()
            )
        return [_row_to_oauth_client(row) for row in rows]

    async def revoke_oauth_client(
        self, client_id: str, owner_user_id: str | None, revoked_at: str
    ) -> bool:
        await self._ensure_oauth_schema()
        if owner_user_id is None:
            res = await self._db.prepare(
                "UPDATE oauth_clients SET revoked_at = ? WHERE client_id = ? AND revoked_at IS NULL"
            ).bind(revoked_at, client_id).run()
        else:
            res = await self._db.prepare(
                """
                UPDATE oauth_clients SET revoked_at = ?
                WHERE client_id = ? AND owner_user_id = ? AND revoked_at IS NULL
                """
            ).bind(revoked_at, client_id, owner_user_id).run()
        return _extract_changes(res) == 1

    async def create_oauth_code(self, code: OAuthCodeRecord) -> OAuthCodeRecord:
        await self._ensure_oauth_schema()
        await self._db.prepare(
            """
            INSERT INTO oauth_codes (
                code_hash, client_id, user_id, redirect_uri, scope,
                code_challenge, code_challenge_method, expires_at, used_at, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
            code.code_hash,
            code.client_id,
            code.user_id,
            code.redirect_uri,
            code.scope,
            code.code_challenge,
            code.code_challenge_method,
            code.expires_at,
            code.used_at,
            code.created_at,
        ).run()
        return code

    async def consume_oauth_code(self, code_hash: str, now_iso: str) -> OAuthCodeRecord | None:
        await self._ensure_oauth_schema()
        res = await self._db.prepare(
            """
            UPDATE oauth_codes
            SET used_at = ?
            WHERE code_hash = ? AND used_at IS NULL AND expires_at > ?
            """
        ).bind(now_iso, code_hash, now_iso).run()
        if _extract_changes(res) != 1:
            return None
        row = _to_py(
            await self._db.prepare("SELECT * FROM oauth_codes WHERE code_hash = ?")
            .bind(code_hash)
            .first()
        )
        return _row_to_oauth_code(row) if isinstance(row, dict) else None
