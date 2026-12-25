/**
 * Email ingestion, pending queue workflow, idempotent retries, and original asset retrieval.
 */

import PostalMime from "postal-mime";
import type { Principal } from "./auth/identity";
import { Action, type PageAccessContext, evaluateAccess } from "./auth/policy";
import { utcNowIso } from "./auth/users";
import { canReadDirectUnlinkedAsset } from "./assets";
import type { BlobStore } from "./blobs";
import { sha256Hex } from "./email-tokens";
import { type OperationResult, errResult, okResult } from "./operation-result";
import { extractPdfPages } from "./pdf-extract";
import type { ContentReviewer } from "./review";
import type {
  EmailAssetStore,
  IdempotencyRecord,
  PendingEmailRecord,
  QueryStore,
  StoredAsset,
  UserStore,
  WikiStorage,
} from "./storage/types";
import { type SubmissionResult, submitWikiVersion } from "./submission";
import type { VectorIndex } from "./vector-index";

export const PENDING_QUEUE_RESOURCE: PageAccessContext = {
  page_id: "__pending__",
  policy_ref: "policy-pending-queue",
  categories: new Set(["__system__"]),
  tags: new Set(["__pending__"]),
  read_restricted: true,
};

export const MAX_RAW_EMAIL_BYTES = 10 * 1024 * 1024;
export const MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024;

export class EmailIngestionRejectedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "EmailIngestionRejectedError";
  }
}

const STRICT_ADDR_SPEC_RE = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*$/i;

function extractEmailAddress(rawValue: string): string {
  const trimmed = rawValue.trim();
  if (!trimmed || /[\r\n]/.test(trimmed)) return "";
  let candidate = trimmed;
  if (trimmed.includes("<") || trimmed.includes(">")) {
    const angleMatch = /^[^<>]*<([^<>\s]+)>$/.exec(trimmed);
    if (!angleMatch) return "";
    candidate = angleMatch[1].trim();
  }
  const lower = candidate.toLowerCase();
  const parts = lower.split("@");
  if (parts.length !== 2 || !STRICT_ADDR_SPEC_RE.test(lower)) return "";
  return lower;
}

export function isSenderAllowed(envelopeFrom: string, allowedSenders: readonly string[]): boolean {
  const patterns = allowedSenders.map((p) => p.trim().toLowerCase()).filter(Boolean);
  if (patterns.length === 0) return false;
  const sender = extractEmailAddress(envelopeFrom);
  if (!sender) return false;
  if (patterns.includes("*")) return true;
  const domain = sender.split("@")[1];
  for (const pattern of patterns) {
    if (pattern.startsWith("@")) {
      if (domain === pattern.slice(1)) return true;
    } else if (pattern.includes("@")) {
      if (sender === pattern) return true;
    } else if (domain === pattern) {
      return true;
    }
  }
  return false;
}

export interface ParsedAttachment {
  readonly filename: string;
  readonly media_type: string;
  readonly data: Uint8Array;
}

export interface ParsedEmail {
  readonly message_id: string;
  readonly sender: string;
  readonly recipient: string;
  readonly subject: string;
  readonly text_body: string;
  readonly attachments: readonly ParsedAttachment[];
}

function stripHtmlTags(rawHtml: string): string {
  let cleaned = rawHtml.replace(/<(script|style)[^>]*>[\s\S]*?<\/\1>/gi, " ");
  cleaned = cleaned.replace(/<br\s*\/?>|<\/(p|div|li|tr|h[1-6])>/gi, "\n");
  cleaned = cleaned.replace(/<[^>]+>/g, " ");
  cleaned = cleaned
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'");
  return cleaned.replace(/[ \t]+/g, " ").trim();
}

function toBytes(content: ArrayBuffer | Uint8Array | string): Uint8Array {
  if (content instanceof Uint8Array) return content;
  if (typeof content === "string") return new TextEncoder().encode(content);
  return new Uint8Array(content);
}

function bytesToBase64(bytes: Uint8Array): string {
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const sub = bytes.subarray(i, i + chunkSize);
    binary += String.fromCharCode(...sub);
  }
  return btoa(binary);
}

