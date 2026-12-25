import { describe, expect, it } from "vitest";
import { PDFDocument, StandardFonts } from "pdf-lib";
import { unzipSync } from "fflate";
import { cleanupOrphanAssets } from "../src/wiki/assets.js";
import { ingestRawEmail } from "../src/wiki/email-ingest.js";
import type { Principal } from "../src/wiki/auth/identity.js";
import {
  ADMIN_PRINCIPAL,
  EDITOR_PRINCIPAL,
  createTestHarness,
  makeValidPage,
} from "./helpers.js";

const UNVERIFIED_PRINCIPAL: Principal = {
  actor_id: "unverified-1",
  authenticated: true,
  roles: new Set(["editor"]),
  provider: "local",
  claims: { email: "unverified@memit.test", email_verified: false },
};

const OTHER_USER_PRINCIPAL: Principal = {
  actor_id: "user-2",
  authenticated: true,
  roles: new Set(["user"]),
  provider: "static",
  claims: { email: "user2@memit.test", email_verified: true },
};

// Minimal valid 1x1 PNG
const TINY_PNG_BASE64 =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==";

function base64ToBytes(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function bytesToBase64(bytes: Uint8Array): string {
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

async function makeTwoPagePdf(): Promise<Uint8Array> {
  const doc = await PDFDocument.create();
  const font = await doc.embedFont(StandardFonts.Helvetica);
  const p1 = doc.addPage([400, 300]);
  p1.drawText("Page 1: Overview", { x: 40, y: 200, size: 16, font });
  const p2 = doc.addPage([400, 300]);
  p2.drawText("Page 2: Exact port mapping", { x: 40, y: 200, size: 16, font });
  return doc.save();
}

async function mcpCall(
  app: Awaited<ReturnType<typeof createTestHarness>>["app"],
  toolName: string,
  args: Record<string, unknown>,
  token?: string,
) {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "application/json, text/event-stream",
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await app.request("/mcp", {
    method: "POST",
    headers,
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: { name: toolName, arguments: args },
    }),
  });
  expect(res.status).toBe(200);
  return (await res.json()) as {
    result: {
      isError?: boolean;
      content: Array<{ type: string; text?: string; data?: string; mimeType?: string }>;
      structuredContent?: Record<string, unknown>;
    };
  };
}

