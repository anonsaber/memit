"""Cloudflare D1 implementation of WikiStorage for Python Workers runtime.

# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes Python Workers and the official Python SDK. The LLM endpoint and model are configurable through an OpenAI-compatible interface. Redis and an external executor remain conditional choices.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from wiki.auth import AccessRule, deserialize_rule, serialize_rule
from wiki.contract import extract_all_relations, iter_all_blocks
from wiki.storage.base import ReviewLogEntry, StoredPageState, VersionConflictError, build_fts_row

# D1 allows at most 100 bound parameters per statement; multi-row inserts are
# chunked so a single statement never exceeds that ceiling.
_MAX_BINDS_PER_STATEMENT = 100


def _chunks[T](items: list[T], size: int) -> Iterable[list[T]]:
    """Yield consecutive slices of at most `size` items."""
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _retired_ids_from_csv(raw: Any) -> frozenset[str]:
    """Split a GROUP_CONCAT(block_id, CHAR(31)) value; NULL means no retired blocks."""
    if raw is None or raw == "":
        return frozenset()
    return frozenset(str(item) for item in str(raw).split("\x1f"))


def _state_from_page_row(row: dict[str, Any], payload: dict[str, Any]) -> StoredPageState:
    """Build a StoredPageState from a pages row carrying a `retired_ids` column."""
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
        latest_payload=payload,
        retired_block_ids=_retired_ids_from_csv(row.get("retired_ids")),
    )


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
        """Load current page state, latest flat v1 payload, and retired block IDs from D1.

        One query: the revision payload is joined in and retired block IDs are
        aggregated with GROUP_CONCAT, so a page read costs a single D1 round trip.
        """
        row = _to_py(
            await self._db.prepare(
                """
                SELECT p.*, r.payload_json,
                       GROUP_CONCAT(rb.block_id, CHAR(31)) AS retired_ids
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                LEFT JOIN retired_block_ids rb ON rb.page_id = p.page_id
                WHERE p.page_id = ?
                GROUP BY p.page_id
                """
            )
            .bind(page_id)
            .first()
        )
        if not row:
            return None
        row = dict(row)
        payload_json = row.pop("payload_json")
        if payload_json is None:
            raise RuntimeError(
                f"Data integrity error: missing revision {row['current_revision']} for {page_id!r}"
            )
        return _state_from_page_row(row, json.loads(str(payload_json)))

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
        author_rule: AccessRule | None = None,
    ) -> StoredPageState:
        """Persist a formal Wiki revision atomically via D1 batch with optimistic locking."""
        page_id = str(page["page_id"])
        revision = int(page["revision"])
        payload_json = json.dumps(page, ensure_ascii=False, sort_keys=True)

        if base_revision is not None:
            # Cloudflare D1's Workers binding only provides db.batch() for atomic
            # multi-statement execution (interactive BEGIN/COMMIT across await calls
            # is not supported). Putting UPDATE + guarded INSERT in one batch keeps
            # pages.current_revision and page_revisions consistent: when UPDATE affects
            # 0 rows, changes() == 0 forces NULL into NOT NULL page_id, rolling back
            # the entire batch, and batch_res[0].meta.changes != 1 double-checks it.
            # Put UPDATE + guarded INSERT INTO page_revisions in one D1 batch() so a version
            # conflict or lock never leaves pages.current_revision ahead of page_revisions.
            # When UPDATE affects 0 rows, changes() == 0 forces NULL into NOT NULL page_id,
            # aborting and rolling back the entire D1 batch transaction.
            statements: list[Any] = [
                self._db.prepare(
                    """
                    UPDATE pages
                    SET current_revision = ?, title = ?, page_kind = ?, policy_ref = ?,
                        read_restricted = ?, updated_at = ?
                    WHERE page_id = ? AND current_revision = ? AND deleted_at IS NULL AND locked_by IS NULL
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
                ),
                self._db.prepare(
                    """
                    INSERT INTO page_revisions (
                        page_id, revision, schema_version, recorded_at, actor_id,
                        policy_ref, change_note, update_reason, review_by, payload_json, created_at
                    ) VALUES (
                        (SELECT CASE WHEN changes() = 1 THEN ? ELSE NULL END),
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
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
                ),
            ]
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
                ),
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
                ),
            ]

        # Multi-row inserts keep the batch small: one statement per block/tag/source
        # grows linearly and risks D1's per-batch statement ceiling on large pages.
        # Each chunk stays under the 100 bound-parameter limit per statement.
        blocks = list(iter_all_blocks(page))
        for block_chunk in _chunks(blocks, _MAX_BINDS_PER_STATEMENT // 6):
            values = ", ".join("(?, ?, ?, ?, ?, ?)" for _ in block_chunk)
            block_params: list[Any] = []
            for blk in block_chunk:
                block_params.extend(
                    (
                        page_id,
                        revision,
                        blk["id"],
                        blk["kind"],
                        int(blk["position"]),
                        json.dumps(blk, ensure_ascii=False, sort_keys=True),
                    )
                )
            statements.append(
                self._db.prepare(
                    f"""
                    INSERT INTO page_blocks (
                        page_id, revision, block_id, kind, position, block_json
                    ) VALUES {values}
                    """
                ).bind(*block_params)
            )

        relations = list(extract_all_relations(page))
        for rel_chunk in _chunks(relations, (_MAX_BINDS_PER_STATEMENT - 1) // 4):
            values = ", ".join("(?, ?, ?, ?)" for _ in rel_chunk)
            rel_params: list[Any] = [
                value
                for rel_type, target_page_id in rel_chunk
                for value in (page_id, revision, rel_type, target_page_id)
            ]
            statements.append(
                self._db.prepare(
                    f"""
                    INSERT INTO page_relations (
                        from_page_id, revision, relation_type, to_page_id
                    ) VALUES {values}
                    """
                ).bind(*rel_params)
            )

        retired = sorted(newly_retired_block_ids)
        for retired_chunk in _chunks(retired, _MAX_BINDS_PER_STATEMENT // 3):
            values = ", ".join("(?, ?, ?)" for _ in retired_chunk)
            retired_params: list[Any] = [
                value
                for retired_id in retired_chunk
                for value in (page_id, retired_id, revision)
            ]
            statements.append(
                self._db.prepare(
                    f"""
                    INSERT OR IGNORE INTO retired_block_ids (
                        page_id, block_id, removed_in_revision
                    ) VALUES {values}
                    """
                ).bind(*retired_params)
            )

        statements.append(self._db.prepare("DELETE FROM page_tags WHERE page_id = ?").bind(page_id))
        tags = [str(tag) for tag in page.get("tags", [])]
        for chunk in _chunks(tags, _MAX_BINDS_PER_STATEMENT // 3):
            values = ", ".join("(?, ?, ?)" for _ in chunk)
            tag_params: list[Any] = [value for tag in chunk for value in (page_id, tag, saved_at)]
            statements.append(
                self._db.prepare(
                    f"INSERT OR IGNORE INTO page_tags (page_id, tag, updated_at) VALUES {values}"
                ).bind(*tag_params)
            )

        statements.append(
            self._db.prepare("DELETE FROM page_sources WHERE page_id = ?").bind(page_id)
        )
        sources = list(page.get("sources", []))
        for src_chunk in _chunks(sources, _MAX_BINDS_PER_STATEMENT // 6):
            values = ", ".join("(?, ?, ?, ?, ?, ?)" for _ in src_chunk)
            src_params: list[Any] = [
                value
                for src in src_chunk
                for value in (
                    page_id,
                    str(src["id"]),
                    str(src["kind"]),
                    str(src["ref"]),
                    str(src["locator"]),
                    saved_at,
                )
            ]
            statements.append(
                self._db.prepare(
                    f"""
                    INSERT OR REPLACE INTO page_sources (
                        page_id, source_id, source_kind, source_ref, source_locator, updated_at
                    ) VALUES {values}
                    """
                ).bind(*src_params)
            )

        statements.append(self._db.prepare("DELETE FROM pages_fts WHERE page_id = ?").bind(page_id))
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

        if author_rule is not None:
            encoded_rule = json.dumps(
                serialize_rule(author_rule), ensure_ascii=False, sort_keys=True
            )
            statements.append(
                self._db.prepare(
                    """
                    INSERT INTO access_rules (rule_id, effect, rule_json, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(rule_id) DO UPDATE SET
                        effect = excluded.effect,
                        rule_json = excluded.rule_json,
                        updated_at = excluded.updated_at
                    """
                ).bind(author_rule.rule_id, author_rule.effect, encoded_rule, saved_at)
            )

        try:
            batch_res = _to_py(await self._db.batch(statements))
        except Exception as exc:  # noqa: BLE001
            err_str = str(exc)
            if "UNIQUE" in err_str or "PRIMARY KEY" in err_str or "NOT NULL" in err_str:
                raise VersionConflictError(
                    f"Version persistence conflict for {page_id!r} revision {revision}: {exc}"
                ) from exc
            raise
        if (
            base_revision is not None
            and isinstance(batch_res, list)
            and batch_res
            and _extract_changes(batch_res[0]) != 1
        ):
            raise VersionConflictError(
                f"Version persistence conflict for {page_id!r} revision {revision}."
            )

        # Re-read only the small pages row (one query) instead of the full state:
        # the payload we just wrote is already in memory, and the retired set is
        # aggregated here, so no second read of the revision JSON is needed.
        row = _to_py(
            await self._db.prepare(
                """
                SELECT p.*, GROUP_CONCAT(rb.block_id, CHAR(31)) AS retired_ids
                FROM pages p
                LEFT JOIN retired_block_ids rb ON rb.page_id = p.page_id
                WHERE p.page_id = ?
                GROUP BY p.page_id
                """
            )
            .bind(page_id)
            .first()
        )
        if not row:
            raise RuntimeError(f"Failed to reload saved page {page_id!r} from D1")
        return _state_from_page_row(dict(row), page)

    async def set_lock(
        self,
        page_id: str,
        locked_by: str | None,
        locked_at: str | None,
    ) -> bool:
        """Update lock ownership in D1."""
        res = (
            await self._db.prepare(
                "UPDATE pages SET locked_by = ?, locked_at = ? WHERE page_id = ? AND deleted_at IS NULL"
            )
            .bind(locked_by, locked_at, page_id)
            .run()
        )
        return _extract_changes(res) == 1

    async def soft_delete(self, page_id: str, deleted_at: str) -> bool:
        """Soft-delete an active page in D1 atomically and remove it from query indexes."""
        results = _to_py(
            await self._db.batch(
                [
                    self._db.prepare(
                        "UPDATE pages SET deleted_at = ?, updated_at = ? WHERE page_id = ? AND deleted_at IS NULL"
                    ).bind(deleted_at, deleted_at, page_id),
                    self._db.prepare(
                        "DELETE FROM page_tags WHERE page_id = ? AND EXISTS (SELECT 1 FROM pages WHERE page_id = ? AND deleted_at IS NOT NULL)"
                    ).bind(page_id, page_id),
                    self._db.prepare(
                        "DELETE FROM page_sources WHERE page_id = ? AND EXISTS (SELECT 1 FROM pages WHERE page_id = ? AND deleted_at IS NOT NULL)"
                    ).bind(page_id, page_id),
                    self._db.prepare(
                        "DELETE FROM pages_fts WHERE page_id = ? AND EXISTS (SELECT 1 FROM pages WHERE page_id = ? AND deleted_at IS NOT NULL)"
                    ).bind(page_id, page_id),
                ]
            )
        )
        if isinstance(results, list) and results:
            return _extract_changes(results[0]) == 1
        return False

    async def list_access_rules(self) -> tuple[AccessRule, ...]:
        """List all persisted authorization rules directly from D1."""
        rows = _extract_rows(
            await self._db.prepare("SELECT rule_json FROM access_rules ORDER BY rowid ASC").all()
        )
        return tuple(deserialize_rule(json.loads(str(row["rule_json"]))) for row in rows)

    async def upsert_access_rule(self, rule: AccessRule, updated_at: str) -> None:
        """Upsert an authorization rule in D1."""
        encoded = json.dumps(serialize_rule(rule), ensure_ascii=False, sort_keys=True)
        await (
            self._db.prepare(
                """
            INSERT INTO access_rules (rule_id, effect, rule_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(rule_id) DO UPDATE SET
                effect = excluded.effect,
                rule_json = excluded.rule_json,
                updated_at = excluded.updated_at
            """
            )
            .bind(rule.rule_id, rule.effect, encoded, updated_at)
            .run()
        )

    async def delete_access_rule(self, rule_id: str) -> bool:
        """Delete an authorization rule by ID from D1."""
        res = (
            await self._db.prepare("DELETE FROM access_rules WHERE rule_id = ?").bind(rule_id).run()
        )
        return _extract_changes(res) == 1

    async def record_review_log(self, entry: ReviewLogEntry) -> None:
        """Insert a review audit log record into D1."""
        await (
            self._db.prepare(
                """
            INSERT INTO review_logs (
                review_id, page_id, revision, actor_id, status, model,
                latency_ms, prompt_tokens, completion_tokens, issues_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            )
            .bind(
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
            )
            .run()
        )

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
