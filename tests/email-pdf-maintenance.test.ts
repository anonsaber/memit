import { describe, expect, it } from "vitest";
import { PDFDocument, StandardFonts } from "pdf-lib";
import {
  claimPendingEmailAuthorized,
  clearPendingEmailAuthorized,
  ingestRawEmail,
  listPendingEmailsAuthorized,
  retrieveOriginalAssetAuthorized,
  submitFromPendingEmail,
} from "../src/wiki/email-ingest.js";
import { extractPdfPages, parsePageLocator } from "../src/wiki/pdf-extract.js";
import { JmapMailSender } from "../src/wiki/jmap-mail.js";
import {
  inspectWikiHealth,
  runAndRecordHealthScan,
  runMaintenanceUpdate,
} from "../src/wiki/maintenance.js";
import { submitWikiVersion } from "../src/wiki/submission.js";
import {
  ADMIN_PRINCIPAL,
  RecordingJmapTransport,
  createTestHarness,
  makeValidPage,
} from "./helpers.js";

async function makeSamplePdf(): Promise<Uint8Array> {
  const doc = await PDFDocument.create();
  const font = await doc.embedFont(StandardFonts.Helvetica);
  const p1 = doc.addPage([400, 300]);
  p1.drawText("Page One: Memit Installation Guide", { x: 40, y: 200, size: 14, font });
  const p2 = doc.addPage([400, 300]);
  p2.drawText("Page Two: Run sudo dnf install epel-release", { x: 40, y: 200, size: 14, font });
  return doc.save();
}

