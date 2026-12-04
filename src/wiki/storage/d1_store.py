"""Cloudflare D1 implementation of WikiStorage for Python Workers runtime.

# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes Python Workers and the official Python SDK. The LLM endpoint and model are configurable through an OpenAI-compatible interface. Redis and an external executor remain conditional choices.
"""

from __future__ import annotations

import json
from typing import Any

from wiki.auth import AccessRule, deserialize_rule, serialize_rule
from wiki.contract import extract_all_relations, iter_all_blocks
from wiki.storage.base import ReviewLogEntry, StoredPageState, VersionConflictError, build_fts_row


def _to_py(value: Any) -> Any:
    """Convert a Pyodide JsProxy result into plain Python primitives safely."""
    if value is None:
        return None
    if hasattr(value, "to_py"):
        return value.to_py()
    return value


def _extract_rows(result: Any) -> list[dict[str, Any]]:
    """Extract row dictionaries from a D1 .all() result."""
    converted = _to_py(result)
    if isinstance(converted, dict):
        return list(converted.get("results") or [])
    results = getattr(converted, "results", None)
    return list(_to_py(results) or [])


def _extract_changes(result: Any) -> int:
    """Extract affected row count from a D1 .run() result."""
    converted = _to_py(result)
    if isinstance(converted, dict):
        meta = converted.get("meta") or {}
        return int(meta.get("changes", 0))
    meta = _to_py(getattr(converted, "meta", None))
    if isinstance(meta, dict):
        return int(meta.get("changes", 0))
    return 0


