/**
 * Single-page/range PDF extraction backed by pdf-lib (page slicing) + unpdf (text extraction).
 */

import { PDFDocument } from "pdf-lib";
import { extractText, getDocumentProxy } from "unpdf";

const PAGE_LOCATOR_RE =
  /(?:pages?|p\.?|第)\s*(?<start>\d+)(?:\s*(?:-|–|—|~|to|至)\s*(?<end>\d+))?\s*(?:页)?/i;

export const MAX_PDF_BYTES = 10 * 1024 * 1024;
export const MAX_PDF_PAGE_SPAN = 10;
export const MAX_EXTRACTED_TEXT_CHARS = 200_000;

export interface PdfPageExtraction {
  readonly extracted_pdf_bytes: Uint8Array;
  readonly start_page: number;
  readonly end_page: number;
  readonly total_pages: number;
  readonly extracted_text: string;
}

export function parsePageLocator(locator: string): [number, number] | null {
  const match = PAGE_LOCATOR_RE.exec(locator.trim());
  if (!match || !match.groups) return null;
  const start = Number(match.groups.start);
  const end = match.groups.end ? Number(match.groups.end) : start;
  if (!Number.isInteger(start) || !Number.isInteger(end) || start < 1 || end < start) {
    return null;
  }
  return [start, end];
}

export async function extractPdfPages(
  pdfBytes: Uint8Array,
  locator: string,
): Promise<PdfPageExtraction> {
  const pageRange = parsePageLocator(locator);
  if (!pageRange) {
    throw new Error(
      `Locator '${locator}' does not specify a valid page number (expected e.g. 'page 7' or '第7页').`,
    );
  }
  const [startPage, endPage] = pageRange;
  if (pdfBytes.byteLength > MAX_PDF_BYTES) {
    throw new Error(`PDF exceeds maximum allowed size (${MAX_PDF_BYTES} bytes).`);
  }
  if (endPage - startPage + 1 > MAX_PDF_PAGE_SPAN) {
    throw new Error(`Requested page span exceeds maximum allowed (${MAX_PDF_PAGE_SPAN} pages per request).`);
  }

  const srcDoc = await PDFDocument.load(pdfBytes, { ignoreEncryption: true });
  const totalPages = srcDoc.getPageCount();
  if (totalPages < 1) {
    throw new Error("PDF contains zero readable pages.");
  }
  if (endPage > totalPages) {
    throw new Error(
      `Requested page range ${startPage}-${endPage} exceeds PDF page count (${totalPages}).`,
    );
  }

  const outDoc = await PDFDocument.create();
  const pageIndices: number[] = [];
  for (let p = startPage; p <= endPage; p++) {
    pageIndices.push(p - 1);
  }
  const copied = await outDoc.copyPages(srcDoc, pageIndices);
  for (const page of copied) {
    outDoc.addPage(page);
  }
  const extractedPdfBytes = await outDoc.save();

  let extractedText = "";
  try {
    const proxy = await getDocumentProxy(new Uint8Array(extractedPdfBytes));
    const res = await extractText(proxy, { mergePages: false });
    if (Array.isArray(res.text)) {
      extractedText = res.text
        .map((t) => String(t).trim())
        .filter((t) => t.length > 0)
        .join("\n\n");
    } else {
      extractedText = String(res.text ?? "").trim();
    }
  } catch (err) {
    console.warn("unpdf text extraction failed; returning PDF bytes without text preview:", err);
  }

  if (extractedText.length > MAX_EXTRACTED_TEXT_CHARS) {
    extractedText = extractedText.slice(0, MAX_EXTRACTED_TEXT_CHARS);
  }
  return {
    extracted_pdf_bytes: extractedPdfBytes,
    start_page: startPage,
    end_page: endPage,
    total_pages: totalPages,
    extracted_text: extractedText,
  };
}
