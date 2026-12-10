"""Email ingestion, pending queue workflow, idempotent retries, and original asset retrieval.

# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
"""

from __future__ import annotations

import base64
import hashlib
import html
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from email import policy as email_policy
from email.parser import BytesParser
from email.utils import parseaddr
from typing import Any

from wiki.auth import Action, PageAccessContext, Principal, evaluate_access
from wiki.blobs import BlobStore
from wiki.review import ContentReviewer
from wiki.storage import (
    EmailAssetStore,
    IdempotencyRecord,
    PendingEmailRecord,
    QueryStore,
    StoredAsset,
    UserStore,
    WikiStorage,
)
from wiki.submission import OperationResult, SubmissionResult, submit_wiki_version
from wiki.vector_index import VectorIndex

PENDING_QUEUE_RESOURCE = PageAccessContext(
    page_id="__pending__",
    policy_ref="policy-pending-queue",
    categories=frozenset({"__system__"}),
    tags=frozenset({"__pending__"}),
    read_restricted=True,
)

MAX_RAW_EMAIL_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024


class EmailIngestionRejectedError(ValueError):
    """Raised when an incoming email violates sender allowlist or size limits."""


logger = logging.getLogger(__name__)


def _extract_email_address(raw_value: str) -> str:
    """Extract normalized lowercase email address from an envelope or header value."""
    _, addr = parseaddr(raw_value)
    return (addr or raw_value).strip().lower()


def is_sender_allowed(envelope_from: str, allowed_senders: Sequence[str]) -> bool:
    """Return True if allowed_senders is empty or envelope_from matches an email/domain entry."""
    patterns = [p.strip().lower() for p in allowed_senders if p.strip()]
    if not patterns:
        return True
    _, addr = parseaddr(envelope_from)
    sender = (addr or envelope_from).strip().lower()
    if not sender or "@" not in sender:
        return False
    domain = sender.split("@", 1)[1]
    for pattern in patterns:
        if pattern.startswith("@"):
            if domain == pattern[1:]:
                return True
        elif "@" in pattern:
            if sender == pattern:
                return True
        elif domain == pattern:
            return True
    return False


@dataclass(frozen=True)
class ParsedAttachment:
    """Single MIME attachment extracted from a raw email."""

    filename: str
    media_type: str
    data: bytes


@dataclass(frozen=True)
class ParsedEmail:
    """Structured fields extracted from a raw RFC-5322 MIME email."""

    message_id: str
    sender: str
    recipient: str
    subject: str
    text_body: str
    attachments: tuple[ParsedAttachment, ...]


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _decode_text_part(raw_part: bytes, charset: str | None) -> str:
    """Decode email text bytes safely, falling back to UTF-8 on unknown charsets."""
    encoding = charset or "utf-8"
    try:
        return raw_part.decode(encoding, errors="replace")
    except LookupError:
        return raw_part.decode("utf-8", errors="replace")


def _strip_html_tags(raw_html: str) -> str:
    """Extract readable plain text from an HTML-only email body."""
    cleaned = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw_html)
    cleaned = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6])>", "\n", cleaned)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return html.unescape(re.sub(r"[ \t]+", " ", cleaned)).strip()