class D1WikiStorage:
    """Cloudflare D1 WikiStorage adapter using Workers D1 prepared statements and batch."""

    def __init__(self, db: Any) -> None:
        self._db = db

    async def get_page_state(self, page_id: str) -> StoredPageState | None:
        """Load current page state, latest flat v1 payload, and retired block IDs from D1."""
        row = _to_py(
            await self._db.prepare("SELECT * FROM pages WHERE page_id = ?").bind(page_id).first()
        )
        if not row:
            return None

        rev_row = _to_py(
            await self._db.prepare(
                "SELECT payload_json FROM page_revisions WHERE page_id = ? AND revision = ?"
            )
            .bind(page_id, int(row["current_revision"]))
            .first()
        )
        if not rev_row:
            raise RuntimeError(
                f"Data integrity error: missing revision {row['current_revision']} for {page_id!r}"
            )

        retired_rows = _extract_rows(
            await self._db.prepare(
                "SELECT block_id FROM retired_block_ids WHERE page_id = ?"
            )
            .bind(page_id)
            .all()
        )
        return StoredPageState(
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
            latest_payload=json.loads(str(rev_row["payload_json"])),
            retired_block_ids=frozenset(str(r["block_id"]) for r in retired_rows),
        )

    async def get_revision(self, page_id: str, revision: int) -> dict[str, Any] | None:
        """Load an exact stored revision payload from D1."""
        row = _to_py(
            await self._db.prepare(
                "SELECT payload_json FROM page_revisions WHERE page_id = ? AND revision = ?"
            )
            .bind(page_id, revision)
            .first()
        )
        if not row:
            return None
        return json.loads(str(row["payload_json"]))

    async def list_revisions(self, page_id: str) -> list[dict[str, Any]]:
        """List timeline revision summaries ordered ascending by revision."""
        return _extract_rows(
            await self._db.prepare(
                """
                SELECT page_id, revision, schema_version, recorded_at, actor_id,
                       policy_ref, change_note, update_reason, review_by, created_at
                FROM page_revisions
                WHERE page_id = ?
                ORDER BY revision ASC
                """
            )
            .bind(page_id)
            .all()
        )

    async def save_version(
        self,
        page: dict[str, Any],
        base_revision: int | None,
        read_restricted: bool,
        newly_retired_block_ids: frozenset[str],
        saved_at: str,
    ) -> StoredPageState:
        """Persist a formal Wiki revision atomically via D1 batch with optimistic locking."""
        page_id = str(page["page_id"])
        revision = int(page["revision"])
        payload_json = json.dumps(page, ensure_ascii=False, sort_keys=True)

        if base_revision is not None:
            update_res = await self._db.prepare(
                """
                UPDATE pages
                SET current_revision = ?, title = ?, page_kind = ?, policy_ref = ?,
                    read_restricted = ?, updated_at = ?
                WHERE page_id = ? AND current_revision = ? AND deleted_at IS NULL
                """
            ).bind(
                revision,
                page["title"],
                page["page_kind"],
                page["policy_ref"],
                1 if read_restricted else 0,
                saved_at,
                page_id,
                base_revision,
            ).run()
            if _extract_changes(update_res) != 1:
                raise VersionConflictError(
                    f"Concurrent modification detected for {page_id!r}: "
                    f"expected base_revision={base_revision}."
                )
            statements: list[Any] = []
        else:
            statements = [
                self._db.prepare(
                    """
                    INSERT INTO pages (
                        page_id, current_revision, title, page_kind, policy_ref,
                        read_restricted, locked_by, locked_at, deleted_at,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)
                    """
                ).bind(
                    page_id,
                    revision,
                    page["title"],
                    page["page_kind"],
                    page["policy_ref"],
                    1 if read_restricted else 0,
                    saved_at,
                    saved_at,
                )
            ]

        statements.append(
            self._db.prepare(
                """
                INSERT INTO page_revisions (
                    page_id, revision, schema_version, recorded_at, actor_id,
                    policy_ref, change_note, update_reason, review_by, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            ).bind(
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
            )
        )

        for blk in iter_all_blocks(page):
            statements.append(
                self._db.prepare(
                    """
                    INSERT INTO page_blocks (
                        page_id, revision, block_id, kind, position, block_json
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """
                ).bind(
                    page_id,
                    revision,
                    blk["id"],
                    blk["kind"],
                    int(blk["position"]),
                    json.dumps(blk, ensure_ascii=False, sort_keys=True),
                )
            )

        for rel_type, target_page_id in extract_all_relations(page):
            statements.append(
                self._db.prepare(
                    """
                    INSERT INTO page_relations (
                        from_page_id, revision, relation_type, to_page_id
                    ) VALUES (?, ?, ?, ?)
                    """
                ).bind(page_id, revision, rel_type, target_page_id)
            )

        for retired_id in sorted(newly_retired_block_ids):
            statements.append(
                self._db.prepare(
                    """
                    INSERT OR IGNORE INTO retired_block_ids (
                        page_id, block_id, removed_in_revision
                    ) VALUES (?, ?, ?)
                    """
                ).bind(page_id, retired_id, revision)
            )

        statements.append(
            self._db.prepare("DELETE FROM page_tags WHERE page_id = ?").bind(page_id)
        )
        for tag in page.get("tags", []):
            statements.append(
                self._db.prepare(
                    "INSERT OR IGNORE INTO page_tags (page_id, tag, updated_at) VALUES (?, ?, ?)"
                ).bind(page_id, str(tag), saved_at)
            )

        statements.append(
            self._db.prepare("DELETE FROM page_sources WHERE page_id = ?").bind(page_id)
        )
        for src in page.get("sources", []):
            statements.append(
                self._db.prepare(
                    """
                    INSERT OR REPLACE INTO page_sources (
                        page_id, source_id, source_kind, source_ref, source_locator, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """
                ).bind(
                    page_id,
                    str(src["id"]),
                    str(src["kind"]),
                    str(src["ref"]),
                    str(src["locator"]),
                    saved_at,
                )
            )

        statements.append(
            self._db.prepare("DELETE FROM pages_fts WHERE page_id = ?").bind(page_id)
        )
        statements.append(
            self._db.prepare(
                """
                INSERT INTO pages_fts (
                    page_id, title, summary, purpose, aliases,
                    search_phrases, symptoms, error_messages, tags, body_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            ).bind(*build_fts_row(page))
        )

        try:
            await self._db.batch(statements)
        except Exception as exc:  # noqa: BLE001
            if "UNIQUE" in str(exc) or "PRIMARY KEY" in str(exc):
                raise VersionConflictError(
                    f"Version persistence conflict for {page_id!r} revision {revision}: {exc}"
                ) from exc
            raise

        state = await self.get_page_state(page_id)
        if state is None:
            raise RuntimeError(f"Failed to reload saved page {page_id!r} from D1")
        return state

    async def set_lock(
        self,
        page_id: str,
        locked_by: str | None,
        locked_at: str | None,
    ) -> bool:
        """Update lock ownership in D1."""
        res = await self._db.prepare(
            "UPDATE pages SET locked_by = ?, locked_at = ? WHERE page_id = ? AND deleted_at IS NULL"
        ).bind(locked_by, locked_at, page_id).run()
        return _extract_changes(res) == 1

    async def soft_delete(self, page_id: str, deleted_at: str) -> bool:
        """Soft-delete an active page in D1 and remove it from FTS5 index."""
        res = await self._db.prepare(
            "UPDATE pages SET deleted_at = ?, updated_at = ? WHERE page_id = ? AND deleted_at IS NULL"
        ).bind(deleted_at, deleted_at, page_id).run()
        changed = _extract_changes(res) == 1
        if changed:
            await self._db.prepare("DELETE FROM page_tags WHERE page_id = ?").bind(page_id).run()
            await self._db.prepare("DELETE FROM page_sources WHERE page_id = ?").bind(page_id).run()
            await self._db.prepare("DELETE FROM pages_fts WHERE page_id = ?").bind(page_id).run()
        return changed

    async def list_access_rules(self) -> tuple[AccessRule, ...]:
        """List all persisted authorization rules from D1."""
        rows = _extract_rows(
            await self._db.prepare("SELECT rule_json FROM access_rules ORDER BY rowid ASC").all()
        )
        return tuple(deserialize_rule(json.loads(str(row["rule_json"]))) for row in rows)

    async def upsert_access_rule(self, rule: AccessRule, updated_at: str) -> None:
        """Upsert an authorization rule in D1."""
        encoded = json.dumps(serialize_rule(rule), ensure_ascii=False, sort_keys=True)
        await self._db.prepare(
            """
            INSERT INTO access_rules (rule_id, effect, rule_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(rule_id) DO UPDATE SET
                effect = excluded.effect,
                rule_json = excluded.rule_json,
                updated_at = excluded.updated_at
            """
        ).bind(rule.rule_id, rule.effect, encoded, updated_at).run()

    async def delete_access_rule(self, rule_id: str) -> bool:
        """Delete an authorization rule by ID from D1."""
        res = await self._db.prepare("DELETE FROM access_rules WHERE rule_id = ?").bind(rule_id).run()
        return _extract_changes(res) == 1

    async def record_review_log(self, entry: ReviewLogEntry) -> None:
        """Insert a review audit log record into D1."""
        await self._db.prepare(
            """
            INSERT INTO review_logs (
                review_id, page_id, revision, actor_id, status, model,
                latency_ms, prompt_tokens, completion_tokens, issues_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        ).bind(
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
        ).run()

    async def list_review_logs(self, page_id: str) -> list[ReviewLogEntry]:
        """List review logs for a page from D1."""
        rows = _extract_rows(
            await self._db.prepare(
                "SELECT * FROM review_logs WHERE page_id = ? ORDER BY created_at ASC"
            )
            .bind(page_id)
            .all()
        )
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