export async function parseRawEmail(
  rawBytes: Uint8Array,
  envelopeFrom: string,
  envelopeTo: string,
): Promise<ParsedEmail> {
  const parser = new PostalMime();
  const parsed = await parser.parse(rawBytes);

  const rawMsgId = (parsed.messageId ?? "").trim();
  const messageId = rawMsgId || `<sha256-${(await sha256Hex(rawBytes)).slice(0, 24)}@memit.local>`;

  const envAddr = extractEmailAddress(envelopeFrom);
  const hdrAddr = extractEmailAddress(parsed.from?.address ?? "");
  if (envAddr && hdrAddr && envAddr !== hdrAddr) {
    console.warn(
      `Email From header '${hdrAddr}' differs from verified envelope sender '${envAddr}'; using envelope sender.`,
    );
  }
  const sender = envAddr || hdrAddr || "unknown-sender";

  const toHeader =
    parsed.to && parsed.to.length > 0
      ? parsed.to.map((t) => t.address ?? t.name ?? "").filter(Boolean).join(", ")
      : "";
  const recipient = (toHeader || envelopeTo || "unknown-recipient").trim();
  const subject = (parsed.subject ?? "").trim() || "(no subject)";

  let bodyText = (parsed.text ?? "").trim();
  if (!bodyText && parsed.html) {
    bodyText = stripHtmlTags(parsed.html);
  }

  const attachments: ParsedAttachment[] = (parsed.attachments ?? []).map((att, idx) => ({
    filename: (att.filename ?? "").trim() || `attachment-${idx + 1}`,
    media_type: (att.mimeType ?? "application/octet-stream").toLowerCase(),
    data: toBytes(att.content),
  }));

  return {
    message_id: messageId,
    sender,
    recipient,
    subject,
    text_body: bodyText,
    attachments,
  };
}

async function storeImmutableAsset(opts: {
  emailStore: EmailAssetStore;
  blobs: BlobStore;
  data: Uint8Array;
  mediaType: string;
  filename: string;
  sourceEmailId: string;
  nowIso: string;
}): Promise<StoredAsset> {
  const digest = await sha256Hex(opts.data);
  const assetId = `asset-${digest.slice(0, 16)}`;
  const blobKey = `originals/${digest}`;
  if (!(await opts.blobs.exists(blobKey))) {
    await opts.blobs.put(blobKey, opts.data, opts.mediaType);
  }
  const asset: StoredAsset = {
    asset_id: assetId,
    sha256: digest,
    blob_key: blobKey,
    media_type: opts.mediaType,
    filename: opts.filename,
    size_bytes: opts.data.byteLength,
    source_email_id: opts.sourceEmailId,
    created_at: opts.nowIso,
  };
  return opts.emailStore.saveAsset(asset);
}

