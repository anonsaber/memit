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
from wiki.storage.sqlite_store import SqliteWikiStorage

__all__ = [
    "D1EmailAssetStore",
    "D1WikiStorage",
    "EmailAssetStore",
    "IdempotencyRecord",
    "PendingEmailRecord",
    "PendingStatus",
    "ReviewLogEntry",
    "ReviewStatus",
    "SqliteEmailAssetStore",
    "SqliteWikiStorage",
    "StoredAsset",
    "StoredPageState",
    "VersionConflictError",
    "WikiStorage",
]
