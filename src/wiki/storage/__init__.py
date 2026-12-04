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
from wiki.storage.user_store import (
    D1UserStore,
    DuplicateEmailError,
    SqliteUserStore,
    TokenKind,
    UserRecord,
    UserStatus,
    UserStore,
    UserTokenRecord,
)

__all__ = [
    "D1EmailAssetStore",
    "D1QueryStore",
    "D1UserStore",
    "D1WikiStorage",
    "DuplicateEmailError",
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
    "SqliteUserStore",
    "SqliteWikiStorage",
    "StoredAsset",
    "StoredPageState",
    "TokenKind",
    "UserRecord",
    "UserStatus",
    "UserStore",
    "UserTokenRecord",
    "VersionConflictError",
    "WikiStorage",
]