export async function ingestRawEmail(opts: {
  emailStore: EmailAssetStore;
  blobs: BlobStore;
  rawEml: Uint8Array;
  envelopeFrom: string;
  envelopeTo: string;
  allowedSenders?: readonly string[];
  maxRawBytes?: number;
  maxAttachmentBytes?: number;
}): Promise<PendingEmailRecord> {
  const allowedSenders = opts.allowedSenders ?? [];
  const maxRawBytes = opts.maxRawBytes ?? MAX_RAW_EMAIL_BYTES;
  const maxAttachmentBytes = opts.maxAttachmentBytes ?? MAX_ATTACHMENT_BYTES;

  if (!isSenderAllowed(opts.envelopeFrom, allowedSenders)) {
    throw new EmailIngestionRejectedError(
      `Sender '${opts.envelopeFrom}' is not in EMAIL_ALLOWED_SENDERS.`,
    );
  }
  if (opts.rawEml.byteLength > maxRawBytes) {
    throw new EmailIngestionRejectedError(
      `Raw email size ${opts.rawEml.byteLength} exceeds limit of ${maxRawBytes} bytes.`,
    );
  }

  const parsed = await parseRawEmail(opts.rawEml, opts.envelopeFrom, opts.envelopeTo);
  for (const att of parsed.attachments) {
    if (att.data.byteLength > maxAttachmentBytes) {
      throw new EmailIngestionRejectedError(
        `Attachment '${att.filename}' size ${att.data.byteLength} exceeds limit of ${maxAttachmentBytes} bytes.`,
      );
    }
  }

  const nowIso = utcNowIso();
  const emailId = `email-${(await sha256Hex(parsed.message_id)).slice(0, 16)}`;

  const rawAsset = await storeImmutableAsset({
    emailStore: opts.emailStore,
    blobs: opts.blobs,
    data: opts.rawEml,
    mediaType: "message/rfc822",
    filename: `${emailId}.eml`,
    sourceEmailId: emailId,
    nowIso,
  });

  const attachmentRefs: Record<string, unknown>[] = [];
  for (const att of parsed.attachments) {
    const storedAtt = await storeImmutableAsset({
      emailStore: opts.emailStore,
      blobs: opts.blobs,
      data: att.data,
      mediaType: att.media_type,
      filename: att.filename,
      sourceEmailId: emailId,
      nowIso,
    });
    attachmentRefs.push({
      asset_id: storedAtt.asset_id,
      filename: storedAtt.filename,
      media_type: storedAtt.media_type,
      size_bytes: storedAtt.size_bytes,
      sha256: storedAtt.sha256,
    });
  }

  const pending: PendingEmailRecord = {
    email_id: emailId,
    message_id: parsed.message_id,
    sender: parsed.sender,
    recipient: parsed.recipient,
    subject: parsed.subject,
    received_at: nowIso,
    raw_asset_id: rawAsset.asset_id,
    text_body: parsed.text_body,
    attachments: attachmentRefs,
    status: "pending",
    claimed_by: null,
    claimed_at: null,
    submitted_page_id: null,
    submitted_revision: null,
    idempotency_key: null,
    cleared_at: null,
  };
  return opts.emailStore.savePendingEmail(pending);
}

function serializePending(record: PendingEmailRecord): Record<string, unknown> {
  return {
    email_id: record.email_id,
    message_id: record.message_id,
    sender: record.sender,
    envelope_sender: record.sender,
    recipient: record.recipient,
    subject: record.subject,
    received_at: record.received_at,
    raw_asset_id: record.raw_asset_id,
    text_body: record.text_body,
    attachments: [...record.attachments],
    status: record.status,
    claimed_by: record.claimed_by,
    claimed_at: record.claimed_at,
    submitted_page_id: record.submitted_page_id,
    submitted_revision: record.submitted_revision,
    idempotency_key: record.idempotency_key,
    cleared_at: record.cleared_at,
  };
}

async function authorizePendingQueue(
  storage: WikiStorage,
  principal: Principal,
  sourceIp: string | null,
  action: Action,
): Promise<OperationResult | null> {
  if (!principal.authenticated || !principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication required.");
  }
  const rules = await storage.listAccessRules();
  const decision = evaluateAccess(rules, principal, action, PENDING_QUEUE_RESOURCE, sourceIp);
  if (!decision.allowed) {
    return errResult("forbidden", 403, `Forbidden (${action} pending): ${decision.reason}`);
  }
  return null;
}

export async function listPendingEmailsAuthorized(opts: {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  principal: Principal;
  sourceIp: string | null;
  includeCleared: boolean;
}): Promise<OperationResult> {
  const denied = await authorizePendingQueue(
    opts.storage,
    opts.principal,
    opts.sourceIp,
    Action.READ,
  );
  if (denied) return denied;
  const records = await opts.emailStore.listPendingEmails(opts.includeCleared);
  return okResult("ok", `Found ${records.length} pending email(s).`, {
    emails: records.map(serializePending),
  });
}

