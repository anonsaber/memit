"""Persistence adapters for Memit Wiki (SQLite and Cloudflare D1)."""

from wiki.storage.base import (
    ReviewLogEntry,
    ReviewStatus,
    StoredPageState,
    VersionConflictError,
    WikiStorage,
)
from wiki.storage.d1_store import D1WikiStorage
from wiki.storage.email_store import (
    D1EmailAssetStore,
    EmailAssetStore,
    IdempotencyRecord,
    PendingEmailRecord,
    PendingStatus,
    SqliteEmailAssetStore,
    StoredAsset,
)
from wiki.storage.query_store import (
    D1QueryStore,
    MaintenanceRunRecord,
    PageSummary,
    QueryStore,
    SqliteQueryStore,
)
from wiki.storage.sqlite_store import SqliteWikiStorage

__all__ = [
    "D1EmailAssetStore",
    "D1QueryStore",
    "D1WikiStorage",
    "EmailAssetStore",
    "IdempotencyRecord",
    "MaintenanceRunRecord",
    "PageSummary",
    "PendingEmailRecord",
    "PendingStatus",
    "QueryStore",
    "ReviewLogEntry",
    "ReviewStatus",
    "SqliteEmailAssetStore",
    "SqliteQueryStore",
    "SqliteWikiStorage",
    "StoredAsset",
    "StoredPageState",
    "VersionConflictError",
    "WikiStorage",
]