def parse_raw_email(
    raw_bytes: bytes,
    envelope_from: str,
    envelope_to: str,
) -> ParsedEmail:
    """Parse a raw RFC-5322 MIME email into headers, plain text body, and attachments."""
    msg = BytesParser(policy=email_policy.default).parsebytes(raw_bytes)
    raw_msg_id = str(msg.get("Message-ID") or "").strip()
    message_id = raw_msg_id or f"<sha256-{_sha256_hex(raw_bytes)[:24]}@memit.local>"
    # Trust the SMTP/Cloudflare envelope sender (checked by EMAIL_ALLOWED_SENDERS)
    # rather than the spoofable RFC-5322 From header for attribution.
    env_addr = _extract_email_address(envelope_from)
    hdr_addr = _extract_email_address(str(msg.get("From") or ""))
    if env_addr and hdr_addr and env_addr != hdr_addr:
        logger.warning(
            "Email From header %r differs from verified envelope sender %r; using envelope sender.",
            hdr_addr,
            env_addr,
        )
    sender = env_addr or hdr_addr or "unknown-sender"
    recipient = str(msg.get("To") or envelope_to or "unknown-recipient").strip()
    subject = str(msg.get("Subject") or "(no subject)").strip()

    text_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[ParsedAttachment] = []

    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            disposition = str(part.get_content_disposition() or "").lower()
            filename = part.get_filename()
            media_type = part.get_content_type()
            payload = part.get_payload(decode=True)
            raw_part = bytes(payload) if isinstance(payload, bytes) else b""

            if disposition == "attachment" or filename:
                attachments.append(
                    ParsedAttachment(
                        filename=str(filename or f"attachment-{len(attachments) + 1}"),
                        media_type=media_type,
                        data=raw_part,
                    )
                )
            elif media_type == "text/plain":
                text_parts.append(_decode_text_part(raw_part, part.get_content_charset()))
            elif media_type == "text/html":
                html_parts.append(_decode_text_part(raw_part, part.get_content_charset()))
    else:
        payload = msg.get_payload(decode=True)
        raw_part = bytes(payload) if isinstance(payload, bytes) else b""
        decoded = _decode_text_part(raw_part, msg.get_content_charset())
        if msg.get_content_type() == "text/html":
            html_parts.append(decoded)
        else:
            text_parts.append(decoded)

    body_text = "\n\n".join(p.strip() for p in text_parts if p.strip())
    if not body_text and html_parts:
        body_text = "\n\n".join(_strip_html_tags(h) for h in html_parts if h.strip())

    return ParsedEmail(
        message_id=message_id,
        sender=sender,
        recipient=recipient,
        subject=subject,
        text_body=body_text,
        attachments=tuple(attachments),
    )


async def _store_immutable_asset(
    email_store: EmailAssetStore,
    blobs: BlobStore,
    data: bytes,
    media_type: str,
    filename: str,
    source_email_id: str,
    now_iso: str,
) -> StoredAsset:
    """Content-address and persist immutable original bytes in BlobStore and SQL."""
    digest = _sha256_hex(data)
    asset_id = f"asset-{digest[:16]}"
    blob_key = f"originals/{digest}"
    if not await blobs.exists(blob_key):
        await blobs.put(blob_key, data, media_type)
    asset = StoredAsset(
        asset_id=asset_id,
        sha256=digest,
        blob_key=blob_key,
        media_type=media_type,
        filename=filename,
        size_bytes=len(data),
        source_email_id=source_email_id,
        created_at=now_iso,
    )
    return await email_store.save_asset(asset)


async def ingest_raw_email(
    email_store: EmailAssetStore,
    blobs: BlobStore,
    raw_eml: bytes,
    envelope_from: str,
    envelope_to: str,
    allowed_senders: Sequence[str] = (),
    max_raw_bytes: int = MAX_RAW_EMAIL_BYTES,
    max_attachment_bytes: int = MAX_ATTACHMENT_BYTES,
) -> PendingEmailRecord:
    """Preserve raw email and all attachments in immutable storage and enqueue pending record.

    Idempotent on Message-ID so retried email deliveries never duplicate pending records.
    # [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
    """
    if not is_sender_allowed(envelope_from, allowed_senders):
        raise EmailIngestionRejectedError(
            f"Sender {envelope_from!r} is not in EMAIL_ALLOWED_SENDERS."
        )
    if len(raw_eml) > max_raw_bytes:
        raise EmailIngestionRejectedError(
            f"Raw email size {len(raw_eml)} exceeds limit of {max_raw_bytes} bytes."
        )
    parsed = parse_raw_email(raw_eml, envelope_from, envelope_to)
    for att in parsed.attachments:
        if len(att.data) > max_attachment_bytes:
            raise EmailIngestionRejectedError(
                f"Attachment {att.filename!r} size {len(att.data)} exceeds limit of {max_attachment_bytes} bytes."
            )
    now_iso = _utc_now_iso()
    email_id = f"email-{_sha256_hex(parsed.message_id.encode('utf-8'))[:16]}"

    raw_asset = await _store_immutable_asset(
        email_store=email_store,
        blobs=blobs,
        data=raw_eml,
        media_type="message/rfc822",
        filename=f"{email_id}.eml",
        source_email_id=email_id,
        now_iso=now_iso,
    )

    attachment_refs: list[dict[str, Any]] = []
    for att in parsed.attachments:
        stored_att = await _store_immutable_asset(
            email_store=email_store,
            blobs=blobs,
            data=att.data,
            media_type=att.media_type,
            filename=att.filename,
            source_email_id=email_id,
            now_iso=now_iso,
        )
        attachment_refs.append(
            {
                "asset_id": stored_att.asset_id,
                "filename": stored_att.filename,
                "media_type": stored_att.media_type,
                "size_bytes": stored_att.size_bytes,
                "sha256": stored_att.sha256,
            }
        )

    pending = PendingEmailRecord(
        email_id=email_id,
        message_id=parsed.message_id,
        sender=parsed.sender,
        recipient=parsed.recipient,
        subject=parsed.subject,
        received_at=now_iso,
        raw_asset_id=raw_asset.asset_id,
        text_body=parsed.text_body,
        attachments=tuple(attachment_refs),
        status="pending",
        claimed_by=None,
        claimed_at=None,
        submitted_page_id=None,
        submitted_revision=None,
        idempotency_key=None,
        cleared_at=None,
    )
    return await email_store.save_pending_email(pending)


