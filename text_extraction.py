"""Direct text extraction from digital PDF documents using pypdf (with PyMuPDF fallback)."""

from __future__ import annotations

from pathlib import Path


def extract_text_from_pdf(pdf_path: Path) -> dict:
    """Extract embedded text from a digital PDF file."""
    text_parts: list[str] = []
    page_count = 0
    warning = ""

    # Primary parser: pypdf
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        page_count = len(reader.pages)
        for page in reader.pages:
            extracted = page.extract_text() or ""
            if extracted.strip():
                text_parts.append(extracted)
        if text_parts:
            return {
                "text": "\n\n".join(text_parts),
                "pages": page_count,
                "method": "pypdf",
                "warning": "",
            }
    except Exception as exc:  # pragma: no cover - defensive runtime fallback
        warning = f"pypdf extraction note: {exc}"

    # Secondary parser: PyMuPDF (fitz)
    try:
        import fitz

        doc = fitz.open(str(pdf_path))
        page_count = len(doc)
        for page in doc:
            extracted = page.get_text("text") or ""
            if extracted.strip():
                text_parts.append(extracted)
        doc.close()
        if text_parts:
            return {
                "text": "\n\n".join(text_parts),
                "pages": page_count,
                "method": "pymupdf",
                "warning": "",
            }
    except Exception as exc:  # pragma: no cover
        warning = warning or f"PyMuPDF extraction note: {exc}"

    return {
        "text": "\n\n".join(text_parts),
        "pages": page_count,
        "method": "direct_pdf",
        "warning": warning,
    }