export async function claimPendingEmailAuthorized(opts: {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  principal: Principal;
  sourceIp: string | null;
  emailId: string;
}): Promise<OperationResult> {
  const denied = await authorizePendingQueue(
    opts.storage,
    opts.principal,
    opts.sourceIp,
    Action.WRITE,
  );
  if (denied) return denied;

  const existing = await opts.emailStore.getPendingEmail(opts.emailId);
  if (!existing) {
    return errResult("not_found", 404, `Pending email '${opts.emailId}' not found.`);
  }
  if (existing.status === "cleared") {
    return errResult("already_cleared", 409, `Pending email '${opts.emailId}' is already cleared.`);
  }
  if (existing.status === "submitted") {
    return okResult(
      "already_submitted",
      `Pending email '${opts.emailId}' already produced formal version ${existing.submitted_page_id} rev ${existing.submitted_revision}.`,
      { email: serializePending(existing) },
    );
  }

  const claimed = await opts.emailStore.claimPendingEmail(
    opts.emailId,
    opts.principal.actor_id!,
    utcNowIso(),
  );
  if (!claimed) {
    return errResult(
      "claim_conflict",
      409,
      `Pending email '${opts.emailId}' is currently claimed by '${existing.claimed_by}'.`,
    );
  }
  return okResult("claimed", `Claimed pending email '${opts.emailId}'.`, {
    email: serializePending(claimed),
  });
}

export async function submitFromPendingEmail(opts: {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  reviewer: ContentReviewer;
  principal: Principal;
  sourceIp: string | null;
  emailId: string;
  page: Record<string, unknown>;
  baseRevision: number | null;
  requestedReadRestricted: boolean | null;
  idempotencyKey: string;
  vectorIndex?: VectorIndex | null;
  userStore?: UserStore | null;
  queryStore?: QueryStore | null;
  confirmNewPage?: boolean;
}): Promise<SubmissionResult> {
  const denied = await authorizePendingQueue(
    opts.storage,
    opts.principal,
    opts.sourceIp,
    Action.WRITE,
  );
  if (denied) {
    return {
      ok: false,
      status: denied.httpStatus === 401 ? "unauthenticated" : "forbidden",
      httpStatus: denied.httpStatus,
      message: denied.message,
      page_id: null,
      revision: null,
      read_restricted: null,
      review_by: null,
      issues: [{ path: "$", reason: denied.message }],
      review: null,
      similar_pages: [],
    };
  }

  const cleanKey = opts.idempotencyKey.trim();
  if (!cleanKey) {
    return {
      ok: false,
      status: "validation_failed",
      httpStatus: 422,
      message: "idempotency_key is required when submitting from a pending email.",
      page_id: null,
      revision: null,
      read_restricted: null,
      review_by: null,
      issues: [{ path: "$.idempotency_key", reason: "Must be a non-empty string." }],
      review: null,
      similar_pages: [],
    };
  }

  const prior = await opts.emailStore.getIdempotencyRecord(cleanKey);
  if (prior) {
    return {
      ok: true,
      status: "saved",
      httpStatus: 200,
      message: `Idempotent replay: already saved ${prior.page_id} revision ${prior.revision}.`,
      page_id: prior.page_id,
      revision: prior.revision,
      read_restricted: null,
      review_by: null,
      issues: [],
      review: { idempotent_replay: true },
      similar_pages: [],
    };
  }

  const pending = await opts.emailStore.getPendingEmail(opts.emailId);
  if (!pending) {
    return {
      ok: false,
      status: "validation_failed",
      httpStatus: 404,
      message: `Pending email '${opts.emailId}' not found.`,
      page_id: null,
      revision: null,
      read_restricted: null,
      review_by: null,
      issues: [{ path: "$.email_id", reason: `Pending email '${opts.emailId}' not found.` }],
      review: null,
      similar_pages: [],
    };
  }

  if (pending.claimed_by !== null && pending.claimed_by !== opts.principal.actor_id) {
    return {
      ok: false,
      status: "forbidden",
      httpStatus: 403,
      message: `Pending email '${opts.emailId}' is claimed by '${pending.claimed_by}'; caller '${opts.principal.actor_id}' cannot submit it.`,
      page_id: null,
      revision: null,
      read_restricted: null,
      review_by: null,
      issues: [
        {
          path: "$.email_id",
          reason: `Email is currently claimed by '${pending.claimed_by}'.`,
        },
      ],
      review: null,
      similar_pages: [],
    };
  }

  if (pending.submitted_page_id !== null && pending.submitted_revision !== null) {
    return {
      ok: true,
      status: "saved",
      httpStatus: 200,
      message: `Pending email '${opts.emailId}' was already submitted as ${pending.submitted_page_id} revision ${pending.submitted_revision}.`,
      page_id: pending.submitted_page_id,
      revision: pending.submitted_revision,
      read_restricted: null,
      review_by: null,
      issues: [],
      review: { idempotent_replay: true },
      similar_pages: [],
    };
  }

  let ownerActorId: string | null = null;
  if (opts.userStore) {
    const senderUser = await opts.userStore.getUserByEmail(pending.sender);
    if (senderUser && senderUser.status === "active" && senderUser.email_verified) {
      ownerActorId = senderUser.user_id;
    }
  }

  const result = await submitWikiVersion({
    storage: opts.storage,
    reviewer: opts.reviewer,
    principal: opts.principal,
    sourceIp: opts.sourceIp,
    page: opts.page,
    baseRevision: opts.baseRevision,
    requestedReadRestricted: opts.requestedReadRestricted,
    vectorIndex: opts.vectorIndex,
    ownerActorId,
    queryStore: opts.queryStore,
    confirmNewPage: opts.confirmNewPage,
  });
  if (!result.ok || result.page_id === null || result.revision === null) {
    return result;
  }

  const idemRecord: IdempotencyRecord = {
    idempotency_key: cleanKey,
    page_id: result.page_id,
    revision: result.revision,
    actor_id: opts.principal.actor_id!,
    created_at: utcNowIso(),
  };
  await opts.emailStore.recordIdempotency(idemRecord);
  await opts.emailStore.markPendingSubmitted(
    opts.emailId,
    result.page_id,
    result.revision,
    cleanKey,
  );
  return result;
}

