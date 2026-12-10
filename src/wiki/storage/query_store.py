"""Read-side query adapters with FTS5 candidate lookup, N+1-free listing, and maintenance logs.

# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
# [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
# [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships. Factual changes require evidence and automated review. The validity date is presented to readers without requiring reminders.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:  # sqlite3 loads only for local/SQLite paths, not D1 Workers.
    import sqlite3

from wiki.storage.base import StoredPageState
from wiki.storage.d1_store import _extract_rows

_FTS_TERM_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+")


@dataclass(frozen=True)
class MaintenanceRunRecord:
    """Persisted record of an unattended or manual health-scan run."""

    run_id: str
    trigger_source: str
    as_of_date: str
    scanned_page_count: int
    past_review_by_count: int
    broken_inclusion_count: int
    isolated_page_count: int
    report: dict[str, Any]
    created_at: str


def build_safe_fts_query(raw_query: str) -> str | None:
    """Convert arbitrary user search text into a safe FTS5 OR prefix query.

    CJK runs also emit their character bigrams — the same terms the Python
    tokenizer produces — so FTS recall matches the Python-side scoring and a
    prefilter never drops a page the Python scorer would have matched.
    """
    terms = _FTS_TERM_RE.findall(raw_query.strip())
    if not terms:
        return None
    expanded: list[str] = []
    for term in terms:
        expanded.append(term)
        if re.match(r"^[\u4e00-\u9fff]+$", term) and len(term) >= 2:
            expanded.extend(term[i : i + 2] for i in range(len(term) - 1))
    deduped = list(dict.fromkeys(expanded))
    quoted = [f'"{term}"*' for term in deduped[:12]]
    return " OR ".join(quoted)


def _split_tags_csv(raw: Any) -> tuple[str, ...]:
    """Split a GROUP_CONCAT(tag, CHAR(31)) value; NULL means no tags."""
    if raw is None or raw == "":
        return ()
    return tuple(str(tag) for tag in str(raw).split("\x1f") if tag)


def _group_retired_blocks(rows: list[dict[str, Any]]) -> dict[str, frozenset[str]]:
    """Group retired block rows by page_id in a single pass (eliminates N+1 queries)."""
    grouped: dict[str, set[str]] = {}
    for row in rows:
        grouped.setdefault(str(row["page_id"]), set()).add(str(row["block_id"]))
    return {pid: frozenset(ids) for pid, ids in grouped.items()}


def _rows_to_page_states(
    page_rows: list[dict[str, Any]],
    retired_by_page: dict[str, frozenset[str]],
) -> list[StoredPageState]:
    """Hydrate StoredPageState objects from joined pages + page_revisions rows."""
    return [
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
            retired_block_ids=retired_by_page.get(str(row["page_id"]), frozenset()),
        )
        for row in page_rows
    ]


@dataclass(frozen=True)
class PageSummary:
    """Lightweight active-page metadata for tag counting and similarity signals.

    Title/summary/page_kind/symptoms/search_phrases/tags/review_by come from
    the FTS index row and the revision metadata, so callers can count tags,
    score similarity, or display search results without loading any payload
    JSON. Categories live only in the payload, so callers that need
    category-based authorization must fall back to `list_active_pages`
    whenever any rule carries a category condition.
    """

    page_id: str
    policy_ref: str
    read_restricted: bool
    title: str
    current_revision: int
    summary: str
    page_kind: str
    symptoms_text: str
    phrases_text: str
    review_by: str
    tags: tuple[str, ...]


class QueryStore(Protocol):
    """Replaceable read-side repository for FTS5 search, graph listing, and maintenance logs."""

    async def list_active_pages(self) -> list[StoredPageState]:
        """Return all non-deleted pages with their latest flat v1 payloads."""
        ...

    async def list_active_page_summaries(self) -> list[PageSummary]:
        """Return active-page metadata (id, policy, read restriction, tags) without payloads."""
        ...

    async def list_active_page_relations(self) -> list[tuple[str, str, str]]:
        """Return (from_page_id, relation_type, to_page_id) for active pages' current revisions."""
        ...

    async def search_active_pages_fts(self, raw_query: str, limit: int) -> list[StoredPageState]:
        """Retrieve candidate active pages via SQLite/D1 FTS5 index."""
        ...

    async def find_active_pages_by_tags(
        self,
        tags: Sequence[str],
        match_mode: Literal["all", "any"],
        limit: int,
    ) -> list[StoredPageState]:
        """Retrieve active pages matching canonical tags via the dedicated page_tags index."""
        ...

    async def find_active_pages_by_source(
        self,
        source_ref: str,
        locator_prefix: str | None,
        limit: int,
    ) -> list[StoredPageState]:
        """Retrieve active pages citing a given source_ref (and optional locator prefix)."""
        ...

    async def record_maintenance_run(self, record: MaintenanceRunRecord) -> None:
        """Persist a scheduled or manual maintenance health-scan run."""
        ...

    async def list_maintenance_runs(self, limit: int) -> list[MaintenanceRunRecord]:
        """List recent maintenance health-scan runs ordered newest first."""
        ...


