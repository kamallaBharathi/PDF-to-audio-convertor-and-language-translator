"""Text normalization and cleanup utilities for extracted PDF content."""

from __future__ import annotations

import re


def clean_text(raw_text: str) -> str:
    """Normalize line breaks, strip stray control chars, and repair hyphenated breaks."""
    if not raw_text:
        return ""

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    # Remove non-printable control characters except newline and tab
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    # Rejoin words broken across lines with a hyphen
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    # Collapse excessive horizontal whitespace
    text = re.sub(r"[ \t]{2,}", " ", text)
    # Preserve paragraph breaks while collapsing 3+ blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Trim each line
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(lines).strip()
