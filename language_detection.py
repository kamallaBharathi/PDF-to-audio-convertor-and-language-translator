"""Automatic language detection with Unicode script and word markers for all 10 languages."""

from __future__ import annotations

from config import Config

_SCRIPT_RANGES = [
    ("te", 0x0C00, 0x0C7F),  # Telugu
    ("ta", 0x0B80, 0x0BFF),  # Tamil
    ("kn", 0x0C80, 0x0CFF),  # Kannada
    ("ml", 0x0D00, 0x0D7F),  # Malayalam
    ("bn", 0x0980, 0x09FF),  # Bengali
    ("gu", 0x0A80, 0x0AFF),  # Gujarati
    ("hi", 0x0900, 0x097F),  # Devanagari (Hindi / Marathi)
]

_MARATHI_MARKERS = {"आहे", "आहेत", "नाही", "आणि", "मध्ये", "केले", "त्या", "होते", "मराठी", "आपले"}
_HINDI_MARKERS = {"है", "हैं", "नहीं", "और", "में", "किया", "यह", "का", "की", "के", "हिन्दी"}
_SPANISH_MARKERS = {"el", "la", "los", "las", "de", "que", "en", "para", "con", "por", "una", "del", "es"}


def detect_language(text: str) -> str:
    """Detect source language code across English, Telugu, Hindi, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, and Spanish."""
    sample = (text or "").strip()[:4000]
    if not sample:
        return "en"

    counts: dict[str, int] = {}
    for ch in sample:
        cp = ord(ch)
        for code, start, end in _SCRIPT_RANGES:
            if start <= cp <= end:
                counts[code] = counts.get(code, 0) + 1
                break

    if counts:
        dominant_code = max(counts, key=counts.get)
        if counts[dominant_code] >= 3:
            if dominant_code == "hi":
                # Distinguish Marathi vs Hindi cleanly
                words = set(sample.split())
                mr_hits = len(words & _MARATHI_MARKERS)
                hi_hits = len(words & _HINDI_MARKERS)
                if "ळ" in sample or mr_hits > hi_hits:
                    return "mr"
                if hi_hits > 0:
                    return "hi"
                try:
                    from langdetect import detect

                    guess = detect(sample)
                    if guess in {"mr", "hi"}:
                        return guess
                except Exception:
                    pass
            return dominant_code

    # Distinguish Spanish vs English for Latin script
    lower_words = {w.strip(".,!?;:\"'()[]{}:-").lower() for w in sample.split()}
    if len(lower_words & _SPANISH_MARKERS) >= 2:
        try:
            from langdetect import detect

            if detect(sample) == "es":
                return "es"
        except Exception:
            return "es"

    english_markers = {
        "the", "and", "of", "in", "to", "for", "with", "on", "at", "by", "from",
        "is", "are", "was", "were", "research", "journal", "international",
        "engineering", "technology", "science", "issn", "abstract", "introduction",
    }
    if len(lower_words & english_markers) >= 2:
        return "en"

    try:
        from langdetect import detect

        detected = detect(sample)
        if detected in Config.SUPPORTED_LANGUAGES:
            return detected
        return "en"
    except Exception:
        return "en"


def get_language_label(code: str) -> str:
    """Return human-readable label including native script."""
    info = Config.SUPPORTED_LANGUAGES.get(code)
    if not info:
        return code.upper()
    if info["name"] == info["native"]:
        return info["name"]
    return f"{info['name']} ({info['native']})"
