"""Pure-Python single-page/range PDF extraction helper backed by pypdf.

# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
# [ACCEPTANCE]: 9. Validate a real MCP read and reviewed write, reporting Worker CPU time, end-to-end latency and model cost. Exercise a PDF email through rejection, correction, submission and cleanup, then retrieve the cited original page.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

_PAGE_LOCATOR_RE = re.compile(
    r"(?:pages?|p\.?|第)\s*(?P<start>\d+)(?:\s*(?:-|–|—|~|to|至)\s*(?P<end>\d+))?\s*(?:页)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PdfPageExtraction:
    """Extracted single-page or range PDF bytes and plain-text preview."""

    extracted_pdf_bytes: bytes
    start_page: int
    end_page: int
    total_pages: int
    extracted_text: str


def parse_page_locator(locator: str) -> tuple[int, int] | None:
    """Parse a human/agent page locator (e.g. 'page 7', '第7页', 'pages 7-8') into 1-based range."""
    match = _PAGE_LOCATOR_RE.search(locator.strip())
    if not match:
        return None
    start = int(match.group("start"))
    end = int(match.group("end")) if match.group("end") else start
    if start < 1 or end < start:
        return None
    return start, end


def extract_pdf_pages(pdf_bytes: bytes, locator: str) -> PdfPageExtraction:
    """Extract only the cited page(s) from a PDF into a standalone valid PDF plus text preview.

    Imports pypdf lazily so non-PDF requests pay zero import overhead in Pyodide/workerd.
    """
    page_range = parse_page_locator(locator)
    if page_range is None:
        raise ValueError(
            f"Locator {locator!r} does not specify a valid page number (expected e.g. 'page 7' or '第7页')."
        )
    start_page, end_page = page_range

    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)
    if total_pages < 1:
        raise ValueError("PDF contains zero readable pages.")
    if end_page > total_pages:
        raise ValueError(
            f"Requested page range {start_page}-{end_page} exceeds PDF page count ({total_pages})."
        )

    writer = PdfWriter()
    text_chunks: list[str] = []
    for page_num in range(start_page, end_page + 1):
        page_obj = reader.pages[page_num - 1]
        writer.add_page(page_obj)
        text = (page_obj.extract_text() or "").strip()
        if text:
            text_chunks.append(text)

    buf = io.BytesIO()
    writer.write(buf)
    return PdfPageExtraction(
        extracted_pdf_bytes=buf.getvalue(),
        start_page=start_page,
        end_page=end_page,
        total_pages=total_pages,
        extracted_text="\n\n".join(text_chunks),
    )