def _serialize_pending(record: PendingEmailRecord) -> dict[str, Any]:
    return {
        "email_id": record.email_id,
        "message_id": record.message_id,
        "sender": record.sender,
        "envelope_sender": record.sender,
        "recipient": record.recipient,
        "subject": record.subject,
        "received_at": record.received_at,
        "raw_asset_id": record.raw_asset_id,
        "text_body": record.text_body,
        "attachments": list(record.attachments),
        "status": record.status,
        "claimed_by": record.claimed_by,
        "claimed_at": record.claimed_at,
        "submitted_page_id": record.submitted_page_id,
        "submitted_revision": record.submitted_revision,
        "idempotency_key": record.idempotency_key,
        "cleared_at": record.cleared_at,
    }


async def _authorize_pending_queue(
    storage: WikiStorage,
    principal: Principal,
    source_ip: str | None,
    action: Action,
) -> OperationResult | None:
    if not principal.authenticated or not principal.actor_id:
        return OperationResult(False, "unauthenticated", 401, "Authentication required.", {})
    rules = await storage.list_access_rules()
    decision = evaluate_access(rules, principal, action, PENDING_QUEUE_RESOURCE, source_ip)
    if not decision.allowed:
        return OperationResult(
            False, "forbidden", 403, f"Forbidden ({action.value} pending): {decision.reason}", {}
        )
    return None


async def list_pending_emails_authorized(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    principal: Principal,
    source_ip: str | None,
    include_cleared: bool,
) -> OperationResult:
    """List pending emails for an authorized processing agent."""
    denied = await _authorize_pending_queue(storage, principal, source_ip, Action.READ)
    if denied is not None:
        return denied
    records = await email_store.list_pending_emails(include_cleared=include_cleared)
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Found {len(records)} pending email(s).",
        data={"emails": [_serialize_pending(r) for r in records]},
    )


async def claim_pending_email_authorized(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    principal: Principal,
    source_ip: str | None,
    email_id: str,
) -> OperationResult:
    """Idempotently claim a pending email for an authorized agent."""
    denied = await _authorize_pending_queue(storage, principal, source_ip, Action.WRITE)
    if denied is not None:
        return denied

    existing = await email_store.get_pending_email(email_id)
    if existing is None:
        return OperationResult(False, "not_found", 404, f"Pending email {email_id!r} not found.", {})
    if existing.status == "cleared":
        return OperationResult(
            False, "already_cleared", 409, f"Pending email {email_id!r} is already cleared.", {}
        )
    if existing.status == "submitted":
        return OperationResult(
            ok=True,
            status="already_submitted",
            http_status=200,
            message=f"Pending email {email_id!r} already produced formal version {existing.submitted_page_id} rev {existing.submitted_revision}.",
            data={"email": _serialize_pending(existing)},
        )

    assert principal.actor_id is not None
    claimed = await email_store.claim_pending_email(email_id, principal.actor_id, _utc_now_iso())
    if claimed is None:
        return OperationResult(
            False,
            "claim_conflict",
            409,
            f"Pending email {email_id!r} is currently claimed by {existing.claimed_by!r}.",
            {},
        )
    return OperationResult(
        ok=True,
        status="claimed",
        http_status=200,
        message=f"Claimed pending email {email_id!r}.",
        data={"email": _serialize_pending(claimed)},
    )