export async function clearPendingEmailAuthorized(opts: {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  blobs: BlobStore;
  principal: Principal;
  sourceIp: string | null;
  emailId: string;
}): Promise<OperationResult> {
  const denied = await authorizePendingQueue(
    opts.storage,
    opts.principal,
    opts.sourceIp,
    Action.WRITE,
  );
  if (denied) return denied;

  const pending = await opts.emailStore.getPendingEmail(opts.emailId);
  if (!pending) {
    return errResult("not_found", 404, `Pending email '${opts.emailId}' not found.`);
  }
  if (pending.status === "cleared") {
    return okResult(
      "cleared",
      `Pending email '${opts.emailId}' already cleared; cited originals remain retained.`,
      {
        email_id: opts.emailId,
        submitted_page_id: pending.submitted_page_id,
        submitted_revision: pending.submitted_revision,
        retained_asset_ids: [
          pending.raw_asset_id,
          ...pending.attachments.map((att) => String(att.asset_id)),
        ],
      },
    );
  }

  if (pending.submitted_page_id === null || pending.submitted_revision === null) {
    return errResult(
      "not_submitted",
      409,
      `Cannot clear pending email '${opts.emailId}': no formal Wiki version has been saved from it yet.`,
    );
  }

  const savedPage = await opts.storage.getRevision(
    pending.submitted_page_id,
    pending.submitted_revision,
  );
  if (!savedPage) {
    return errResult(
      "missing_version",
      409,
      "Cannot clear pending email: linked formal revision is missing.",
    );
  }

  const citedAssetIds = new Set<string>([pending.raw_asset_id]);
  if (Array.isArray(savedPage.attachments)) {
    for (const att of savedPage.attachments) {
      if (typeof att === "object" && att !== null && "asset_id" in att) {
        citedAssetIds.add(String((att as Record<string, unknown>).asset_id));
      }
    }
  }
  if (Array.isArray(savedPage.sources)) {
    for (const src of savedPage.sources) {
      if (typeof src !== "object" || src === null) continue;
      const s = src as Record<string, unknown>;
      if ((s.kind === "file" || s.kind === "email") && String(s.ref ?? "").startsWith("asset-")) {
        citedAssetIds.add(String(s.ref));
      }
    }
  }

  const missingAssets: string[] = [];
  for (const aid of [...citedAssetIds].sort()) {
    const meta = await opts.emailStore.getAsset(aid);
    if (!meta || !(await opts.blobs.exists(meta.blob_key))) {
      missingAssets.push(aid);
    }
  }
  if (missingAssets.length > 0) {
    return errResult(
      "evidence_unretrievable",
      409,
      `Cannot clear pending email '${opts.emailId}': cited originals missing: ${JSON.stringify(missingAssets)}.`,
      { missing_asset_ids: missingAssets },
    );
  }

  const clearedAt = utcNowIso();
  await opts.emailStore.markPendingCleared(opts.emailId, clearedAt);
  return okResult(
    "cleared",
    `Cleared pending email '${opts.emailId}'; ${citedAssetIds.size} cited original(s) verified and retained.`,
    {
      email_id: opts.emailId,
      cleared_at: clearedAt,
      submitted_page_id: pending.submitted_page_id,
      submitted_revision: pending.submitted_revision,
      retained_asset_ids: [...citedAssetIds].sort(),
    },
  );
}

