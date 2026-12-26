"""OCR processing module for scanned PDFs and image uploads."""

from __future__ import annotations

from pathlib import Path

from config import Config


def _configure_tesseract() -> tuple[object | None, str]:
    """Import pytesseract and configure custom binary path if provided."""
    try:
        import pytesseract
    except ImportError:
        return None, "pytesseract is not installed. Install it via requirements.txt."

    if Config.TESSERACT_CMD:
        pytesseract.pytesseract.tesseract_cmd = Config.TESSERACT_CMD
    return pytesseract, ""


def extract_text_from_image(image_path: Path) -> dict:
    """Run OCR on a PNG/JPG image file."""
    pytesseract, err = _configure_tesseract()
    if pytesseract is None:
        return {"text": "", "pages": 1, "method": "ocr_image", "warning": err}

    try:
        from PIL import Image

        with Image.open(image_path) as img:
            text = pytesseract.image_to_string(img)
        return {
            "text": text,
            "pages": 1,
            "method": "tesseract_ocr",
            "warning": "" if text.strip() else "OCR completed, but no text was detected.",
        }
    except Exception as exc:
        return {
            "text": "",
            "pages": 1,
            "method": "tesseract_ocr",
            "warning": f"OCR unavailable ({exc}). Install Tesseract OCR or paste text manually.",
        }


def extract_text_from_scanned_pdf(pdf_path: Path, max_pages: int | None = None) -> dict:
    """Render PDF pages with PyMuPDF and run Tesseract OCR on every page."""
    pytesseract, err = _configure_tesseract()
    if pytesseract is None:
        return {"text": "", "pages": 0, "method": "ocr_pdf", "warning": err}

    try:
        import fitz
        from PIL import Image
        import io

        doc = fitz.open(str(pdf_path))
        total_pages = len(doc)
        pages_to_scan = total_pages if max_pages is None else min(total_pages, max_pages)
        collected: list[str] = []

        for idx in range(pages_to_scan):
            pix = doc[idx].get_pixmap(dpi=200)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            collected.append(pytesseract.image_to_string(img))

        doc.close()
        text = "\n\n".join(part for part in collected if part.strip())
        note = (
            f"Scanned first {pages_to_scan} of {total_pages} pages."
            if max_pages is not None and total_pages > max_pages
            else ""
        )
        return {"text": text, "pages": total_pages, "method": "tesseract_ocr_pdf", "warning": note}
    except Exception as exc:
        return {
            "text": "",
            "pages": 0,
            "method": "tesseract_ocr_pdf",
            "warning": f"Scanned PDF OCR unavailable ({exc}). Ensure Tesseract OCR is installed.",
        }
