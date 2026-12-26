"""High-level coordinator for PDF, TXT, and image ingestion."""

from __future__ import annotations

from pathlib import Path

from modules.ocr_processing import extract_text_from_image, extract_text_from_scanned_pdf
from modules.text_extraction import extract_text_from_pdf


def process_uploaded_document(file_path: Path) -> dict:
    """Process an uploaded PDF, TXT, or image file and return extracted text & metadata."""
    ext = file_path.suffix.lower()

    if ext == ".txt":
        try:
            content = file_path.read_text(encoding="utf-8", errors="ignore")
            return {"text": content, "pages": 1, "method": "text_file", "warning": ""}
        except OSError as exc:
            return {"text": "", "pages": 0, "method": "text_file", "warning": str(exc)}

    if ext in {".png", ".jpg", ".jpeg"}:
        return extract_text_from_image(file_path)

    if ext == ".pdf":
        result = extract_text_from_pdf(file_path)
        embedded_text = result["text"].strip()
        page_count = max(1, result.get("pages", 1))
        chars_per_page = len("".join(embedded_text.split())) / page_count

        # Return directly when the PDF has solid embedded digital text
        if embedded_text and chars_per_page >= 40:
            return result

        # Fallback to OCR for scanned or hybrid PDFs (watermarks/headers only)
        ocr_result = extract_text_from_scanned_pdf(file_path)
        ocr_text = ocr_result["text"].strip()
        if len(ocr_text) > len(embedded_text):
            return ocr_result
        if embedded_text:
            return result

        return {
            "text": "",
            "pages": result.get("pages", 0),
            "method": "pdf_ocr_fallback",
            "warning": ocr_result.get("warning")
            or result.get("warning")
            or "This PDF appears to be scanned and no readable text was detected.",
        }

    return {
        "text": "",
        "pages": 0,
        "method": "unsupported",
        "warning": f"Unsupported file extension: {ext}",
    }