describe("Direct Asset Uploads, Admin Size Limits, AI-Native Vision & Orphan Cleanup", () => {
  it("supports HTTP raw binary and multipart uploads, auth/verified checks, dedup, type allowlist, and 413 file_too_large", async () => {
    const h = await createTestHarness({
      staticTokens: {
        "admin-token": ADMIN_PRINCIPAL,
        "editor-token": EDITOR_PRINCIPAL,
        "unverified-token": UNVERIFIED_PRINCIPAL,
        "user2-token": OTHER_USER_PRINCIPAL,
      },
    });

    const pngBytes = base64ToBytes(TINY_PNG_BASE64);

    // 1. Unauthenticated -> 401
    const unauth = await h.app.request("/api/v1/assets", {
      method: "POST",
      headers: { "Content-Type": "image/png", "X-Filename": "shot.png" },
      body: pngBytes,
    });
    expect(unauth.status).toBe(401);

    // 2. Unverified email -> 403
    const unverified = await h.app.request("/api/v1/assets", {
      method: "POST",
      headers: {
        Authorization: "Bearer unverified-token",
        "Content-Type": "image/png",
        "X-Filename": "shot.png",
      },
      body: pngBytes,
    });
    expect(unverified.status).toBe(403);

    // 3. Empty file -> 400
    const emptyRes = await h.app.request("/api/v1/assets", {
      method: "POST",
      headers: {
        Authorization: "Bearer editor-token",
        "Content-Type": "text/plain",
        "X-Filename": "empty.log",
      },
      body: new Uint8Array(0),
    });
    expect(emptyRes.status).toBe(400);

    // 4. Disallowed HTML & executable -> 415
    for (const [mime, name] of [
      ["text/html", "evil.html"],
      ["application/javascript", "script.txt"],
      ["application/octet-stream", "malware.exe"],
      ["text/plain", "page.htm"],
    ]) {
      const badRes = await h.app.request("/api/v1/assets", {
        method: "POST",
        headers: {
          Authorization: "Bearer editor-token",
          "Content-Type": mime,
          "X-Filename": name,
        },
        body: new TextEncoder().encode("payload"),
      });
      expect(badRes.status, `${mime}/${name}`).toBe(415);
    }

    // 5. Raw binary upload succeeds (201) + SHA-256 deduplication preserves original uploaded_by
    const upload1 = await h.app.request("/api/v1/assets", {
      method: "POST",
      headers: {
        Authorization: "Bearer editor-token",
        "Content-Type": "image/png",
        "X-Filename": "../nested/diagram.png",
      },
      body: pngBytes,
    });
    expect(upload1.status).toBe(201);
    const body1 = (await upload1.json()) as Record<string, unknown>;
    expect(body1.ok).toBe(true);
    expect(body1.status).toBe("uploaded");
    expect(body1.deduplicated).toBe(false);
    expect(body1.filename).toBe("diagram.png");
    expect(body1.media_type).toBe("image/png");
    expect(body1.size_bytes).toBe(pngBytes.byteLength);
    expect(body1.max_mb).toBe(5);
    expect(body1.retention_days).toBe(7);

    // Second upload of identical bytes by another user deduplicates without overwriting uploaded_by
    const upload2 = await h.app.request("/api/v1/assets", {
      method: "POST",
      headers: {
        Authorization: "Bearer user2-token",
        "Content-Type": "image/png",
        "X-Filename": "duplicate.png",
      },
      body: pngBytes,
    });
    expect(upload2.status).toBe(201);
    const body2 = (await upload2.json()) as Record<string, unknown>;
    expect(body2.deduplicated).toBe(true);
    expect(body2.asset_id).toBe(body1.asset_id);
    const storedAsset = await h.emailStore.getAsset(String(body1.asset_id));
    expect(storedAsset?.uploaded_by).toBe("editor-1");

    // 6. Multipart/form-data upload with MIME inferred from .log extension
    const form = new FormData();
    form.append("file", new File(["ERROR 502 upstream timeout\n"], "nginx.log", { type: "application/octet-stream" }));
    const mpRes = await h.app.request("/api/v1/assets", {
      method: "POST",
      headers: { Authorization: "Bearer editor-token" },
      body: form,
    });
    expect(mpRes.status).toBe(201);
    const mpBody = (await mpRes.json()) as Record<string, unknown>;
    expect(mpBody.ok).toBe(true);
    expect(mpBody.media_type).toBe("text/plain");
    expect(mpBody.filename).toBe("nginx.log");

    // 7. Oversized upload (> 1 MB after admin lowers limit to 1 MB) -> 413 file_too_large with guidance
    const set1Mb = await h.app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ max_asset_size_mb: 1 }),
    });
    expect(set1Mb.status).toBe(200);

    const bigBuf = new Uint8Array(1 * 1024 * 1024 + 128);
    bigBuf.fill(65);
    const tooBig = await h.app.request("/api/v1/assets", {
      method: "POST",
      headers: {
        Authorization: "Bearer editor-token",
        "Content-Type": "text/plain",
        "X-Filename": "huge.log",
      },
      body: bigBuf,
    });
    expect(tooBig.status).toBe(413);
    const tooBigJson = (await tooBig.json()) as Record<string, unknown>;
    expect(tooBigJson.ok).toBe(false);
    expect(tooBigJson.status).toBe("file_too_large");
    expect(tooBigJson.max_mb).toBe(1);
    expect(tooBigJson.max_bytes).toBe(1024 * 1024);
    expect(Number(tooBigJson.actual_bytes)).toBeGreaterThan(1024 * 1024);
    expect(String(tooBigJson.guidance)).toContain("1 MB");
    expect(String(tooBigJson.guidance)).toContain("max_asset_size_mb");
  });

  it("enforces GET /api/v1/assets/:asset_id?raw=true authorization and security headers (uploader, admin, page-cited, asset_blocks)", async () => {
    const h = await createTestHarness({
      staticTokens: {
        "admin-token": ADMIN_PRINCIPAL,
        "editor-token": EDITOR_PRINCIPAL,
        "user2-token": OTHER_USER_PRINCIPAL,
      },
    });

    const pngBytes = base64ToBytes(TINY_PNG_BASE64);
    const up = await h.app.request("/api/v1/assets", {
      method: "POST",
      headers: {
        Authorization: "Bearer editor-token",
        "Content-Type": "image/png",
        "X-Filename": "rack-photo.png",
      },
      body: pngBytes,
    });
    const { asset_id: assetId } = (await up.json()) as { asset_id: string };

    // Before citation: uploader can download raw
    const uploaderRaw = await h.app.request(`/api/v1/assets/${assetId}?raw=true`, {
      headers: { Authorization: "Bearer editor-token" },
    });
    expect(uploaderRaw.status).toBe(200);
    expect(uploaderRaw.headers.get("content-type")).toBe("image/png");
    expect(uploaderRaw.headers.get("content-disposition")).toBe('attachment; filename="rack-photo.png"');
    expect(uploaderRaw.headers.get("x-content-type-options")).toBe("nosniff");
    expect(uploaderRaw.headers.get("content-security-policy")).toBe("sandbox");
    expect(new Uint8Array(await uploaderRaw.arrayBuffer())).toEqual(pngBytes);

    // Before citation: admin can also download raw
    const adminRaw = await h.app.request(`/api/v1/assets/${assetId}?raw=true`, {
      headers: { Authorization: "Bearer admin-token" },
    });
    expect(adminRaw.status).toBe(200);

    // Before citation: another non-admin user is rejected (403) and anonymous is rejected (401)
    expect(
      (await h.app.request(`/api/v1/assets/${assetId}?raw=true`, {
        headers: { Authorization: "Bearer user2-token" },
      })).status,
    ).toBe(403);
    expect((await h.app.request(`/api/v1/assets/${assetId}?raw=true`)).status).toBe(401);

    // Cite the asset in a public page (attachments + sources + asset_blocks) -> anonymous can read with ?page_id=...&raw=true
    const page = makeValidPage({
      page_id: "page-rack-photo",
      attachments: [
        { asset_id: assetId, media_type: "image/png", caption: "Rack wiring photo" },
      ],
      sources: [
        { id: "src-obs-run1", kind: "observation", ref: "obs-rack-1", locator: "2026-12-04" },
      ],
      applicability_source_ids: ["src-obs-run1"],
      prerequisites: ["Rack access available. [^src-obs-run1]"],
      steps: ["#blk-install-cmd Inspect rack wiring. [^src-obs-run1]"],
      claims: ["[observation] #blk-install-cmd Photo captured on site. [^src-obs-run1]"],
      text_blocks: [
        { id: "blk-overview", position: 1, role: "summary", text: "Rack layout.", source_ids: ["src-obs-run1"] },
      ],
      code_blocks: [
        { id: "blk-install-cmd", position: 2, language: "bash", code: "echo ok", source_ids: ["src-obs-run1"] },
      ],
      asset_blocks: [
        { id: "blk-pdf-asset", position: 3, asset_id: assetId, source_ids: ["src-obs-run1"] },
      ],
    });
    const subRes = await h.app.request("/api/v1/pages/submit", {
      method: "POST",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ page, base_revision: null }),
    });
    expect(subRes.status).toBe(201);

    const publicRaw = await h.app.request(`/api/v1/assets/${assetId}?page_id=page-rack-photo&raw=true`);
    expect(publicRaw.status).toBe(200);
    expect(new Uint8Array(await publicRaw.arrayBuffer())).toEqual(pngBytes);

    // Restricted page citing the asset -> anonymous is blocked (403), admin can read (200)
    const restrictedPage = makeValidPage({
      page_id: "page-rack-private",
      title: "Private Rack Wiring Notes",
      summary: "Restricted rack wiring notes for internal ops.",
      search_phrases: ["private rack wiring", "restricted rack ops"],
      tags: ["private-rack", "internal-ops"],
      attachments: [
        { asset_id: assetId, media_type: "image/png", caption: "Private rack photo" },
      ],
      sources: [
        { id: "src-obs-run1", kind: "observation", ref: "obs-rack-priv", locator: "2026-12-04" },
      ],
      applicability_source_ids: ["src-obs-run1"],
      prerequisites: ["Internal ops role required. [^src-obs-run1]"],
      steps: ["#blk-install-cmd Verify private rack port mapping. [^src-obs-run1]"],
      claims: ["[observation] #blk-install-cmd Private photo captured on site. [^src-obs-run1]"],
      text_blocks: [
        { id: "blk-overview", position: 1, role: "summary", text: "Private rack layout.", source_ids: ["src-obs-run1"] },
      ],
      code_blocks: [
        { id: "blk-install-cmd", position: 2, language: "bash", code: "echo private", source_ids: ["src-obs-run1"] },
      ],
      asset_blocks: [
        { id: "blk-pdf-asset", position: 3, asset_id: assetId, source_ids: ["src-obs-run1"] },
      ],
    });
    const privSub = await h.app.request("/api/v1/pages/submit", {
      method: "POST",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ page: restrictedPage, base_revision: null, read_restricted: true, confirm_new_page: true }),
    });
    expect(privSub.status).toBe(201);
    expect(
      (await h.app.request(`/api/v1/assets/${assetId}?page_id=page-rack-private&raw=true`)).status,
    ).toBe(403);
    expect(
      (await h.app.request(`/api/v1/assets/${assetId}?page_id=page-rack-private&raw=true`, {
        headers: { Authorization: "Bearer admin-token" },
      })).status,
    ).toBe(200);

    // Default JSON mode remains backward compatible
    const publicJson = await h.app.request(`/api/v1/assets/${assetId}?page_id=page-rack-photo`);
    expect(publicJson.status).toBe(200);
    const jsonPayload = (await publicJson.json()) as Record<string, unknown>;
    expect(jsonPayload.ok).toBe(true);
    expect(jsonPayload.content_base64).toBe(TINY_PNG_BASE64);
  });

  it("manages max_asset_size_mb (1..50, default 5) and mcp_max_asset_size_mb (1..10, default 2) in /admin and get_wiki_contract", async () => {
    const h = await createTestHarness({
      envOverrides: { bootstrap_admin_emails: ["founder@memit.test"] },
    });

    // 1. /admin HTML exposes both numeric inputs in EN and ZH
    const adminEn = await (await h.app.request("/admin?lang=en")).text();
    expect(adminEn).toContain('id="maxAssetSizeMb"');
    expect(adminEn).toContain('id="mcpMaxAssetSizeMb"');
    const adminZh = await (await h.app.request("/admin?lang=zh")).text();
    expect(adminZh).toContain('id="maxAssetSizeMb"');
    expect(adminZh).toContain('id="mcpMaxAssetSizeMb"');

    // 2. Defaults via GET /api/v1/admin/settings and MCP get_wiki_contract
    const get1 = await h.app.request("/api/v1/admin/settings", {
      headers: { Authorization: "Bearer admin-token" },
    });
    expect(get1.status).toBe(200);
    const s1 = (await get1.json()) as Record<string, unknown>;
    expect(s1.max_asset_size_mb).toBe(5);
    expect(s1.max_asset_size_bytes).toBe(5 * 1024 * 1024);
    expect(s1.mcp_max_asset_size_mb).toBe(2);
    expect(s1.mcp_max_asset_size_bytes).toBe(2 * 1024 * 1024);

    const contract1 = await mcpCall(h.app, "get_wiki_contract", {});
    const c1 = JSON.parse(contract1.result.content[0].text!) as Record<string, unknown>;
    expect(c1.field_count).toBe(37);
    expect(c1.max_asset_size_mb).toBe(5);
    expect(c1.max_asset_size_bytes).toBe(5 * 1024 * 1024);
    expect(c1.mcp_max_asset_size_mb).toBe(2);
    expect(c1.mcp_max_asset_size_bytes).toBe(2 * 1024 * 1024);
    expect(c1.orphan_asset_retention_days).toBe(7);
    expect(c1.skill_download_url).toBe("https://memit.test/download/skill.zip");
    expect(c1.skill_installer_url).toBe("https://memit.test/download/install_skill.py");
    expect(String(c1.skill_install_guidance)).toContain("install_skill.py");
    expect(String(c1.skill_install_guidance)).toContain("skill.zip");

    // 3. Invalid ranges -> 400
    for (const badBody of [
      { max_asset_size_mb: 0 },
      { max_asset_size_mb: 51 },
      { max_asset_size_mb: "abc" },
      { max_asset_size_mb: 3.5 },
      { mcp_max_asset_size_mb: 0 },
      { mcp_max_asset_size_mb: 11 },
      { mcp_max_asset_size_mb: "xyz" },
    ]) {
      const bad = await h.app.request("/api/v1/admin/settings", {
        method: "PUT",
        headers: {
          Authorization: "Bearer admin-token",
          "Content-Type": "application/json",
        },
        body: JSON.stringify(badBody),
      });
      expect(bad.status, JSON.stringify(badBody)).toBe(400);
    }

    // 4. Valid update -> reflected in GET /admin/settings and get_wiki_contract
    const putOk = await h.app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ max_asset_size_mb: 12, mcp_max_asset_size_mb: 4 }),
    });
    expect(putOk.status).toBe(200);
    const s2 = (await putOk.json()) as Record<string, unknown>;
    expect(s2.max_asset_size_mb).toBe(12);
    expect(s2.mcp_max_asset_size_mb).toBe(4);

    // 5. Effective MCP limit is capped by max_asset_size_mb when max < mcp_max
    await h.app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ max_asset_size_mb: 2, mcp_max_asset_size_mb: 5 }),
    });
    const contract2 = await mcpCall(h.app, "get_wiki_contract", {});
    const c2 = JSON.parse(contract2.result.content[0].text!) as Record<string, unknown>;
    expect(c2.max_asset_size_mb).toBe(2);
    expect(c2.mcp_max_asset_size_mb).toBe(2);
    expect(c2.mcp_max_asset_size_bytes).toBe(2 * 1024 * 1024);
  });

  it("supports MCP upload_asset (Base64 & text, size limits) and AI-native image vision + PDF extraction in get_original_asset", async () => {
    const h = await createTestHarness();

    // 1. Upload PNG via MCP content_base64
    const upPng = await mcpCall(
      h.app,
      "upload_asset",
      {
        filename: "topology.png",
        media_type: "image/png",
        content_base64: TINY_PNG_BASE64,
      },
      "admin-token",
    );
    expect(upPng.result.isError).toBeFalsy();
    const pngMeta = JSON.parse(upPng.result.content[0].text!) as Record<string, unknown>;
    expect(pngMeta.ok).toBe(true);
    expect(pngMeta.media_type).toBe("image/png");
    const pngAssetId = String(pngMeta.asset_id);

    // 2. Retrieve PNG via MCP get_original_asset -> returns text metadata + native image block!
    const getImg = await mcpCall(
      h.app,
      "get_original_asset",
      { asset_id: pngAssetId },
      "admin-token",
    );
    expect(getImg.result.isError).toBeFalsy();
    expect(getImg.result.content.length).toBe(2);
    expect(getImg.result.content[0].type).toBe("text");
    const textMeta = JSON.parse(getImg.result.content[0].text!) as Record<string, unknown>;
    expect(textMeta.asset_id).toBe(pngAssetId);
    expect(textMeta.content_base64).toBeUndefined();
    expect(getImg.result.content[1]).toEqual({
      type: "image",
      data: TINY_PNG_BASE64,
      mimeType: "image/png",
    });

    // 3. Upload text log via MCP content_text
    const upLog = await mcpCall(
      h.app,
      "upload_asset",
      {
        filename: "crash.log",
        content_text: "2026-12-25 OOM killed worker\n",
      },
      "admin-token",
    );
    expect(upLog.result.isError).toBeFalsy();
    const logMeta = JSON.parse(upLog.result.content[0].text!) as Record<string, unknown>;
    expect(logMeta.media_type).toBe("text/plain");

    // 4. Upload 2-page PDF via MCP and verify PDF page extraction still works
    const pdfBytes = await makeTwoPagePdf();
    const upPdf = await mcpCall(
      h.app,
      "upload_asset",
      {
        filename: "manual.pdf",
        content_base64: bytesToBase64(pdfBytes),
      },
      "admin-token",
    );
    expect(upPdf.result.isError).toBeFalsy();
    const pdfAssetId = String((JSON.parse(upPdf.result.content[0].text!) as Record<string, unknown>).asset_id);
    const getPdfPage = await mcpCall(
      h.app,
      "get_original_asset",
      { asset_id: pdfAssetId, locator: "page 2", extract_page: true },
      "admin-token",
    );
    expect(getPdfPage.result.isError).toBeFalsy();
    expect(getPdfPage.result.content.length).toBe(1);
    const pdfExtracted = JSON.parse(getPdfPage.result.content[0].text!) as Record<string, unknown>;
    expect(pdfExtracted.extracted).toBe(true);
    expect(pdfExtracted.extracted_pages).toEqual([2]);

    // 5. MCP limit enforcement: default site=5 MB, mcp=2 MB -> set mcp=1 MB, upload 1.2 MB -> mcp_size_limit_exceeded
    await h.app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ max_asset_size_mb: 5, mcp_max_asset_size_mb: 1 }),
    });
    const midText = "A".repeat(1 * 1024 * 1024 + 5000);
    const mcpOver = await mcpCall(
      h.app,
      "upload_asset",
      { filename: "medium.log", content_text: midText },
      "admin-token",
    );
    expect(mcpOver.result.isError).toBe(true);
    const mcpOverJson = JSON.parse(mcpOver.result.content[0].text!) as Record<string, unknown>;
    expect(mcpOverJson.status).toBe("mcp_size_limit_exceeded");
    expect(mcpOverJson.mcp_max_mb).toBe(1);
    expect(mcpOverJson.max_mb).toBe(5);
    expect(String(mcpOverJson.guidance)).toContain("upload_asset.py");
    expect(String(mcpOverJson.guidance)).toContain("install_skill.py");
    expect(String(mcpOverJson.guidance)).toContain("skill.zip");

    // 6. Exceeding site limit (set site=1 MB, mcp=1 MB, upload 1.2 MB) -> file_too_large
    await h.app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ max_asset_size_mb: 1, mcp_max_asset_size_mb: 1 }),
    });
    const siteOver = await mcpCall(
      h.app,
      "upload_asset",
      { filename: "too-big.log", content_text: midText },
      "admin-token",
    );
    expect(siteOver.result.isError).toBe(true);
    const siteOverJson = JSON.parse(siteOver.result.content[0].text!) as Record<string, unknown>;
    expect(siteOverJson.status).toBe("file_too_large");
    expect(siteOverJson.max_mb).toBe(1);
  });

  it("cleans up expired unreferenced direct uploads after 7 days while preserving recent, cited, and email assets", async () => {
    const h = await createTestHarness();

    // 1. Expired unreferenced direct upload (10 days old) -> SHOULD BE DELETED
    await h.blobs.put("originals/sha-orphan-old", new TextEncoder().encode("old orphan"), "text/plain");
    await h.emailStore.saveAsset({
      asset_id: "asset-orphan-old",
      sha256: "sha-orphan-old",
      blob_key: "originals/sha-orphan-old",
      media_type: "text/plain",
      filename: "old-orphan.log",
      size_bytes: 10,
      source_email_id: null,
      uploaded_by: "admin-1",
      created_at: "2026-12-10T00:00:00Z",
    });

    // 2. Recent unreferenced direct upload (2 days old) -> KEEP
    await h.blobs.put("originals/sha-orphan-new", new TextEncoder().encode("new orphan"), "text/plain");
    await h.emailStore.saveAsset({
      asset_id: "asset-orphan-new",
      sha256: "sha-orphan-new",
      blob_key: "originals/sha-orphan-new",
      media_type: "text/plain",
      filename: "new-orphan.log",
      size_bytes: 10,
      source_email_id: null,
      uploaded_by: "admin-1",
      created_at: "2026-12-23T00:00:00Z",
    });

    // 3. Expired direct upload CITED by a saved page -> KEEP
    await h.blobs.put("originals/sha-cited-old", new TextEncoder().encode("cited"), "application/pdf");
    await h.emailStore.saveAsset({
      asset_id: "asset-manual-pdf",
      sha256: "sha-cited-old",
      blob_key: "originals/sha-cited-old",
      media_type: "application/pdf",
      filename: "manual.pdf",
      size_bytes: 5,
      source_email_id: null,
      uploaded_by: "admin-1",
      created_at: "2026-12-01T00:00:00Z",
    });
    const subRes = await h.app.request("/api/v1/pages/submit", {
      method: "POST",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ page: makeValidPage(), base_revision: null }),
    });
    expect(subRes.status).toBe(201);

    // 4. Expired email-ingested asset -> KEEP (source_email_id IS NOT NULL)
    const rawEml = new TextEncoder().encode(
      "From: trusted@example.test\r\nTo: wiki@memit.test\r\nSubject: Old Note\r\nMessage-ID: <old-1@example.test>\r\n\r\nHello\r\n",
    );
    const pending = await ingestRawEmail({
      emailStore: h.emailStore,
      blobs: h.blobs,
      rawEml,
      envelopeFrom: "trusted@example.test",
      envelopeTo: "wiki@memit.test",
      allowedSenders: ["trusted@example.test"],
    });
    await h.db
      .prepare("UPDATE assets SET created_at = '2026-12-01T00:00:00Z' WHERE asset_id = ?")
      .bind(pending.raw_asset_id)
      .run();

    // Run cleanup as of 2026-12-25T00:00:00Z (cutoff = 2026-12-18T00:00:00Z)
    const summary = await cleanupOrphanAssets({
      db: h.db,
      emailStore: h.emailStore,
      blobs: h.blobs,
      retentionDays: 7,
      nowIso: "2026-12-25T00:00:00Z",
    });

    expect(summary.scanned_count).toBe(2);
    expect(summary.deleted_count).toBe(1);
    expect(summary.retained_count).toBe(1);
    expect(summary.deleted_asset_ids).toEqual(["asset-orphan-old"]);

    expect(await h.emailStore.getAsset("asset-orphan-old")).toBeNull();
    expect(await h.blobs.exists("originals/sha-orphan-old")).toBe(false);

    expect(await h.emailStore.getAsset("asset-orphan-new")).not.toBeNull();
    expect(await h.blobs.exists("originals/sha-orphan-new")).toBe(true);

    expect(await h.emailStore.getAsset("asset-manual-pdf")).not.toBeNull();
    expect(await h.blobs.exists("originals/sha-cited-old")).toBe(true);

    expect(await h.emailStore.getAsset(pending.raw_asset_id)).not.toBeNull();
  });

  it("bundles skill/scripts/upload_asset.py and install_skill.py in /download/skill.zip", async () => {
    const h = await createTestHarness();
    const res = await h.app.request("/download/skill.zip");
    expect(res.status).toBe(200);
    const files = unzipSync(new Uint8Array(await res.arrayBuffer()));
    const uploadScriptKey = Object.keys(files).find((k) => k.endsWith("scripts/upload_asset.py"));
    expect(uploadScriptKey).toBeTruthy();
    const scriptText = new TextDecoder().decode(files[uploadScriptKey!]);
    expect(scriptText).toContain("memit-upload/1.0");
    expect(scriptText).toContain("/api/v1/assets");

    const installScriptKey = Object.keys(files).find((k) => k.endsWith("scripts/install_skill.py"));
    expect(installScriptKey).toBeTruthy();
    const installText = new TextDecoder().decode(files[installScriptKey!]);
    expect(installText).toContain("memit-install/1.0");
    expect(installText).toContain("/download/skill.zip");
  });
});