async function authorizeAndLoadAssetBlob(opts: {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  blobs: BlobStore;
  principal: Principal;
  sourceIp: string | null;
  assetId: string;
  citingPageId: string | null;
}): Promise<{ ok: true; asset: StoredAsset; data: Uint8Array } | { ok: false; error: OperationResult }> {
  const rules = await opts.storage.listAccessRules();
  let asset: StoredAsset | null;

  if (opts.citingPageId) {
    const pageState = await opts.storage.getPageState(opts.citingPageId);
    if (!pageState || pageState.deleted_at !== null) {
      return { ok: false, error: errResult("not_found", 404, `Citing page '${opts.citingPageId}' not found.`) };
    }
    const payload = pageState.latest_payload;
    const ctx: PageAccessContext = {
      page_id: pageState.page_id,
      policy_ref: pageState.policy_ref,
      categories: new Set(Array.isArray(payload.categories) ? payload.categories.map(String) : []),
      tags: new Set(Array.isArray(payload.tags) ? payload.tags.map(String) : []),
      read_restricted: pageState.read_restricted,
    };
    const decision = evaluateAccess(rules, opts.principal, Action.READ, ctx, opts.sourceIp);
    if (!decision.allowed) {
      return { ok: false, error: errResult("forbidden", 403, `Forbidden: ${decision.reason}`) };
    }

    const citedIds = new Set<string>();
    if (Array.isArray(payload.attachments)) {
      for (const att of payload.attachments) {
        if (typeof att === "object" && att !== null) {
          citedIds.add(String((att as Record<string, unknown>).asset_id ?? ""));
        }
      }
    }
    if (Array.isArray(payload.asset_blocks)) {
      for (const blk of payload.asset_blocks) {
        if (typeof blk === "object" && blk !== null) {
          citedIds.add(String((blk as Record<string, unknown>).asset_id ?? ""));
        }
      }
    }
    if (Array.isArray(payload.sources)) {
      for (const src of payload.sources) {
        if (typeof src !== "object" || src === null) continue;
        const s = src as Record<string, unknown>;
        if (s.kind === "file" || s.kind === "email") {
          citedIds.add(String(s.ref ?? ""));
        }
      }
    }

    asset = await opts.emailStore.getAsset(opts.assetId);
    if (!asset) {
      return { ok: false, error: errResult("not_found", 404, `Asset '${opts.assetId}' not found.`) };
    }
    let linkedViaEmail = false;
    if (asset.source_email_id) {
      const pending = await opts.emailStore.getPendingEmail(asset.source_email_id);
      if (pending && pending.submitted_page_id === opts.citingPageId) {
        linkedViaEmail = true;
      }
    }
    if (asset.source_email_id) {
      if (!linkedViaEmail) {
        const queueDecision = evaluateAccess(
          rules,
          opts.principal,
          Action.READ,
          PENDING_QUEUE_RESOURCE,
          opts.sourceIp,
        );
        if (!queueDecision.allowed || !citedIds.has(opts.assetId)) {
          return {
            ok: false,
            error: errResult(
              "not_found",
              404,
              `Asset '${opts.assetId}' is not linked to page '${opts.citingPageId}'.`,
            ),
          };
        }
      }
    } else if (!citedIds.has(opts.assetId)) {
      return {
        ok: false,
        error: errResult(
          "not_found",
          404,
          `Asset '${opts.assetId}' is not cited by page '${opts.citingPageId}'.`,
        ),
      };
    }
  } else {
    if (!opts.principal.authenticated || !opts.principal.actor_id) {
      return { ok: false, error: errResult("unauthenticated", 401, "Authentication required.") };
    }
    asset = await opts.emailStore.getAsset(opts.assetId);
    if (asset && canReadDirectUnlinkedAsset(opts.principal, asset)) {
      // Uploader or admin may read their direct-uploaded asset before it is cited on a page.
    } else {
      const denied = await authorizePendingQueue(
        opts.storage,
        opts.principal,
        opts.sourceIp,
        Action.READ,
      );
      if (denied) return { ok: false, error: denied };
      if (!asset) {
        return { ok: false, error: errResult("not_found", 404, `Asset '${opts.assetId}' not found.`) };
      }
    }
  }

  const blob = await opts.blobs.get(asset.blob_key);
  if (!blob) {
    return {
      ok: false,
      error: errResult("not_found", 404, `Blob payload for asset '${opts.assetId}' not found.`),
    };
  }
  return { ok: true, asset, data: blob.data };
}

