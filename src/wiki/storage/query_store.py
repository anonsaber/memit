"""Read-side query adapters for search, graph traversal, and maintenance scans.

# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Protocol

from wiki.storage.base import StoredPageState
from wiki.storage.d1_store import _extract_rows


class QueryStore(Protocol):
    """Replaceable read-side repository listing active pages and graph relations."""

    async def list_active_pages(self) -> list[StoredPageState]:
        """Return all non-deleted pages with their latest 46-field payloads."""
        ...


class SqliteQueryStore:
    """SQLite QueryStore sharing the SqliteWikiStorage connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    async def list_active_pages(self) -> list[StoredPageState]:
        """Load all non-deleted pages and their latest revision payloads from SQLite."""
        rows = self._conn.execute(
            """
            SELECT p.*, r.payload_json
            FROM pages p
            JOIN page_revisions r
              ON r.page_id = p.page_id AND r.revision = p.current_revision
            WHERE p.deleted_at IS NULL
            ORDER BY p.updated_at DESC
            """
        ).fetchall()
        results: list[StoredPageState] = []
        for row in rows:
            retired_rows = self._conn.execute(
                "SELECT block_id FROM retired_block_ids WHERE page_id = ?",
                (row["page_id"],),
            ).fetchall()
            results.append(
                StoredPageState(
                    page_id=str(row["page_id"]),
                    current_revision=int(row["current_revision"]),
                    title=str(row["title"]),
                    page_kind=str(row["page_kind"]),
                    policy_ref=str(row["policy_ref"]),
                    read_restricted=bool(row["read_restricted"]),
                    locked_by=row["locked_by"],
                    locked_at=row["locked_at"],
                    deleted_at=row["deleted_at"],
                    created_at=str(row["created_at"]),
                    updated_at=str(row["updated_at"]),
                    latest_payload=json.loads(str(row["payload_json"])),
                    retired_block_ids=frozenset(str(r["block_id"]) for r in retired_rows),
                )
            )
        return results


class D1QueryStore:
    """Cloudflare D1 QueryStore listing active pages with latest payloads."""

    def __init__(self, db: Any) -> None:
        self._db = db

    async def list_active_pages(self) -> list[StoredPageState]:
        """Load all non-deleted pages and latest revision payloads from D1."""
        rows = _extract_rows(
            await self._db.prepare(
                """
                SELECT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                WHERE p.deleted_at IS NULL
                ORDER BY p.updated_at DESC
                """
            ).all()
        )
        results: list[StoredPageState] = []
        for row in rows:
            retired_rows = _extract_rows(
                await self._db.prepare(
                    "SELECT block_id FROM retired_block_ids WHERE page_id = ?"
                )
                .bind(str(row["page_id"]))
                .all()
            )
            results.append(
                StoredPageState(
                    page_id=str(row["page_id"]),
                    current_revision=int(row["current_revision"]),
                    title=str(row["title"]),
                    page_kind=str(row["page_kind"]),
                    policy_ref=str(row["policy_ref"]),
                    read_restricted=bool(row["read_restricted"]),
                    locked_by=row.get("locked_by"),
                    locked_at=row.get("locked_at"),
                    deleted_at=row.get("deleted_at"),
                    created_at=str(row["created_at"]),
                    updated_at=str(row["updated_at"]),
                    latest_payload=json.loads(str(row["payload_json"])),
                    retired_block_ids=frozenset(str(r["block_id"]) for r in retired_rows),
                )
            )
        return results
