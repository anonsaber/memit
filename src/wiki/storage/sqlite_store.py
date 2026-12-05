"""SQLite implementation of WikiStorage for local TDD integration tests.

# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from wiki.auth import AccessRule, deserialize_rule, serialize_rule
from wiki.contract import extract_all_relations, iter_all_blocks
from wiki.storage.base import ReviewLogEntry, StoredPageState, VersionConflictError, build_fts_row

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "migrations"

# Authorization rules change rarely but are read on nearly every request; a short
# in-process cache (same pattern as the JWKS cache) avoids a database round trip
# per call. Writes invalidate it, so a rule change is visible immediately.
RULES_CACHE_TTL_SECONDS = 60.0


def _retired_ids_from_csv(raw: Any) -> frozenset[str]:
    """Split a GROUP_CONCAT(block_id, CHAR(31)) value; NULL means no retired blocks."""
    if raw is None or raw == "":
        return frozenset()
    return frozenset(str(item) for item in str(raw).split("\x1f"))


def _state_from_page_row(row: sqlite3.Row, payload: dict[str, Any]) -> StoredPageState:
    """Build a StoredPageState from a pages row carrying a `retired_ids` column."""
    return StoredPageState(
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
        latest_payload=payload,
        retired_block_ids=_retired_ids_from_csv(row["retired_ids"]),
    )


class SqliteWikiStorage:
    """ACID SQLite storage adapter sharing the exact D1 migration schema."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._rules_cache: tuple[AccessRule, ...] | None = None
        self._rules_cache_expires_at: float = 0.0

    @property
    def connection(self) -> sqlite3.Connection:
        """Expose underlying SQLite connection for co-located repository modules."""
        return self._conn

    @classmethod
    def in_memory(cls) -> SqliteWikiStorage:
        """Create a fresh in-memory SQLite database initialized with all migrations."""
        conn = sqlite3.connect(":memory:")
        storage = cls(conn)
        storage.apply_migrations()
        return storage

    def apply_migrations(self) -> None:
        """Execute all repository SQL migrations in lexical order."""
        for migration_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
            self._conn.executescript(migration_file.read_text(encoding="utf-8"))

    async def get_page_state(self, page_id: str) -> StoredPageState | None:
        """Load page metadata, latest flat v1 JSON payload, and retired block IDs.

        One query: the revision payload is joined in and retired block IDs are
        aggregated with GROUP_CONCAT.
        """
        row = self._conn.execute(
            """
            SELECT p.*, r.payload_json,
                   GROUP_CONCAT(rb.block_id, CHAR(31)) AS retired_ids
            FROM pages p
            JOIN page_revisions r
              ON r.page_id = p.page_id AND r.revision = p.current_revision
            LEFT JOIN retired_block_ids rb ON rb.page_id = p.page_id
            WHERE p.page_id = ?
            GROUP BY p.page_id
            """,
            (page_id,),
        ).fetchone()
        if row is None:
            return None
        payload_json = row["payload_json"]
        if payload_json is None:
            raise RuntimeError(
                f"Data integrity error: missing revision {row['current_revision']} for {page_id!r}"
            )
        return _state_from_page_row(row, json.loads(str(payload_json)))

    async def get_revision(self, page_id: str, revision: int) -> dict[str, Any] | None:
        """Return a specific stored flat v1 revision payload."""
        row = self._conn.execute(
            "SELECT payload_json FROM page_revisions WHERE page_id = ? AND revision = ?",
            (page_id, revision),
        ).fetchone()
        if row is None:
            return None
        return json.loads(str(row["payload_json"]))

    async def list_revisions(self, page_id: str) -> list[dict[str, Any]]:
        """Return timeline revision summaries ordered ascending by revision."""
        rows = self._conn.execute(
            """
            SELECT page_id, revision, schema_version, recorded_at, actor_id,
                   policy_ref, change_note, update_reason, review_by, created_at
            FROM page_revisions
            WHERE page_id = ?
            ORDER BY revision ASC
            """,
            (page_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    async def get_page_creator(self, page_id: str) -> str | None:
        """Return the actor_id of a page's first revision (its creator), if any."""
        row = self._conn.execute(
            """
            SELECT actor_id FROM page_revisions
            WHERE page_id = ?
            ORDER BY revision ASC LIMIT 1
            """,
            (page_id,),
        ).fetchone()
        if row is None:
            return None
        return str(row["actor_id"])

    async def save_version(
        self,
        page: dict[str, Any],
        base_revision: int | None,
        read_restricted: bool,
        newly_retired_block_ids: frozenset[str],
        saved_at: str,
    ) -> StoredPageState:
        """Atomically save a formal version with optimistic concurrency protection."""
        page_id = str(page["page_id"])
        revision = int(page["revision"])
        payload_json = json.dumps(page, ensure_ascii=False, sort_keys=True)

        try:
            with self._conn:
                if base_revision is None:
                    try:
                        self._conn.execute(
                            """
                            INSERT INTO pages (
                                page_id, current_revision, title, page_kind, policy_ref,
                                read_restricted, locked_by, locked_at, deleted_at,
                                created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)
                            """,
                            (
                                page_id,
                                revision,
                                page["title"],
                                page["page_kind"],
                                page["policy_ref"],
                                1 if read_restricted else 0,
                                saved_at,
                                saved_at,
                            ),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise VersionConflictError(
                            f"Page {page_id!r} already exists; supply base_revision to update."
                        ) from exc
                else:
                    cursor = self._conn.execute(
                        """
                        UPDATE pages
                        SET current_revision = ?, title = ?, page_kind = ?, policy_ref = ?,
                            read_restricted = ?, updated_at = ?
                        WHERE page_id = ? AND current_revision = ? AND deleted_at IS NULL AND locked_by IS NULL
                        """,
                        (
                            revision,
                            page["title"],
                            page["page_kind"],
                            page["policy_ref"],
                            1 if read_restricted else 0,
                            saved_at,
                            page_id,
                            base_revision,
                        ),
                    )
                    if cursor.rowcount != 1:
                        raise VersionConflictError(
                            f"Concurrent modification detected for {page_id!r}: "
                            f"expected base_revision={base_revision}."
                        )

                self._conn.execute(
                    """
                    INSERT INTO page_revisions (
                        page_id, revision, schema_version, recorded_at, actor_id,
                        policy_ref, change_note, update_reason, review_by, payload_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        page_id,
                        revision,
                        int(page["schema_version"]),
                        page["recorded_at"],
                        page["actor_id"],
                        page["policy_ref"],
                        page["change_note"],
                        page["update_reason"],
                        page["review_by"],
                        payload_json,
                        saved_at,
                    ),
                )

                for blk in iter_all_blocks(page):
                    self._conn.execute(
                        """
                        INSERT INTO page_blocks (
                            page_id, revision, block_id, kind, position, block_json
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            page_id,
                            revision,
                            blk["id"],
                            blk["kind"],
                            int(blk["position"]),
                            json.dumps(blk, ensure_ascii=False, sort_keys=True),
                        ),
                    )

                for rel_type, target_page_id in extract_all_relations(page):
                    self._conn.execute(
                        """
                        INSERT INTO page_relations (
                            from_page_id, revision, relation_type, to_page_id
                        ) VALUES (?, ?, ?, ?)
                        """,
                        (page_id, revision, rel_type, target_page_id),
                    )

                for retired_id in sorted(newly_retired_block_ids):
                    self._conn.execute(
                        """
                        INSERT OR IGNORE INTO retired_block_ids (
                            page_id, block_id, removed_in_revision
                        ) VALUES (?, ?, ?)
                        """,
                        (page_id, retired_id, revision),
                    )

                self._conn.execute("DELETE FROM page_tags WHERE page_id = ?", (page_id,))
                for tag in page.get("tags", []):
                    self._conn.execute(
                        "INSERT OR IGNORE INTO page_tags (page_id, tag, updated_at) VALUES (?, ?, ?)",
                        (page_id, str(tag), saved_at),
                    )

                self._conn.execute("DELETE FROM page_sources WHERE page_id = ?", (page_id,))
                for src in page.get("sources", []):
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO page_sources (
                            page_id, source_id, source_kind, source_ref, source_locator, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            page_id,
                            str(src["id"]),
                            str(src["kind"]),
                            str(src["ref"]),
                            str(src["locator"]),
                            saved_at,
                        ),
                    )

                self._conn.execute("DELETE FROM pages_fts WHERE page_id = ?", (page_id,))
                self._conn.execute(
                    """
                    INSERT INTO pages_fts (
                        page_id, title, summary, purpose, aliases,
                        search_phrases, symptoms, error_messages, tags, body_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    build_fts_row(page),
                )
        except sqlite3.IntegrityError as exc:
            raise VersionConflictError(
                f"Version persistence conflict for {page_id!r} revision {revision}: {exc}"
            ) from exc

        # Re-read only the small pages row: the payload we just wrote is already
        # in memory, and the retired set is aggregated here, so no second read
        # of the revision JSON is needed.
        row = self._conn.execute(
            """
            SELECT p.*, GROUP_CONCAT(rb.block_id, CHAR(31)) AS retired_ids
            FROM pages p
            LEFT JOIN retired_block_ids rb ON rb.page_id = p.page_id
            WHERE p.page_id = ?
            GROUP BY p.page_id
            """,
            (page_id,),
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Failed to reload saved page {page_id!r}")
        return _state_from_page_row(row, page)

    async def set_lock(
        self,
        page_id: str,
        locked_by: str | None,
        locked_at: str | None,
    ) -> bool:
        """Set or clear the lock owner on an active page."""
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE pages
                SET locked_by = ?, locked_at = ?
                WHERE page_id = ? AND deleted_at IS NULL
                """,
                (locked_by, locked_at, page_id),
            )
        return cursor.rowcount == 1

    async def soft_delete(self, page_id: str, deleted_at: str) -> bool:
        """Soft-delete an active page while keeping timeline history intact."""
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE pages
                SET deleted_at = ?, updated_at = ?
                WHERE page_id = ? AND deleted_at IS NULL
                """,
                (deleted_at, deleted_at, page_id),
            )
            if cursor.rowcount == 1:
                self._conn.execute("DELETE FROM page_tags WHERE page_id = ?", (page_id,))
                self._conn.execute("DELETE FROM page_sources WHERE page_id = ?", (page_id,))
                self._conn.execute("DELETE FROM pages_fts WHERE page_id = ?", (page_id,))
        return cursor.rowcount == 1

    def _invalidate_rules_cache(self) -> None:
        """Drop the cached ruleset so the next read sees the latest rules."""
        self._rules_cache = None
        self._rules_cache_expires_at = 0.0

    async def list_access_rules(self) -> tuple[AccessRule, ...]:
        """Return all persisted authorization rules (cached 60s per process)."""
        now = time.monotonic()
        if self._rules_cache is not None and now < self._rules_cache_expires_at:
            return self._rules_cache
        rows = self._conn.execute(
            "SELECT rule_json FROM access_rules ORDER BY rowid ASC"
        ).fetchall()
        self._rules_cache = tuple(
            deserialize_rule(json.loads(str(row["rule_json"]))) for row in rows
        )
        self._rules_cache_expires_at = now + RULES_CACHE_TTL_SECONDS
        return self._rules_cache

    async def upsert_access_rule(self, rule: AccessRule, updated_at: str) -> None:
        """Insert or replace an authorization rule."""
        encoded = json.dumps(serialize_rule(rule), ensure_ascii=False, sort_keys=True)
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO access_rules (rule_id, effect, rule_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(rule_id) DO UPDATE SET
                    effect = excluded.effect,
                    rule_json = excluded.rule_json,
                    updated_at = excluded.updated_at
                """,
                (rule.rule_id, rule.effect, encoded, updated_at),
            )
        self._invalidate_rules_cache()

    async def delete_access_rule(self, rule_id: str) -> bool:
        """Remove an authorization rule by ID."""
        with self._conn:
            cursor = self._conn.execute(
                "DELETE FROM access_rules WHERE rule_id = ?",
                (rule_id,),
            )
        changed = cursor.rowcount == 1
        if changed:
            self._invalidate_rules_cache()
        return changed

    async def record_review_log(self, entry: ReviewLogEntry) -> None:
        """Insert a review audit log record."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO review_logs (
                    review_id, page_id, revision, actor_id, status, model,
                    latency_ms, prompt_tokens, completion_tokens, issues_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.review_id,
                    entry.page_id,
                    entry.revision,
                    entry.actor_id,
                    entry.status,
                    entry.model,
                    entry.latency_ms,
                    entry.prompt_tokens,
                    entry.completion_tokens,
                    json.dumps(list(entry.issues), ensure_ascii=False),
                    entry.created_at,
                ),
            )

    async def list_review_logs(self, page_id: str) -> list[ReviewLogEntry]:
        """Return review logs for a page ordered by creation timestamp."""
        rows = self._conn.execute(
            "SELECT * FROM review_logs WHERE page_id = ? ORDER BY created_at ASC",
            (page_id,),
        ).fetchall()
        return [
            ReviewLogEntry(
                review_id=str(row["review_id"]),
                page_id=str(row["page_id"]),
                revision=int(row["revision"]),
                actor_id=str(row["actor_id"]),
                status=row["status"],
                model=str(row["model"]),
                latency_ms=float(row["latency_ms"]),
                prompt_tokens=int(row["prompt_tokens"]),
                completion_tokens=int(row["completion_tokens"]),
                issues=tuple(json.loads(str(row["issues_json"]))),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]