export async function retrieveOriginalAssetBytesAuthorized(opts: {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  blobs: BlobStore;
  principal: Principal;
  sourceIp: string | null;
  assetId: string;
  citingPageId: string | null;
}): Promise<{ ok: true; asset: StoredAsset; data: Uint8Array } | { ok: false; error: OperationResult }> {
  return authorizeAndLoadAssetBlob(opts);
}

export async function retrieveOriginalAssetAuthorized(opts: {
  storage: WikiStorage;
  emailStore: EmailAssetStore;
  blobs: BlobStore;
  principal: Principal;
  sourceIp: string | null;
  assetId: string;
  citingPageId: string | null;
  locator: string | null;
  extractPage?: boolean;
}): Promise<OperationResult> {
  const loaded = await authorizeAndLoadAssetBlob(opts);
  if (!loaded.ok) return loaded.error;
  const { asset, data } = loaded;
  const blob = { data };

  if (opts.extractPage) {
    if (asset.media_type !== "application/pdf") {
      return errResult(
        "pdf_extract_failed",
        422,
        `Page extraction requires application/pdf, got '${asset.media_type}'.`,
      );
    }
    if (!opts.locator) {
      return errResult(
        "pdf_extract_failed",
        422,
        "locator (e.g. 'page 7' or '第7页') is required when extract_page=True.",
      );
    }
    try {
      const extracted = await extractPdfPages(blob.data, opts.locator);
      const pages: number[] = [];
      for (let p = extracted.start_page; p <= extracted.end_page; p++) pages.push(p);
      return okResult(
        "ok",
        `Extracted page(s) ${extracted.start_page}-${extracted.end_page} of ${extracted.total_pages} from PDF asset '${opts.assetId}'.`,
        {
          asset_id: asset.asset_id,
          filename: asset.filename,
          media_type: asset.media_type,
          extracted: true,
          extracted_pages: pages,
          original_page_count: extracted.total_pages,
          extracted_text: extracted.extracted_text,
          sha256: await sha256Hex(extracted.extracted_pdf_bytes),
          original_sha256: asset.sha256,
          size_bytes: extracted.extracted_pdf_bytes.byteLength,
          original_size_bytes: asset.size_bytes,
          locator: opts.locator,
          content_base64: bytesToBase64(extracted.extracted_pdf_bytes),
        },
      );
    } catch (err) {
      return errResult(
        "pdf_extract_failed",
        422,
        `Failed to extract PDF page(s) for locator '${opts.locator}': ${(err as Error).message}`,
      );
    }
  }

  return okResult("ok", `Retrieved original asset '${opts.assetId}'.`, {
    asset_id: asset.asset_id,
    filename: asset.filename,
    media_type: asset.media_type,
    extracted: false,
    sha256: asset.sha256,
    size_bytes: asset.size_bytes,
    locator: opts.locator || "全文",
    content_base64: bytesToBase64(blob.data),
  });
}
