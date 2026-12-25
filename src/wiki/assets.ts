/**
 * Direct headless/AI-native attachment upload, validation, raw retrieval helper,
 * and 7-day unreferenced orphan asset cleanup.
 */

import type { Principal } from "./auth/identity";
import {
  isAdminPrincipal,
  isEmailVerifiedPrincipal,
  unverifiedEmailMessage,
  utcNowIso,
} from "./auth/users";
import type { BlobStore } from "./blobs";
import { sha256Hex } from "./email-tokens";
import { type OperationResult, errResult, okResult } from "./operation-result";
import {
  DEFAULT_MAX_ASSET_SIZE_MB,
  DEFAULT_MCP_MAX_ASSET_SIZE_MB,
  type RuntimeSiteConfig,
} from "./storage/d1-user-settings-store";
import { ensureD1Migrations } from "./storage/migrations";
import type { EmailAssetStore, StoredAsset } from "./storage/types";

export const BYTES_PER_MB = 1024 * 1024;
export const ORPHAN_ASSET_RETENTION_DAYS = 7;

export const AI_VISION_IMAGE_MIME_TYPES = new Set<string>([
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

export const ALLOWED_ASSET_MIME_TYPES = new Set<string>([
  // Images
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
  "image/svg+xml",
  // Documents / Archives
  "application/pdf",
  "application/json",
  "application/xml",
  "application/yaml",
  "application/zip",
  "application/gzip",
  "application/x-tar",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  // Text / Logs / Code / Config
  "text/plain",
  "text/markdown",
  "text/csv",
  "text/yaml",
  "text/xml",
  "text/tab-separated-values",
]);

const DISALLOWED_MIME_TYPES = new Set<string>([
  "text/html",
  "application/xhtml+xml",
  "text/javascript",
  "application/javascript",
  "application/x-javascript",
  "application/x-msdownload",
  "application/x-msdos-program",
  "application/x-executable",
  "application/x-dosexec",
  "application/x-msi",
  "application/vnd.microsoft.portable-executable",
]);

const DISALLOWED_EXTENSIONS = new Set<string>([
  ".html",
  ".htm",
  ".xhtml",
  ".exe",
  ".dll",
  ".msi",
  ".bat",
  ".cmd",
  ".com",
  ".scr",
  ".vbs",
  ".hta",
  ".pif",
  ".cpl",
]);

const EXTENSION_TO_MIME: Record<string, string> = {
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
  ".svg": "image/svg+xml",
  ".pdf": "application/pdf",
  ".txt": "text/plain",
  ".md": "text/markdown",
  ".log": "text/plain",
  ".json": "application/json",
  ".yaml": "text/yaml",
  ".yml": "text/yaml",
  ".toml": "text/plain",
  ".ini": "text/plain",
  ".conf": "text/plain",
  ".csv": "text/csv",
  ".tsv": "text/tab-separated-values",
  ".xml": "application/xml",
  ".sql": "text/plain",
  ".py": "text/plain",
  ".ts": "text/plain",
  ".js": "text/plain",
  ".sh": "text/plain",
  ".diff": "text/plain",
  ".patch": "text/plain",
  ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  ".zip": "application/zip",
  ".gz": "application/gzip",
  ".tar": "application/x-tar",
};

const MIME_TO_DEFAULT_EXT: Record<string, string> = {
  "image/png": ".png",
  "image/jpeg": ".jpg",
  "image/webp": ".webp",
  "image/gif": ".gif",
  "image/svg+xml": ".svg",
  "application/pdf": ".pdf",
  "application/json": ".json",
  "application/xml": ".xml",
  "application/yaml": ".yaml",
  "application/zip": ".zip",
  "application/gzip": ".gz",
  "application/x-tar": ".tar",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
  "text/plain": ".txt",
  "text/markdown": ".md",
  "text/csv": ".csv",
  "text/yaml": ".yaml",
  "text/xml": ".xml",
  "text/tab-separated-values": ".tsv",
};

export interface EffectiveUploadLimits {
  readonly max_asset_size_mb: number;
  readonly max_asset_size_bytes: number;
  readonly mcp_max_asset_size_mb: number;
  readonly mcp_max_asset_size_bytes: number;
}

export function resolveUploadLimits(
  cfg?: Pick<RuntimeSiteConfig, "max_asset_size_mb" | "mcp_max_asset_size_mb"> | null,
): EffectiveUploadLimits {
  const maxMb = cfg?.max_asset_size_mb ?? DEFAULT_MAX_ASSET_SIZE_MB;
  const rawMcpMb = cfg?.mcp_max_asset_size_mb ?? DEFAULT_MCP_MAX_ASSET_SIZE_MB;
  const effectiveMcpMb = Math.min(rawMcpMb, maxMb);
  return {
    max_asset_size_mb: maxMb,
    max_asset_size_bytes: maxMb * BYTES_PER_MB,
    mcp_max_asset_size_mb: effectiveMcpMb,
    mcp_max_asset_size_bytes: effectiveMcpMb * BYTES_PER_MB,
  };
}

function normalizeMimeType(raw: string | null | undefined): string {
  if (!raw) return "";
  return raw.split(";")[0]?.trim().toLowerCase() ?? "";
}

function extractExtension(filename: string): string {
  const base = filename.split(/[/\\]/).pop() ?? "";
  const idx = base.lastIndexOf(".");
  if (idx <= 0 || idx === base.length - 1) return "";
  return base.slice(idx).toLowerCase();
}

export function sanitizeFilename(raw: string | null | undefined, mediaType = ""): string {
  const leaf = (raw ?? "").split(/[/\\]/).pop() ?? "";
  const cleaned = leaf
    .replace(/[\x00-\x1f\x7f"';\r\n]/g, "")
    .replace(/\.\.+/g, ".")
    .replace(/^\.+/, "")
    .trim()
    .slice(0, 180);
  if (cleaned && cleaned !== "." && cleaned !== "..") {
    return cleaned;
  }
  const fallbackExt = MIME_TO_DEFAULT_EXT[normalizeMimeType(mediaType)] ?? ".bin";
  return `upload${fallbackExt}`;
}

export function resolveAndValidateAssetType(
  rawFilename: string | null | undefined,
  rawMediaType: string | null | undefined,
): { ok: true; media_type: string; filename: string } | { ok: false; message: string } {
  const ext = extractExtension(rawFilename ?? "");
  if (ext && DISALLOWED_EXTENSIONS.has(ext)) {
    return {
      ok: false,
      message: `Disallowed file extension '${ext}'. Executable and HTML files cannot be uploaded as Memit assets.`,
    };
  }

  let mime = normalizeMimeType(rawMediaType);
  if (mime && DISALLOWED_MIME_TYPES.has(mime)) {
    return {
      ok: false,
      message: `Disallowed media type '${mime}'. Executable, script, and HTML types cannot be uploaded as Memit assets.`,
    };
  }

  if (!mime || mime === "application/octet-stream") {
    const inferred = ext ? EXTENSION_TO_MIME[ext] : undefined;
    if (inferred) {
      mime = inferred;
    } else {
      return {
        ok: false,
        message:
          `Unsupported or ambiguous file type (filename='${rawFilename ?? ""}', media_type='${rawMediaType ?? ""}'). ` +
          "Provide a supported media_type or a recognized safe extension (images, PDF, Office docs, archives, text/logs/configs).",
      };
    }
  }

  if (!ALLOWED_ASSET_MIME_TYPES.has(mime)) {
    return {
      ok: false,
      message: `Unsupported media type '${mime}'. Allowed types include images, PDF, Office docs, archives, and plain text/config/log formats.`,
    };
  }

  return {
    ok: true,
    media_type: mime,
    filename: sanitizeFilename(rawFilename, mime),
  };
}

export function buildFileTooLargeResult(
  actualBytes: number,
  limits: EffectiveUploadLimits,
): OperationResult {
  const actualMb = (actualBytes / BYTES_PER_MB).toFixed(2);
  return errResult(
    "file_too_large",
    413,
    `File size (${actualBytes} bytes, ~${actualMb} MB) exceeds the administrator's single-file upload limit of ${limits.max_asset_size_mb} MB (${limits.max_asset_size_bytes} bytes).`,
    {
      actual_bytes: actualBytes,
      max_bytes: limits.max_asset_size_bytes,
      max_mb: limits.max_asset_size_mb,
      mcp_max_bytes: limits.mcp_max_asset_size_bytes,
      mcp_max_mb: limits.mcp_max_asset_size_mb,
      guidance:
        `Inform the user that this file (~${actualMb} MB) exceeds the administrator's single-file upload limit (${limits.max_asset_size_mb} MB). ` +
        "Suggest compressing or splitting the file (for example, keeping only the relevant PDF pages or downscaling the image), " +
        "or asking the instance administrator to raise max_asset_size_mb in /admin.",
    },
  );
}

export function buildMcpSizeLimitExceededResult(
  actualBytes: number,
  limits: EffectiveUploadLimits,
  publicOrigin?: string,
): OperationResult {
  const actualMb = (actualBytes / BYTES_PER_MB).toFixed(2);
  const cleanOrigin = (publicOrigin ?? "").trim().replace(/\/+$/, "");
  const installerUrl = cleanOrigin ? `${cleanOrigin}/download/install_skill.py` : "/download/install_skill.py";
  const downloadUrl = cleanOrigin ? `${cleanOrigin}/download/skill.zip` : "/download/skill.zip";
  return errResult(
    "mcp_size_limit_exceeded",
    413,
    `File size (${actualBytes} bytes, ~${actualMb} MB) fits the site limit (${limits.max_asset_size_mb} MB) but exceeds the MCP inline upload limit of ${limits.mcp_max_asset_size_mb} MB (${limits.mcp_max_asset_size_bytes} bytes).`,
    {
      actual_bytes: actualBytes,
      mcp_max_bytes: limits.mcp_max_asset_size_bytes,
      mcp_max_mb: limits.mcp_max_asset_size_mb,
      max_bytes: limits.max_asset_size_bytes,
      max_mb: limits.max_asset_size_mb,
      guidance:
        `This file (~${actualMb} MB) fits the site's ${limits.max_asset_size_mb} MB limit but exceeds the ${limits.mcp_max_asset_size_mb} MB MCP inline transport limit. ` +
        `If you have a local shell, upload via skill/scripts/upload_asset.py (POST /api/v1/assets); if the Memit Skill is not installed yet, ask the user for confirmation and install it via ${installerUrl} (manual fallback: download ${downloadUrl}). ` +
        `Otherwise (web-only client or if auto-install fails), guide the user to compress/split the file under ${limits.mcp_max_asset_size_mb} MB, use email ingestion, download ${downloadUrl} manually, or ask the administrator to raise mcp_max_asset_size_mb in /admin.`,
    },
  );
}

export function decodeBase64Strict(raw: string): Uint8Array {
  const cleaned = raw.replace(/\s+/g, "");
  if (!cleaned) return new Uint8Array(0);
  if (!/^[A-Za-z0-9+/]*={0,2}$/.test(cleaned) || cleaned.length % 4 !== 0) {
    throw new Error("Invalid Base64 content.");
  }
  const binary = atob(cleaned);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

export async function uploadDirectAssetAuthorized(opts: {
  emailStore: EmailAssetStore;
  blobs: BlobStore;
  principal: Principal;
  data: Uint8Array;
  filename: string | null | undefined;
  mediaType: string | null | undefined;
  limits: EffectiveUploadLimits;
  channel: "http" | "mcp";
  publicOrigin?: string;
}): Promise<OperationResult> {
  if (!opts.principal.authenticated || !opts.principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication required.");
  }
  if (!isEmailVerifiedPrincipal(opts.principal)) {
    return errResult(
      "forbidden",
      403,
      unverifiedEmailMessage(opts.principal, "uploading attachments"),
    );
  }
  if (opts.data.byteLength === 0) {
    return errResult("validation_failed", 400, "Empty file (0 bytes) cannot be uploaded.");
  }
  if (opts.data.byteLength > opts.limits.max_asset_size_bytes) {
    return buildFileTooLargeResult(opts.data.byteLength, opts.limits);
  }
  if (opts.channel === "mcp" && opts.data.byteLength > opts.limits.mcp_max_asset_size_bytes) {
    return buildMcpSizeLimitExceededResult(opts.data.byteLength, opts.limits, opts.publicOrigin);
  }

  const typeCheck = resolveAndValidateAssetType(opts.filename, opts.mediaType);
  if (!typeCheck.ok) {
    return errResult("unsupported_media_type", 415, typeCheck.message);
  }

  const digest = await sha256Hex(opts.data);
  const assetId = `asset-${digest.slice(0, 16)}`;
  const blobKey = `originals/${digest}`;

  const existing = await opts.emailStore.getAssetBySha256(digest);
  const deduplicated = existing !== null;

  if (!(await opts.blobs.exists(blobKey))) {
    await opts.blobs.put(blobKey, opts.data, typeCheck.media_type);
  }

  const saved = await opts.emailStore.saveAsset({
    asset_id: assetId,
    sha256: digest,
    blob_key: blobKey,
    media_type: typeCheck.media_type,
    filename: typeCheck.filename,
    size_bytes: opts.data.byteLength,
    source_email_id: null,
    uploaded_by: opts.principal.actor_id,
    created_at: utcNowIso(),
  });

  return okResult(
    deduplicated ? "deduplicated" : "uploaded",
    deduplicated
      ? `Asset '${saved.asset_id}' already exists (deduplicated by SHA-256).`
      : `Uploaded asset '${saved.asset_id}' (${saved.size_bytes} bytes).`,
    {
      asset_id: saved.asset_id,
      filename: saved.filename,
      media_type: saved.media_type,
      size_bytes: saved.size_bytes,
      sha256: saved.sha256,
      deduplicated,
      max_bytes: opts.limits.max_asset_size_bytes,
      max_mb: opts.limits.max_asset_size_mb,
      mcp_max_bytes: opts.limits.mcp_max_asset_size_bytes,
      mcp_max_mb: opts.limits.mcp_max_asset_size_mb,
      retention_days: ORPHAN_ASSET_RETENTION_DAYS,
    },
    201,
  );
}

export function canReadDirectUnlinkedAsset(
  principal: Principal,
  asset: StoredAsset,
): boolean {
  if (!principal.authenticated || !principal.actor_id) return false;
  if (asset.source_email_id !== null) return false;
  if (isAdminPrincipal(principal)) return true;
  return Boolean(asset.uploaded_by && asset.uploaded_by === principal.actor_id);
}

export interface OrphanCleanupSummary {
  readonly scanned_count: number;
  readonly deleted_count: number;
  readonly retained_count: number;
  readonly deleted_asset_ids: readonly string[];
}

export async function cleanupOrphanAssets(opts: {
  db: D1Database;
  emailStore: EmailAssetStore;
  blobs: BlobStore;
  retentionDays?: number;
  nowIso?: string;
}): Promise<OrphanCleanupSummary> {
  const retentionDays = opts.retentionDays ?? ORPHAN_ASSET_RETENTION_DAYS;
  const nowDate = opts.nowIso ? new Date(opts.nowIso) : new Date();
  const cutoffDate = new Date(nowDate.getTime() - retentionDays * 24 * 60 * 60 * 1000);
  const cutoffIso = cutoffDate.toISOString().replace(/\.\d{3}Z$/, "Z");

  await ensureD1Migrations(opts.db);
  const candidates = await opts.emailStore.listExpiredDirectAssets(cutoffIso, 200);
  if (candidates.length === 0) {
    return {
      scanned_count: 0,
      deleted_count: 0,
      retained_count: 0,
      deleted_asset_ids: [],
    };
  }

  let retainedCount = 0;
  const deletedAssetIds: string[] = [];

  for (const asset of candidates) {
    const likePattern = `%${asset.asset_id}%`;
    const citedInRevision = await opts.db
      .prepare("SELECT 1 AS hit FROM page_revisions WHERE payload_json LIKE ? LIMIT 1")
      .bind(likePattern)
      .first<{ hit: number }>();
    if (citedInRevision) {
      retainedCount += 1;
      continue;
    }

    const citedInEmail = await opts.db
      .prepare(
        "SELECT 1 AS hit FROM pending_emails WHERE raw_asset_id = ? OR attachments_json LIKE ? LIMIT 1",
      )
      .bind(asset.asset_id, likePattern)
      .first<{ hit: number }>();
    if (citedInEmail) {
      retainedCount += 1;
      continue;
    }

    const blobRefCount = await opts.emailStore.countAssetsByBlobKey(asset.blob_key);
    if (blobRefCount <= 1) {
      await opts.blobs.delete(asset.blob_key);
    }
    const deleted = await opts.emailStore.deleteAsset(asset.asset_id);
    if (deleted) {
      deletedAssetIds.push(asset.asset_id);
    }
  }

  return {
    scanned_count: candidates.length,
    deleted_count: deletedAssetIds.length,
    retained_count: retainedCount,
    deleted_asset_ids: deletedAssetIds,
  };
}