async def submit_from_pending_email(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    reviewer: ContentReviewer,
    principal: Principal,
    source_ip: str | None,
    email_id: str,
    page: dict[str, Any],
    base_revision: int | None,
    requested_read_restricted: bool | None,
    idempotency_key: str,
    vector_index: VectorIndex | None = None,
    user_store: UserStore | None = None,
    query_store: QueryStore | None = None,
    confirm_new_page: bool = False,
) -> SubmissionResult:
    """Submit a formal Wiki version from a pending email with strict idempotency.

    Failed validation or LLM review leaves the pending email intact. Retried submissions
    using the same idempotency_key return the already-saved version without duplicates.
    When the sender is a registered user, the new page is owned by them; otherwise
    it is owned by the processing principal. The page actor_id stays the submitter.
    # [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
    """
    denied = await _authorize_pending_queue(storage, principal, source_ip, Action.WRITE)
    if denied is not None:
        return SubmissionResult(
            ok=False,
            status="unauthenticated" if denied.http_status == 401 else "forbidden",
            http_status=denied.http_status,
            message=denied.message,
            page_id=None,
            revision=None,
            read_restricted=None,
            review_by=None,
            issues=({"path": "$", "reason": denied.message},),
            review=None,
        )

    clean_key = idempotency_key.strip()
    if not clean_key:
        return SubmissionResult(
            ok=False,
            status="validation_failed",
            http_status=422,
            message="idempotency_key is required when submitting from a pending email.",
            page_id=None,
            revision=None,
            read_restricted=None,
            review_by=None,
            issues=({"path": "$.idempotency_key", "reason": "Must be a non-empty string."},),
            review=None,
        )

    # 1. Check idempotency record first to guarantee retried calls never duplicate versions.
    prior = await email_store.get_idempotency_record(clean_key)
    if prior is not None:
        return SubmissionResult(
            ok=True,
            status="saved",
            http_status=200,
            message=(
                f"Idempotent replay: already saved {prior.page_id} revision {prior.revision}."
            ),
            page_id=prior.page_id,
            revision=prior.revision,
            read_restricted=None,
            review_by=None,
            issues=(),
            review={"idempotent_replay": True},
        )

    pending = await email_store.get_pending_email(email_id)
    if pending is None:
        return SubmissionResult(
            ok=False,
            status="validation_failed",
            http_status=404,
            message=f"Pending email {email_id!r} not found.",
            page_id=None,
            revision=None,
            read_restricted=None,
            review_by=None,
            issues=({"path": "$.email_id", "reason": f"Pending email {email_id!r} not found."},),
            review=None,
        )

    if pending.claimed_by is not None and pending.claimed_by != principal.actor_id:
        return SubmissionResult(
            ok=False,
            status="forbidden",
            http_status=403,
            message=(
                f"Pending email {email_id!r} is claimed by {pending.claimed_by!r}; "
                f"caller {principal.actor_id!r} cannot submit it."
            ),
            page_id=None,
            revision=None,
            read_restricted=None,
            review_by=None,
            issues=(
                {
                    "path": "$.email_id",
                    "reason": f"Email is currently claimed by {pending.claimed_by!r}.",
                },
            ),
            review=None,
        )

    if pending.submitted_page_id is not None and pending.submitted_revision is not None:
        return SubmissionResult(
            ok=True,
            status="saved",
            http_status=200,
            message=(
                f"Pending email {email_id!r} was already submitted as "
                f"{pending.submitted_page_id} revision {pending.submitted_revision}."
            ),
            page_id=pending.submitted_page_id,
            revision=pending.submitted_revision,
            read_restricted=None,
            review_by=None,
            issues=(),
            review={"idempotent_replay": True},
        )

    # 1b. Resolve the page owner: when the sender is a registered user, the new
    # page belongs to them; otherwise it belongs to the processing principal.
    owner_actor_id: str | None = None
    if user_store is not None:
        sender_user = await user_store.get_user_by_email(pending.sender)
        if sender_user is not None and sender_user.status == "active" and sender_user.email_verified:
            owner_actor_id = sender_user.user_id

    # 2. Run the exact shared formal submission pipeline (auth, flat v1 checks, LLM review, save).
    result = await submit_wiki_version(
        storage=storage,
        reviewer=reviewer,
        principal=principal,
        source_ip=source_ip,
        page=page,
        base_revision=base_revision,
        requested_read_restricted=requested_read_restricted,
        vector_index=vector_index,
        owner_actor_id=owner_actor_id,
        query_store=query_store,
        confirm_new_page=confirm_new_page,
    )
    if not result.ok or result.page_id is None or result.revision is None:
        # Failure retains pending data untouched.
        return result

    assert principal.actor_id is not None
    await email_store.record_idempotency(
        IdempotencyRecord(
            idempotency_key=clean_key,
            page_id=result.page_id,
            revision=result.revision,
            actor_id=principal.actor_id,
            created_at=_utc_now_iso(),
        )
    )
    await email_store.mark_pending_submitted(
        email_id=email_id,
        page_id=result.page_id,
        revision=result.revision,
        idempotency_key=clean_key,
    )
    return result