class SqliteQueryStore:
    """SQLite QueryStore sharing the SqliteWikiStorage connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    async def list_active_pages(self) -> list[StoredPageState]:
        """Load all non-deleted pages without N+1 queries."""
        page_rows = [
            dict(row)
            for row in self._conn.execute(
                """
                SELECT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                WHERE p.deleted_at IS NULL
                ORDER BY p.updated_at DESC
                """
            ).fetchall()
        ]
        if not page_rows:
            return []
        retired_rows = [
            dict(row)
            for row in self._conn.execute(
                "SELECT page_id, block_id FROM retired_block_ids"
            ).fetchall()
        ]
        return _rows_to_page_states(page_rows, _group_retired_blocks(retired_rows))

    async def list_active_page_summaries(self) -> list[PageSummary]:
        """Load active-page metadata without payload JSON (one query, tags aggregated)."""
        rows = [
            dict(row)
            for row in self._conn.execute(
                """
                SELECT p.page_id, p.policy_ref, p.read_restricted,
                       f.title, f.summary, p.page_kind, f.symptoms, f.search_phrases, r.review_by,
                       p.current_revision,
                       GROUP_CONCAT(t.tag, CHAR(31)) AS tags_csv
                FROM pages p
                LEFT JOIN pages_fts f ON f.page_id = p.page_id
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                LEFT JOIN page_tags t ON t.page_id = p.page_id
                WHERE p.deleted_at IS NULL
                GROUP BY p.page_id
                ORDER BY p.updated_at DESC
                """
            ).fetchall()
        ]
        return [
            PageSummary(
                page_id=str(row["page_id"]),
                policy_ref=str(row["policy_ref"]),
                read_restricted=bool(row["read_restricted"]),
                title=str(row["title"] or ""),
                current_revision=int(row["current_revision"]),
                summary=str(row["summary"] or ""),
                page_kind=str(row["page_kind"] or ""),
                symptoms_text=str(row["symptoms"] or ""),
                phrases_text=str(row["search_phrases"] or ""),
                review_by=str(row["review_by"] or ""),
                tags=_split_tags_csv(row["tags_csv"]),
            )
            for row in rows
        ]

    async def list_active_page_relations(self) -> list[tuple[str, str, str]]:
        """Load active current-revision relations without payload JSON."""
        rows = self._conn.execute(
            """
            SELECT pr.from_page_id, pr.relation_type, pr.to_page_id
            FROM page_relations pr
            JOIN pages p
              ON p.page_id = pr.from_page_id AND p.current_revision = pr.revision
            WHERE p.deleted_at IS NULL
            ORDER BY pr.from_page_id ASC, pr.relation_type ASC, pr.to_page_id ASC
            """
        ).fetchall()
        return [
            (str(row["from_page_id"]), str(row["relation_type"]), str(row["to_page_id"]))
            for row in rows
        ]

    async def search_active_pages_fts(self, raw_query: str, limit: int) -> list[StoredPageState]:
        """Use pages_fts MATCH for scalable candidate retrieval in SQLite."""
        import sqlite3  # lazy: D1 Workers never load sqlite3

        fts_query = build_safe_fts_query(raw_query)
        if not fts_query:
            return []
        try:
            rows = [
                dict(row)
                for row in self._conn.execute(
                    """
                    SELECT p.*, r.payload_json
                    FROM pages_fts f
                    JOIN pages p ON p.page_id = f.page_id
                    JOIN page_revisions r
                      ON r.page_id = p.page_id AND r.revision = p.current_revision
                    WHERE p.deleted_at IS NULL AND pages_fts MATCH ?
                    ORDER BY bm25(pages_fts) ASC
                    LIMIT ?
                    """,
                    (fts_query, max(1, min(limit, 100))),
                ).fetchall()
            ]
        except sqlite3.OperationalError:
            return []
        return _rows_to_page_states(rows, {})

    async def find_active_pages_by_tags(
        self,
        tags: Sequence[str],
        match_mode: Literal["all", "any"],
        limit: int,
    ) -> list[StoredPageState]:
        """Retrieve active pages matching canonical tags using the indexed page_tags table."""
        clean_tags = list(dict.fromkeys(str(t).strip() for t in tags if str(t).strip()))
        if not clean_tags:
            return []
        placeholders = ", ".join("?" for _ in clean_tags)
        bounded = max(1, min(limit, 200))
        if match_mode == "all":
            sql = f"""
                SELECT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                JOIN page_tags t ON t.page_id = p.page_id
                WHERE p.deleted_at IS NULL AND t.tag IN ({placeholders})
                GROUP BY p.page_id
                HAVING COUNT(DISTINCT t.tag) = ?
                ORDER BY p.updated_at DESC
                LIMIT ?
            """
            params: tuple[Any, ...] = (*clean_tags, len(clean_tags), bounded)
        else:
            sql = f"""
                SELECT DISTINCT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                JOIN page_tags t ON t.page_id = p.page_id
                WHERE p.deleted_at IS NULL AND t.tag IN ({placeholders})
                ORDER BY p.updated_at DESC
                LIMIT ?
            """
            params = (*clean_tags, bounded)
        rows = [dict(row) for row in self._conn.execute(sql, params).fetchall()]
        return _rows_to_page_states(rows, {})

    async def find_active_pages_by_source(
        self,
        source_ref: str,
        locator_prefix: str | None,
        limit: int,
    ) -> list[StoredPageState]:
        """Retrieve active pages citing source_ref using the indexed page_sources table."""
        clean_ref = source_ref.strip()
        if not clean_ref:
            return []
        bounded = max(1, min(limit, 200))
        clean_loc = (locator_prefix or "").strip()
        if clean_loc:
            escaped_loc = (
                clean_loc.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            )
            sql = """
                SELECT DISTINCT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                JOIN page_sources s ON s.page_id = p.page_id
                WHERE p.deleted_at IS NULL AND s.source_ref = ? AND s.source_locator LIKE ? ESCAPE '\\'
                ORDER BY p.updated_at DESC
                LIMIT ?
            """
            params: tuple[Any, ...] = (clean_ref, f"{escaped_loc}%", bounded)
        else:
            sql = """
                SELECT DISTINCT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                JOIN page_sources s ON s.page_id = p.page_id
                WHERE p.deleted_at IS NULL AND s.source_ref = ?
                ORDER BY p.updated_at DESC
                LIMIT ?
            """
            params = (clean_ref, bounded)
        rows = [dict(row) for row in self._conn.execute(sql, params).fetchall()]
        return _rows_to_page_states(rows, {})

    async def record_maintenance_run(self, record: MaintenanceRunRecord) -> None:
        """Persist a maintenance health-scan record in SQLite."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO maintenance_runs (
                    run_id, trigger_source, as_of_date, scanned_page_count,
                    past_review_by_count, broken_inclusion_count, isolated_page_count,
                    report_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.run_id,
                    record.trigger_source,
                    record.as_of_date,
                    record.scanned_page_count,
                    record.past_review_by_count,
                    record.broken_inclusion_count,
                    record.isolated_page_count,
                    json.dumps(record.report, ensure_ascii=False),
                    record.created_at,
                ),
            )

    async def list_maintenance_runs(self, limit: int) -> list[MaintenanceRunRecord]:
        """List recent maintenance runs ordered newest first."""
        rows = self._conn.execute(
            "SELECT * FROM maintenance_runs ORDER BY created_at DESC LIMIT ?",
            (max(1, min(limit, 50)),),
        ).fetchall()
        return [
            MaintenanceRunRecord(
                run_id=str(row["run_id"]),
                trigger_source=str(row["trigger_source"]),
                as_of_date=str(row["as_of_date"]),
                scanned_page_count=int(row["scanned_page_count"]),
                past_review_by_count=int(row["past_review_by_count"]),
                broken_inclusion_count=int(row["broken_inclusion_count"]),
                isolated_page_count=int(row["isolated_page_count"]),
                report=json.loads(str(row["report_json"])),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]


class D1QueryStore:
    """Cloudflare D1 QueryStore with FTS5 candidate lookup and single-pass hydration."""

    def __init__(self, db: Any) -> None:
        self._db = db

    async def list_active_pages(self) -> list[StoredPageState]:
        """Load all non-deleted pages from D1 in two flat queries (zero N+1)."""
        page_rows = _extract_rows(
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
        if not page_rows:
            return []
        retired_rows = _extract_rows(
            await self._db.prepare("SELECT page_id, block_id FROM retired_block_ids").all()
        )
        return _rows_to_page_states(page_rows, _group_retired_blocks(retired_rows))

    async def list_active_page_summaries(self) -> list[PageSummary]:
        """Load active-page metadata from D1 without payload JSON (one query, tags aggregated)."""
        rows = _extract_rows(
            await self._db.prepare(
                """
                SELECT p.page_id, p.policy_ref, p.read_restricted,
                       f.title, f.summary, p.page_kind, f.symptoms, f.search_phrases, r.review_by,
                       p.current_revision,
                       GROUP_CONCAT(t.tag, CHAR(31)) AS tags_csv
                FROM pages p
                LEFT JOIN pages_fts f ON f.page_id = p.page_id
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                LEFT JOIN page_tags t ON t.page_id = p.page_id
                WHERE p.deleted_at IS NULL
                GROUP BY p.page_id
                ORDER BY p.updated_at DESC
                """
            ).all()
        )
        return [
            PageSummary(
                page_id=str(row["page_id"]),
                policy_ref=str(row["policy_ref"]),
                read_restricted=bool(row["read_restricted"]),
                title=str(row.get("title") or ""),
                current_revision=int(row["current_revision"]),
                summary=str(row.get("summary") or ""),
                page_kind=str(row.get("page_kind") or ""),
                symptoms_text=str(row.get("symptoms") or ""),
                phrases_text=str(row.get("search_phrases") or ""),
                review_by=str(row.get("review_by") or ""),
                tags=_split_tags_csv(row.get("tags_csv")),
            )
            for row in rows
        ]

    async def list_active_page_relations(self) -> list[tuple[str, str, str]]:
        """Load active current-revision relations from D1 without payload JSON."""
        rows = _extract_rows(
            await self._db.prepare(
                """
                SELECT pr.from_page_id, pr.relation_type, pr.to_page_id
                FROM page_relations pr
                JOIN pages p
                  ON p.page_id = pr.from_page_id AND p.current_revision = pr.revision
                WHERE p.deleted_at IS NULL
                ORDER BY pr.from_page_id ASC, pr.relation_type ASC, pr.to_page_id ASC
                """
            ).all()
        )
        return [
            (str(row["from_page_id"]), str(row["relation_type"]), str(row["to_page_id"]))
            for row in rows
        ]

    async def search_active_pages_fts(self, raw_query: str, limit: int) -> list[StoredPageState]:
        """Query Cloudflare D1 pages_fts FTS5 virtual table for candidate pages."""
        fts_query = build_safe_fts_query(raw_query)
        if not fts_query:
            return []
        try:
            rows = _extract_rows(
                await self._db.prepare(
                    """
                    SELECT p.*, r.payload_json
                    FROM pages_fts f
                    JOIN pages p ON p.page_id = f.page_id
                    JOIN page_revisions r
                      ON r.page_id = p.page_id AND r.revision = p.current_revision
                    WHERE p.deleted_at IS NULL AND pages_fts MATCH ?
                    ORDER BY bm25(pages_fts) ASC
                    LIMIT ?
                    """
                )
                .bind(fts_query, max(1, min(limit, 100)))
                .all()
            )
        except Exception:  # noqa: BLE001
            return []
        return _rows_to_page_states(rows, {})

    async def find_active_pages_by_tags(
        self,
        tags: Sequence[str],
        match_mode: Literal["all", "any"],
        limit: int,
    ) -> list[StoredPageState]:
        """Retrieve active pages matching canonical tags from Cloudflare D1 page_tags index."""
        clean_tags = list(dict.fromkeys(str(t).strip() for t in tags if str(t).strip()))
        if not clean_tags:
            return []
        placeholders = ", ".join("?" for _ in clean_tags)
        bounded = max(1, min(limit, 200))
        if match_mode == "all":
            sql = f"""
                SELECT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                JOIN page_tags t ON t.page_id = p.page_id
                WHERE p.deleted_at IS NULL AND t.tag IN ({placeholders})
                GROUP BY p.page_id
                HAVING COUNT(DISTINCT t.tag) = ?
                ORDER BY p.updated_at DESC
                LIMIT ?
            """
            bind_args: tuple[Any, ...] = (*clean_tags, len(clean_tags), bounded)
        else:
            sql = f"""
                SELECT DISTINCT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                JOIN page_tags t ON t.page_id = p.page_id
                WHERE p.deleted_at IS NULL AND t.tag IN ({placeholders})
                ORDER BY p.updated_at DESC
                LIMIT ?
            """
            bind_args = (*clean_tags, bounded)
        rows = _extract_rows(await self._db.prepare(sql).bind(*bind_args).all())
        return _rows_to_page_states(rows, {})

    async def find_active_pages_by_source(
        self,
        source_ref: str,
        locator_prefix: str | None,
        limit: int,
    ) -> list[StoredPageState]:
        """Retrieve active pages citing source_ref from Cloudflare D1 page_sources index."""
        clean_ref = source_ref.strip()
        if not clean_ref:
            return []
        bounded = max(1, min(limit, 200))
        clean_loc = (locator_prefix or "").strip()
        if clean_loc:
            escaped_loc = (
                clean_loc.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            )
            sql = """
                SELECT DISTINCT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                JOIN page_sources s ON s.page_id = p.page_id
                WHERE p.deleted_at IS NULL AND s.source_ref = ? AND s.source_locator LIKE ? ESCAPE '\\'
                ORDER BY p.updated_at DESC
                LIMIT ?
            """
            rows = _extract_rows(
                await self._db.prepare(sql).bind(clean_ref, f"{escaped_loc}%", bounded).all()
            )
        else:
            sql = """
                SELECT DISTINCT p.*, r.payload_json
                FROM pages p
                JOIN page_revisions r
                  ON r.page_id = p.page_id AND r.revision = p.current_revision
                JOIN page_sources s ON s.page_id = p.page_id
                WHERE p.deleted_at IS NULL AND s.source_ref = ?
                ORDER BY p.updated_at DESC
                LIMIT ?
            """
            rows = _extract_rows(await self._db.prepare(sql).bind(clean_ref, bounded).all())
        return _rows_to_page_states(rows, {})

    async def record_maintenance_run(self, record: MaintenanceRunRecord) -> None:
        """Persist a maintenance health-scan run into D1."""
        await (
            self._db.prepare(
                """
            INSERT INTO maintenance_runs (
                run_id, trigger_source, as_of_date, scanned_page_count,
                past_review_by_count, broken_inclusion_count, isolated_page_count,
                report_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            )
            .bind(
                record.run_id,
                record.trigger_source,
                record.as_of_date,
                record.scanned_page_count,
                record.past_review_by_count,
                record.broken_inclusion_count,
                record.isolated_page_count,
                json.dumps(record.report, ensure_ascii=False),
                record.created_at,
            )
            .run()
        )

    async def list_maintenance_runs(self, limit: int) -> list[MaintenanceRunRecord]:
        """List recent maintenance runs from D1 ordered newest first."""
        rows = _extract_rows(
            await self._db.prepare(
                "SELECT * FROM maintenance_runs ORDER BY created_at DESC LIMIT ?"
            )
            .bind(max(1, min(limit, 50)))
            .all()
        )
        return [
            MaintenanceRunRecord(
                run_id=str(row["run_id"]),
                trigger_source=str(row["trigger_source"]),
                as_of_date=str(row["as_of_date"]),
                scanned_page_count=int(row["scanned_page_count"]),
                past_review_by_count=int(row["past_review_by_count"]),
                broken_inclusion_count=int(row["broken_inclusion_count"]),
                isolated_page_count=int(row["isolated_page_count"]),
                report=json.loads(str(row["report_json"])),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]