describe("Email Ingestion, PDF Extraction, JMAP Mailer & Maintenance Health Scan", () => {
  it("parses PDF locator numbers and extracts individual PDF pages", async () => {
    expect(parsePageLocator("page 7")).toEqual([7, 7]);
    expect(parsePageLocator("p.12")).toEqual([12, 12]);
    expect(parsePageLocator("page 1-2")).toEqual([1, 2]);

    const pdfBytes = await makeSamplePdf();
    const extracted = await extractPdfPages(pdfBytes, "page 2");
    expect(extracted.start_page).toBe(2);
    expect(extracted.end_page).toBe(2);
    expect(extracted.total_pages).toBe(2);
    expect(extracted.extracted_pdf_bytes.length).toBeGreaterThan(100);
  });

  it("ingests raw RFC-5322 email, claims, submits idempotently, clears, and retrieves original asset", async () => {
    const h = await createTestHarness();
    const rawEml = new TextEncoder().encode(
      [
        "From: trusted@example.test",
        "To: wiki@memit.test",
        "Subject: Rocky Linux 9 EPEL Guide",
        "Message-ID: <msg-epel-001@example.test>",
        "Content-Type: text/plain; charset=utf-8",
        "",
        "Run sudo dnf install -y epel-release on Rocky Linux 9.",
      ].join("\r\n"),
    );

    const record = await ingestRawEmail({
      emailStore: h.emailStore,
      blobs: h.blobs,
      rawEml,
      envelopeFrom: "trusted@example.test",
      envelopeTo: "wiki@memit.test",
      allowedSenders: ["trusted@example.test"],
    });
    expect(record.status).toBe("pending");

    const listed = await listPendingEmailsAuthorized({
      storage: h.storage,
      emailStore: h.emailStore,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      includeCleared: false,
    });
    expect(listed.ok).toBe(true);
    expect((listed.data.emails as unknown[]).length).toBe(1);

    const claimed = await claimPendingEmailAuthorized({
      storage: h.storage,
      emailStore: h.emailStore,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      emailId: record.email_id,
    });
    expect(claimed.ok).toBe(true);

    const pageCitingEmail = makeValidPage({
      sources: [
        {
          id: "src-pdf-p7",
          kind: "email",
          ref: record.raw_asset_id,
          locator: "body",
        },
        {
          id: "src-obs-run1",
          kind: "observation",
          ref: "obs-2026-12-04-rocky9",
          locator: "2026-12-04T09:55:00Z",
        },
      ],
      attachments: [
        {
          asset_id: record.raw_asset_id,
          media_type: "message/rfc822",
          caption: "Original ingested email",
        },
      ],
      asset_blocks: [
        {
          id: "blk-pdf-asset",
          position: 3,
          asset_id: record.raw_asset_id,
          source_ids: ["src-pdf-p7"],
        },
      ],
    });

    const sub1 = await submitFromPendingEmail({
      storage: h.storage,
      emailStore: h.emailStore,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      emailId: record.email_id,
      idempotencyKey: "idem-key-1",
      page: pageCitingEmail,
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });
    expect(sub1.ok).toBe(true);

    // Idempotent replay returns same result without invoking reviewer again
    const callsBefore = h.reviewer.calls.length;
    const subReplay = await submitFromPendingEmail({
      storage: h.storage,
      emailStore: h.emailStore,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      emailId: record.email_id,
      idempotencyKey: "idem-key-1",
      page: pageCitingEmail,
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });
    expect(subReplay.ok).toBe(true);
    expect(h.reviewer.calls.length).toBe(callsBefore);

    const cleared = await clearPendingEmailAuthorized({
      storage: h.storage,
      emailStore: h.emailStore,
      blobs: h.blobs,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      emailId: record.email_id,
    });
    expect(cleared.ok).toBe(true);

    const retrieved = await retrieveOriginalAssetAuthorized({
      storage: h.storage,
      emailStore: h.emailStore,
      blobs: h.blobs,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      assetId: record.raw_asset_id,
      citingPageId: "page-epel-install",
      locator: null,
      extractPage: false,
    });
    expect(retrieved.ok).toBe(true);
  });

  it("sends outbound email via JMAP transport and runs health scan + metadata maintenance update", async () => {
    const transport = new RecordingJmapTransport();
    const mailer = new JmapMailSender({
      sessionUrl: "https://jmap.example.test/.well-known/jmap",
      username: "noreply@memit.test",
      password: "secret",
      fromEmail: "noreply@memit.test",
      transport,
    });
    await mailer.sendMail(
      "alice@example.test",
      "Verify your Memit account",
      "Click the link to verify.",
    );
    expect(transport.sentMessages.length).toBeGreaterThanOrEqual(1);

    const h = await createTestHarness();
    await submitWikiVersion({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: makeValidPage({ review_by: "2026-01-01" }),
      baseRevision: null,
      requestedReadRestricted: null,
      queryStore: h.queryStore,
    });

    const health = await inspectWikiHealth({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      asOfDate: "2026-12-11",
    });
    expect((health.past_review_by_pages as unknown[]).length).toBe(1);

    const run = await runAndRecordHealthScan({
      storage: h.storage,
      queryStore: h.queryStore,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      triggerSource: "test-cron",
      asOfDate: "2026-12-11",
      scanAll: true,
    });
    expect(run.past_review_by_count).toBe(1);

    // Metadata-only maintenance update enforces no factual fields changed and still runs automated review
    const callsBefore = h.reviewer.calls.length;
    const maint = await runMaintenanceUpdate({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: makeValidPage({
        revision: 2,
        tags: ["epel", "rocky-linux-9", "dnf", "maintained"],
        change_note: "Tag cleanup by maintenance.",
        update_reason: "元数据维护",
        review_by: "2026-01-01",
      }),
      baseRevision: 1,
      metadataOnly: true,
    });
    if (!maint.ok) throw new Error(`maint failed: ${maint.status} ${maint.message} ${JSON.stringify(maint.issues)}`);
    expect(maint.ok).toBe(true);
    expect(h.reviewer.calls.length).toBe(callsBefore + 1);

    // Factual change with metadataOnly=true must be rejected before review
    const badMaint = await runMaintenanceUpdate({
      storage: h.storage,
      reviewer: h.reviewer,
      principal: ADMIN_PRINCIPAL,
      sourceIp: "10.0.0.1",
      page: makeValidPage({
        revision: 3,
        summary: "Illegally changed summary under metadata_only=true.",
        change_note: "Should fail.",
        update_reason: "元数据维护",
        review_by: "2026-01-01",
      }),
      baseRevision: 2,
      metadataOnly: true,
    });
    expect(badMaint.ok).toBe(false);
    expect(badMaint.status).toBe("validation_failed");
  });
});
