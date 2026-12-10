"""Persistence adapters for Memit Wiki (SQLite and Cloudflare D1)."""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "D1EmailAssetStore": ("wiki.storage.email_store", "D1EmailAssetStore"),
    "D1QueryStore": ("wiki.storage.query_store", "D1QueryStore"),
    "D1UserStore": ("wiki.storage.user_store", "D1UserStore"),
    "D1WikiStorage": ("wiki.storage.d1_store", "D1WikiStorage"),
    "DuplicateEmailError": ("wiki.storage.user_store", "DuplicateEmailError"),
    "EmailAssetStore": ("wiki.storage.email_store", "EmailAssetStore"),
    "IdempotencyRecord": ("wiki.storage.email_store", "IdempotencyRecord"),
    "MaintenanceRunRecord": ("wiki.storage.query_store", "MaintenanceRunRecord"),
    "PageSummary": ("wiki.storage.query_store", "PageSummary"),
    "PendingEmailRecord": ("wiki.storage.email_store", "PendingEmailRecord"),
    "PendingStatus": ("wiki.storage.email_store", "PendingStatus"),
    "QueryStore": ("wiki.storage.query_store", "QueryStore"),
    "ReviewLogEntry": ("wiki.storage.base", "ReviewLogEntry"),
    "ReviewStatus": ("wiki.storage.base", "ReviewStatus"),
    "SqliteEmailAssetStore": ("wiki.storage.email_store", "SqliteEmailAssetStore"),
    "SqliteQueryStore": ("wiki.storage.query_store", "SqliteQueryStore"),
    "SqliteUserStore": ("wiki.storage.user_store", "SqliteUserStore"),
    "SqliteWikiStorage": ("wiki.storage.sqlite_store", "SqliteWikiStorage"),
    "StoredAsset": ("wiki.storage.email_store", "StoredAsset"),
    "StoredPageState": ("wiki.storage.base", "StoredPageState"),
    "TokenKind": ("wiki.storage.user_store", "TokenKind"),
    "UserRecord": ("wiki.storage.user_store", "UserRecord"),
    "UserStatus": ("wiki.storage.user_store", "UserStatus"),
    "UserStore": ("wiki.storage.user_store", "UserStore"),
    "UserTokenRecord": ("wiki.storage.user_store", "UserTokenRecord"),
    "VersionConflictError": ("wiki.storage.base", "VersionConflictError"),
    "WikiStorage": ("wiki.storage.base", "WikiStorage"),
}

__all__ = ['D1EmailAssetStore', 'D1QueryStore', 'D1UserStore', 'D1WikiStorage', 'DuplicateEmailError', 'EmailAssetStore', 'IdempotencyRecord', 'MaintenanceRunRecord', 'PageSummary', 'PendingEmailRecord', 'PendingStatus', 'QueryStore', 'ReviewLogEntry', 'ReviewStatus', 'SqliteEmailAssetStore', 'SqliteQueryStore', 'SqliteUserStore', 'SqliteWikiStorage', 'StoredAsset', 'StoredPageState', 'TokenKind', 'UserRecord', 'UserStatus', 'UserStore', 'UserTokenRecord', 'VersionConflictError', 'WikiStorage']


def __getattr__(name: str) -> Any:
    """Lazily load submodules so importing the package stays cheap
    (Worker isolate memory: unused submodules never enter RAM).
    """
    try:
        module_name, attr = _EXPORTS[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    value = getattr(importlib.import_module(module_name), attr)
    globals()[name] = value
    return value
