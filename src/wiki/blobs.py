"""Immutable blob storage protocol and adapters (in-memory and Cloudflare R2).

# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class StoredBlob:
    """Retrieved binary blob and its recorded MIME media type."""

    key: str
    data: bytes
    media_type: str


class BlobStore(Protocol):
    """Replaceable object storage interface for raw emails, PDFs, and attachments."""

    async def put(self, key: str, data: bytes, media_type: str) -> None:
        """Persist immutable object bytes under key."""
        ...

    async def get(self, key: str) -> StoredBlob | None:
        """Retrieve object bytes and media_type, or None if absent."""
        ...

    async def exists(self, key: str) -> bool:
        """Return True if an object exists at key."""
        ...


class MemoryBlobStore:
    """In-memory BlobStore used by local TDD tests."""

    def __init__(self) -> None:
        self._blobs: dict[str, StoredBlob] = {}

    async def put(self, key: str, data: bytes, media_type: str) -> None:
        """Store an immutable copy of bytes in memory."""
        self._blobs[key] = StoredBlob(key=key, data=bytes(data), media_type=media_type)

    async def get(self, key: str) -> StoredBlob | None:
        """Return stored blob if present."""
        return self._blobs.get(key)

    async def exists(self, key: str) -> bool:
        """Return True if key exists in memory."""
        return key in self._blobs


class R2BlobStore:
    """Cloudflare R2 BlobStore adapter for Python Workers runtime."""

    def __init__(self, bucket: Any) -> None:
        self._bucket = bucket

    async def put(self, key: str, data: bytes, media_type: str) -> None:
        """Upload raw bytes to Cloudflare R2 with HTTP Content-Type metadata."""
        await self._bucket.put(
            key,
            data,
            httpMetadata={"contentType": media_type},
        )

    async def get(self, key: str) -> StoredBlob | None:
        """Download raw bytes and media type from Cloudflare R2."""
        obj = await self._bucket.get(key)
        if obj is None:
            return None
        buf = await obj.arrayBuffer()
        raw_bytes = bytes(buf.to_py()) if hasattr(buf, "to_py") else bytes(buf)
        http_meta = getattr(obj, "httpMetadata", None)
        if http_meta is not None and hasattr(http_meta, "to_py"):
            http_meta = http_meta.to_py()
        media_type = (
            str(http_meta.get("contentType") or "application/octet-stream")
            if isinstance(http_meta, dict)
            else "application/octet-stream"
        )
        return StoredBlob(key=key, data=raw_bytes, media_type=media_type)

    async def exists(self, key: str) -> bool:
        """Check whether an object exists in Cloudflare R2 via head()."""
        head = await self._bucket.head(key)
        return head is not None
