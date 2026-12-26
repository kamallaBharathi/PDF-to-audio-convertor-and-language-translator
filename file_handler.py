"""Safe file validation, saving, and path confinement helpers."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename


def allowed_file(filename: str, allowed_extensions: set[str], mimetype: str = "") -> bool:
    """Check whether a file has an allowed extension or matching PDF/image/text MIME type."""
    if "." in filename and filename.rsplit(".", 1)[1].lower() in allowed_extensions:
        return True
    mime = (mimetype or "").lower()
    if mime == "application/pdf" or "pdf" in mime:
        return "pdf" in allowed_extensions
    if mime.startswith("image/"):
        return any(ext in allowed_extensions for ext in ("png", "jpg", "jpeg"))
    if mime == "text/plain":
        return "txt" in allowed_extensions
    return False


def save_uploaded_file(file: FileStorage, upload_dir: Path) -> Path:
    """Save an uploaded file with a unique, sanitized filename inside upload_dir."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    orig = file.filename or "document.pdf"
    orig_ext = Path(orig).suffix.lower()
    mime = (file.mimetype or "").lower()
    if not orig_ext:
        if mime == "application/pdf" or "pdf" in mime:
            orig_ext = ".pdf"
        elif "png" in mime:
            orig_ext = ".png"
        elif "jpeg" in mime or "jpg" in mime:
            orig_ext = ".jpg"
        elif mime == "text/plain":
            orig_ext = ".txt"

    raw_name = secure_filename(orig)
    raw_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name)
    if not raw_name or raw_name.strip("._") == "":
        raw_name = f"document{orig_ext or '.pdf'}"
    elif orig_ext and not raw_name.lower().endswith(orig_ext):
        raw_name = f"{raw_name}{orig_ext}"

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = upload_dir / f"{timestamp}_{raw_name}"
    file.save(str(dest))
    return dest


def save_text_output(content: str, file_path: Path) -> Path:
    """Persist UTF-8 text content cleanly to disk."""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    return file_path


def read_text_safe(file_path: Path) -> str:
    """Read UTF-8 text file safely, returning empty string if missing."""
    try:
        if file_path.exists():
            return file_path.read_text(encoding="utf-8")
    except OSError:
        return ""
    return ""


def safe_resolve(base_dir: Path, user_filename: str) -> Path | None:
    """Resolve user_filename strictly within base_dir to prevent path traversal."""
    clean_name = os.path.basename(user_filename)
    if not clean_name or clean_name in {".", ".."}:
        return None
    base = base_dir.resolve()
    candidate = (base / clean_name).resolve()
    if str(candidate).startswith(str(base) + os.sep):
        return candidate
    return None