async def clear_pending_email_authorized(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    blobs: BlobStore,
    principal: Principal,
    source_ip: str | None,
    email_id: str,
) -> OperationResult:
    """Clear a pending email ONLY after formal version save and evidence retrievability checks.

    Idempotent on retries; never deletes cited original assets or R2 blobs.
    # [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
    """
    denied = await _authorize_pending_queue(storage, principal, source_ip, Action.WRITE)
    if denied is not None:
        return denied

    pending = await email_store.get_pending_email(email_id)
    if pending is None:
        return OperationResult(False, "not_found", 404, f"Pending email {email_id!r} not found.", {})

    if pending.status == "cleared":
        return OperationResult(
            ok=True,
            status="cleared",
            http_status=200,
            message=f"Pending email {email_id!r} already cleared; cited originals remain retained.",
            data={
                "email_id": email_id,
                "submitted_page_id": pending.submitted_page_id,
                "submitted_revision": pending.submitted_revision,
                "retained_asset_ids": [
                    pending.raw_asset_id,
                    *(att["asset_id"] for att in pending.attachments),
                ],
            },
        )

    if pending.submitted_page_id is None or pending.submitted_revision is None:
        return OperationResult(
            False,
            "not_submitted",
            409,
            (
                f"Cannot clear pending email {email_id!r}: no formal Wiki version has been "
                "saved from it yet."
            ),
            {},
        )

    saved_page = await storage.get_revision(pending.submitted_page_id, pending.submitted_revision)
    if saved_page is None:
        return OperationResult(
            False,
            "missing_version",
            409,
            "Cannot clear pending email: linked formal revision is missing.",
            {},
        )

    # Verify every cited asset in the saved version and raw email is independently retrievable.
    cited_asset_ids: set[str] = {pending.raw_asset_id}
    for att in saved_page.get("attachments", []):
        cited_asset_ids.add(str(att["asset_id"]))
    for src in saved_page.get("sources", []):
        if src.get("kind") in {"file", "email"} and str(src.get("ref", "")).startswith("asset-"):
            cited_asset_ids.add(str(src["ref"]))

    missing_assets: list[str] = []
    for aid in sorted(cited_asset_ids):
        meta = await email_store.get_asset(aid)
        if meta is None or not await blobs.exists(meta.blob_key):
            missing_assets.append(aid)

    if missing_assets:
        return OperationResult(
            False,
            "evidence_unretrievable",
            409,
            f"Cannot clear pending email {email_id!r}: cited originals missing: {missing_assets}.",
            {"missing_asset_ids": missing_assets},
        )

    cleared_at = _utc_now_iso()
    await email_store.mark_pending_cleared(email_id, cleared_at)
    return OperationResult(
        ok=True,
        status="cleared",
        http_status=200,
        message=(
            f"Cleared pending email {email_id!r}; {len(cited_asset_ids)} cited original(s) "
            "verified and retained."
        ),
        data={
            "email_id": email_id,
            "cleared_at": cleared_at,
            "submitted_page_id": pending.submitted_page_id,
            "submitted_revision": pending.submitted_revision,
            "retained_asset_ids": sorted(cited_asset_ids),
        },
    )


