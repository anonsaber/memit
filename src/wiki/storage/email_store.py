"""Email queue, original asset registry, and idempotency storage adapters (SQLite & D1).

# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:  # sqlite3 loads only for local/SQLite paths, not D1 Workers.
    import sqlite3

from wiki.storage.d1_store import _extract_changes, _extract_rows, _to_py

PendingStatus = Literal["pending", "claimed", "submitted", "cleared"]


@dataclass(frozen=True)
class StoredAsset:
    """Immutable original email or attachment metadata persisted in SQL."""

    asset_id: str
    sha256: str
    blob_key: str
    media_type: str
    filename: str
    size_bytes: int
    source_email_id: str | None
    created_at: str


@dataclass(frozen=True)
class PendingEmailRecord:
    """Pending email record preserving original metadata and processing state."""

    email_id: str
    message_id: str
    sender: str
    recipient: str
    subject: str
    received_at: str
    raw_asset_id: str
    text_body: str
    attachments: tuple[dict[str, Any], ...]
    status: PendingStatus
    claimed_by: str | None
    claimed_at: str | None
    submitted_page_id: str | None
    submitted_revision: int | None
    idempotency_key: str | None
    cleared_at: str | None


@dataclass(frozen=True)
class IdempotencyRecord:
    """Saved formal version recorded against a client submission idempotency key."""

    idempotency_key: str
    page_id: str
    revision: int
    actor_id: str
    created_at: str


class EmailAssetStore(Protocol):
    """Replaceable async repository for original assets, pending emails, and idempotency."""

    async def save_asset(self, asset: StoredAsset) -> StoredAsset:
        """Idempotently persist asset metadata by sha256/asset_id."""
        ...

    async def get_asset(self, asset_id: str) -> StoredAsset | None:
        """Fetch asset metadata by asset_id."""
        ...

    async def save_pending_email(self, record: PendingEmailRecord) -> PendingEmailRecord:
        """Idempotently insert a pending email by message_id."""
        ...

    async def get_pending_email(self, email_id: str) -> PendingEmailRecord | None:
        """Fetch a pending email by email_id."""
        ...

    async def list_pending_emails(self, include_cleared: bool) -> list[PendingEmailRecord]:
        """List pending emails ordered by received_at ascending."""
        ...

    async def claim_pending_email(
        self, email_id: str, actor_id: str, claimed_at: str
    ) -> PendingEmailRecord | None:
        """Atomically claim a pending email for actor_id (idempotent for same actor)."""
        ...

    async def mark_pending_submitted(
        self,
        email_id: str,
        page_id: str,
        revision: int,
        idempotency_key: str,
    ) -> None:
        """Link a pending email to the saved formal version."""
        ...

    async def mark_pending_cleared(self, email_id: str, cleared_at: str) -> None:
        """Mark a submitted pending email cleared and purge transient pending text."""
        ...

    async def get_idempotency_record(self, idempotency_key: str) -> IdempotencyRecord | None:
        """Look up a previously completed submission by idempotency_key."""
        ...

    async def record_idempotency(self, record: IdempotencyRecord) -> None:
        """Record a completed submission idempotency key."""
        ...


def _row_to_asset(row: dict[str, Any]) -> StoredAsset:
    return StoredAsset(
        asset_id=str(row["asset_id"]),
        sha256=str(row["sha256"]),
        blob_key=str(row["blob_key"]),
        media_type=str(row["media_type"]),
        filename=str(row["filename"]),
        size_bytes=int(row["size_bytes"]),
        source_email_id=row.get("source_email_id"),
        created_at=str(row["created_at"]),
    )


def _row_to_pending(row: dict[str, Any]) -> PendingEmailRecord:
    return PendingEmailRecord(
        email_id=str(row["email_id"]),
        message_id=str(row["message_id"]),
        sender=str(row["sender"]),
        recipient=str(row["recipient"]),
        subject=str(row["subject"]),
        received_at=str(row["received_at"]),
        raw_asset_id=str(row["raw_asset_id"]),
        text_body=str(row["text_body"]),
        attachments=tuple(json.loads(str(row["attachments_json"]))),
        status=row["status"],
        claimed_by=row.get("claimed_by"),
        claimed_at=row.get("claimed_at"),
        submitted_page_id=row.get("submitted_page_id"),
        submitted_revision=(
            int(row["submitted_revision"]) if row.get("submitted_revision") is not None else None
        ),
        idempotency_key=row.get("idempotency_key"),
        cleared_at=row.get("cleared_at"),
    )


class SqliteEmailAssetStore:
    """SQLite EmailAssetStore sharing the SqliteWikiStorage connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    async def save_asset(self, asset: StoredAsset) -> StoredAsset:
        """Insert asset metadata idempotently by sha256."""
        import sqlite3  # lazy: D1 Workers never load sqlite3

        existing = self._conn.execute(
            "SELECT * FROM assets WHERE sha256 = ? OR asset_id = ?",
            (asset.sha256, asset.asset_id),
        ).fetchone()
        if existing is not None:
            return _row_to_asset(dict(existing))
        try:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO assets (
                        asset_id, sha256, blob_key, media_type, filename,
                        size_bytes, source_email_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asset.asset_id,
                        asset.sha256,
                        asset.blob_key,
                        asset.media_type,
                        asset.filename,
                        asset.size_bytes,
                        asset.source_email_id,
                        asset.created_at,
                    ),
                )
        except sqlite3.IntegrityError:
            existing = self._conn.execute(
                "SELECT * FROM assets WHERE sha256 = ? OR asset_id = ?",
                (asset.sha256, asset.asset_id),
            ).fetchone()
            if existing is not None:
                return _row_to_asset(dict(existing))
            raise
        return asset

    async def get_asset(self, asset_id: str) -> StoredAsset | None:
        """Fetch asset metadata by ID."""
        row = self._conn.execute("SELECT * FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
        return _row_to_asset(dict(row)) if row is not None else None

    async def save_pending_email(self, record: PendingEmailRecord) -> PendingEmailRecord:
        """Idempotently store a pending email keyed by Message-ID."""
        import sqlite3  # lazy: D1 Workers never load sqlite3

        existing = self._conn.execute(
            "SELECT * FROM pending_emails WHERE message_id = ?",
            (record.message_id,),
        ).fetchone()
        if existing is not None:
            return _row_to_pending(dict(existing))
        try:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO pending_emails (
                        email_id, message_id, sender, recipient, subject, received_at,
                        raw_asset_id, text_body, attachments_json, status,
                        claimed_by, claimed_at, submitted_page_id, submitted_revision,
                        idempotency_key, cleared_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.email_id,
                        record.message_id,
                        record.sender,
                        record.recipient,
                        record.subject,
                        record.received_at,
                        record.raw_asset_id,
                        record.text_body,
                        json.dumps(list(record.attachments), ensure_ascii=False),
                        record.status,
                        record.claimed_by,
                        record.claimed_at,
                        record.submitted_page_id,
                        record.submitted_revision,
                        record.idempotency_key,
                        record.cleared_at,
                    ),
                )
        except sqlite3.IntegrityError:
            existing = self._conn.execute(
                "SELECT * FROM pending_emails WHERE message_id = ?",
                (record.message_id,),
            ).fetchone()
            if existing is not None:
                return _row_to_pending(dict(existing))
            raise
        return record

    async def get_pending_email(self, email_id: str) -> PendingEmailRecord | None:
        """Fetch a pending email by email_id."""
        row = self._conn.execute(
            "SELECT * FROM pending_emails WHERE email_id = ?", (email_id,)
        ).fetchone()
        return _row_to_pending(dict(row)) if row is not None else None

    async def list_pending_emails(self, include_cleared: bool) -> list[PendingEmailRecord]:
        """List pending emails ordered chronologically."""
        if include_cleared:
            rows = self._conn.execute(
                "SELECT * FROM pending_emails ORDER BY received_at ASC"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM pending_emails WHERE status != 'cleared' ORDER BY received_at ASC"
            ).fetchall()
        return [_row_to_pending(dict(row)) for row in rows]

    async def claim_pending_email(
        self, email_id: str, actor_id: str, claimed_at: str
    ) -> PendingEmailRecord | None:
        """Claim a pending email if unclaimed or already claimed by the same actor."""
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE pending_emails
                SET status = 'claimed', claimed_by = ?, claimed_at = ?
                WHERE email_id = ?
                  AND status IN ('pending', 'claimed')
                  AND (claimed_by IS NULL OR claimed_by = ?)
                """,
                (actor_id, claimed_at, email_id, actor_id),
            )
        if cursor.rowcount != 1:
            return None
        return await self.get_pending_email(email_id)

    async def mark_pending_submitted(
        self,
        email_id: str,
        page_id: str,
        revision: int,
        idempotency_key: str,
    ) -> None:
        """Associate a pending email with the formal version saved from it."""
        with self._conn:
            self._conn.execute(
                """
                UPDATE pending_emails
                SET status = 'submitted',
                    submitted_page_id = ?,
                    submitted_revision = ?,
                    idempotency_key = ?
                WHERE email_id = ? AND status != 'cleared'
                """,
                (page_id, revision, idempotency_key, email_id),
            )

    async def mark_pending_cleared(self, email_id: str, cleared_at: str) -> None:
        """Mark pending email cleared and purge transient queue body while keeping assets."""
        with self._conn:
            self._conn.execute(
                """
                UPDATE pending_emails
                SET status = 'cleared', text_body = '', cleared_at = ?
                WHERE email_id = ?
                """,
                (cleared_at, email_id),
            )

    async def get_idempotency_record(self, idempotency_key: str) -> IdempotencyRecord | None:
        """Fetch an idempotency record by key."""
        row = self._conn.execute(
            "SELECT * FROM submission_idempotency WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if row is None:
            return None
        return IdempotencyRecord(
            idempotency_key=str(row["idempotency_key"]),
            page_id=str(row["page_id"]),
            revision=int(row["revision"]),
            actor_id=str(row["actor_id"]),
            created_at=str(row["created_at"]),
        )

    async def record_idempotency(self, record: IdempotencyRecord) -> None:
        """Insert an idempotency key mapping."""
        with self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO submission_idempotency (
                    idempotency_key, page_id, revision, actor_id, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    record.idempotency_key,
                    record.page_id,
                    record.revision,
                    record.actor_id,
                    record.created_at,
                ),
            )


class D1EmailAssetStore:
    """Cloudflare D1 EmailAssetStore using prepared statements."""

    def __init__(self, db: Any) -> None:
        self._db = db

    async def save_asset(self, asset: StoredAsset) -> StoredAsset:
        """Insert asset metadata idempotently by sha256 in D1."""
        existing = _to_py(
            await self._db.prepare("SELECT * FROM assets WHERE sha256 = ? OR asset_id = ?")
            .bind(asset.sha256, asset.asset_id)
            .first()
        )
        if existing:
            return _row_to_asset(existing)
        try:
            await self._db.prepare(
                """
                INSERT INTO assets (
                    asset_id, sha256, blob_key, media_type, filename,
                    size_bytes, source_email_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """
            ).bind(
                asset.asset_id,
                asset.sha256,
                asset.blob_key,
                asset.media_type,
                asset.filename,
                asset.size_bytes,
                asset.source_email_id,
                asset.created_at,
            ).run()
        except Exception as exc:  # noqa: BLE001
            if "UNIQUE" in str(exc) or "PRIMARY KEY" in str(exc):
                existing = _to_py(
                    await self._db.prepare("SELECT * FROM assets WHERE sha256 = ? OR asset_id = ?")
                    .bind(asset.sha256, asset.asset_id)
                    .first()
                )
                if existing:
                    return _row_to_asset(existing)
            raise
        return asset

    async def get_asset(self, asset_id: str) -> StoredAsset | None:
        """Fetch asset metadata by ID from D1."""
        row = _to_py(
            await self._db.prepare("SELECT * FROM assets WHERE asset_id = ?").bind(asset_id).first()
        )
        return _row_to_asset(row) if row else None

    async def save_pending_email(self, record: PendingEmailRecord) -> PendingEmailRecord:
        """Idempotently store a pending email keyed by Message-ID in D1."""
        existing = _to_py(
            await self._db.prepare("SELECT * FROM pending_emails WHERE message_id = ?")
            .bind(record.message_id)
            .first()
        )
        if existing:
            return _row_to_pending(existing)
        try:
            await self._db.prepare(
                """
                INSERT INTO pending_emails (
                    email_id, message_id, sender, recipient, subject, received_at,
                    raw_asset_id, text_body, attachments_json, status,
                    claimed_by, claimed_at, submitted_page_id, submitted_revision,
                    idempotency_key, cleared_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            ).bind(
                record.email_id,
                record.message_id,
                record.sender,
                record.recipient,
                record.subject,
                record.received_at,
                record.raw_asset_id,
                record.text_body,
                json.dumps(list(record.attachments), ensure_ascii=False),
                record.status,
                record.claimed_by,
                record.claimed_at,
                record.submitted_page_id,
                record.submitted_revision,
                record.idempotency_key,
                record.cleared_at,
            ).run()
        except Exception as exc:  # noqa: BLE001
            if "UNIQUE" in str(exc) or "PRIMARY KEY" in str(exc):
                existing = _to_py(
                    await self._db.prepare("SELECT * FROM pending_emails WHERE message_id = ?")
                    .bind(record.message_id)
                    .first()
                )
                if existing:
                    return _row_to_pending(existing)
            raise
        return record

    async def get_pending_email(self, email_id: str) -> PendingEmailRecord | None:
        """Fetch a pending email by email_id from D1."""
        row = _to_py(
            await self._db.prepare("SELECT * FROM pending_emails WHERE email_id = ?")
            .bind(email_id)
            .first()
        )
        return _row_to_pending(row) if row else None

    async def list_pending_emails(self, include_cleared: bool) -> list[PendingEmailRecord]:
        """List pending emails from D1."""
        sql = (
            "SELECT * FROM pending_emails ORDER BY received_at ASC"
            if include_cleared
            else "SELECT * FROM pending_emails WHERE status != 'cleared' ORDER BY received_at ASC"
        )
        return [_row_to_pending(row) for row in _extract_rows(await self._db.prepare(sql).all())]

    async def claim_pending_email(
        self, email_id: str, actor_id: str, claimed_at: str
    ) -> PendingEmailRecord | None:
        """Atomically claim a pending email in D1."""
        res = await self._db.prepare(
            """
            UPDATE pending_emails
            SET status = 'claimed', claimed_by = ?, claimed_at = ?
            WHERE email_id = ?
              AND status IN ('pending', 'claimed')
              AND (claimed_by IS NULL OR claimed_by = ?)
            """
        ).bind(actor_id, claimed_at, email_id, actor_id).run()
        if _extract_changes(res) != 1:
            return None
        return await self.get_pending_email(email_id)

    async def mark_pending_submitted(
        self,
        email_id: str,
        page_id: str,
        revision: int,
        idempotency_key: str,
    ) -> None:
        """Record saved version reference on a pending email in D1."""
        await self._db.prepare(
            """
            UPDATE pending_emails
            SET status = 'submitted',
                submitted_page_id = ?,
                submitted_revision = ?,
                idempotency_key = ?
            WHERE email_id = ? AND status != 'cleared'
            """
        ).bind(page_id, revision, idempotency_key, email_id).run()

    async def mark_pending_cleared(self, email_id: str, cleared_at: str) -> None:
        """Clear pending queue entry in D1 while preserving immutable assets."""
        await self._db.prepare(
            "UPDATE pending_emails SET status = 'cleared', text_body = '', cleared_at = ? WHERE email_id = ?"
        ).bind(cleared_at, email_id).run()

    async def get_idempotency_record(self, idempotency_key: str) -> IdempotencyRecord | None:
        """Look up idempotency record in D1."""
        row = _to_py(
            await self._db.prepare(
                "SELECT * FROM submission_idempotency WHERE idempotency_key = ?"
            )
            .bind(idempotency_key)
            .first()
        )
        if not row:
            return None
        return IdempotencyRecord(
            idempotency_key=str(row["idempotency_key"]),
            page_id=str(row["page_id"]),
            revision=int(row["revision"]),
            actor_id=str(row["actor_id"]),
            created_at=str(row["created_at"]),
        )

    async def record_idempotency(self, record: IdempotencyRecord) -> None:
        """Insert idempotency record in D1."""
        await self._db.prepare(
            """
            INSERT OR IGNORE INTO submission_idempotency (
                idempotency_key, page_id, revision, actor_id, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """
        ).bind(
            record.idempotency_key,
            record.page_id,
            record.revision,
            record.actor_id,
            record.created_at,
        ).run()