async def retrieve_original_asset_authorized(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    blobs: BlobStore,
    principal: Principal,
    source_ip: str | None,
    asset_id: str,
    citing_page_id: str | None,
    locator: str | None,
    extract_page: bool = False,
) -> OperationResult:
    """Retrieve a retained original asset (or single extracted PDF page) with read permissions.

    # [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
    """
    rules = await storage.list_access_rules()
    if citing_page_id:
        page_state = await storage.get_page_state(citing_page_id)
        if page_state is None or page_state.deleted_at is not None:
            return OperationResult(
                False, "not_found", 404, f"Citing page {citing_page_id!r} not found.", {}
            )
        ctx = PageAccessContext(
            page_id=page_state.page_id,
            policy_ref=page_state.policy_ref,
            categories=frozenset(str(c) for c in page_state.latest_payload["categories"]),
            tags=frozenset(str(t) for t in page_state.latest_payload["tags"]),
            read_restricted=page_state.read_restricted,
        )
        decision = evaluate_access(rules, principal, Action.READ, ctx, source_ip)
        if not decision.allowed:
            return OperationResult(False, "forbidden", 403, f"Forbidden: {decision.reason}", {})

        # Prevent IDOR: verify the citing page actually references asset_id in attachments/sources
        # or was submitted from the email owning that original asset.
        cited_ids = {
            str(att.get("asset_id", "")) for att in page_state.latest_payload.get("attachments", [])
        } | {
            str(src.get("ref", ""))
            for src in page_state.latest_payload.get("sources", [])
            if src.get("kind") in {"file", "email"}
        }
        asset = await email_store.get_asset(asset_id)
        if asset is None:
            return OperationResult(False, "not_found", 404, f"Asset {asset_id!r} not found.", {})
        if asset_id not in cited_ids:
            linked_via_email = False
            if asset.source_email_id:
                pending = await email_store.get_pending_email(asset.source_email_id)
                if pending is not None and pending.submitted_page_id == citing_page_id:
                    linked_via_email = True
            if not linked_via_email:
                return OperationResult(
                    False,
                    "not_found",
                    404,
                    f"Asset {asset_id!r} is not cited by page {citing_page_id!r}.",
                    {},
                )
    else:
        denied = await _authorize_pending_queue(storage, principal, source_ip, Action.READ)
        if denied is not None:
            return denied
        asset = await email_store.get_asset(asset_id)
        if asset is None:
            return OperationResult(False, "not_found", 404, f"Asset {asset_id!r} not found.", {})

    blob = await blobs.get(asset.blob_key)
    if blob is None:
        return OperationResult(
            False, "not_found", 404, f"Blob payload for asset {asset_id!r} not found.", {}
        )

    if extract_page:
        if asset.media_type != "application/pdf":
            return OperationResult(
                False,
                "pdf_extract_failed",
                422,
                f"Page extraction requires application/pdf, got {asset.media_type!r}.",
                {},
            )
        if not locator:
            return OperationResult(
                False,
                "pdf_extract_failed",
                422,
                "locator (e.g. 'page 7' or '第7页') is required when extract_page=True.",
                {},
            )
        try:
            from wiki.pdf_extract import extract_pdf_pages  # lazy

            extracted = extract_pdf_pages(blob.data, locator)
        except Exception as exc:  # noqa: BLE001
            return OperationResult(
                False,
                "pdf_extract_failed",
                422,
                f"Failed to extract PDF page(s) for locator {locator!r}: {exc}",
                {},
            )
        return OperationResult(
            ok=True,
            status="ok",
            http_status=200,
            message=(
                f"Extracted page(s) {extracted.start_page}-{extracted.end_page} "
                f"of {extracted.total_pages} from PDF asset {asset_id!r}."
            ),
            data={
                "asset_id": asset.asset_id,
                "filename": asset.filename,
                "media_type": asset.media_type,
                "extracted": True,
                "extracted_pages": list(range(extracted.start_page, extracted.end_page + 1)),
                "original_page_count": extracted.total_pages,
                "extracted_text": extracted.extracted_text,
                "sha256": _sha256_hex(extracted.extracted_pdf_bytes),
                "original_sha256": asset.sha256,
                "size_bytes": len(extracted.extracted_pdf_bytes),
                "original_size_bytes": asset.size_bytes,
                "locator": locator,
                "content_base64": base64.b64encode(extracted.extracted_pdf_bytes).decode("ascii"),
            },
        )

    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Retrieved original asset {asset_id!r}.",
        data={
            "asset_id": asset.asset_id,
            "filename": asset.filename,
            "media_type": asset.media_type,
            "extracted": False,
            "sha256": asset.sha256,
            "size_bytes": asset.size_bytes,
            "locator": locator or "全文",
            "content_base64": base64.b64encode(blob.data).decode("ascii"),
        },
    )
