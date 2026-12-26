"""Fast, resilient multi-language translation module for all 10 supported languages.

Speed & reliability optimizations:
  - Packs paragraphs into large 4,800-char chunks (minimal HTTP round-trips).
  - Translates multiple chunks in parallel via ThreadPoolExecutor (4 workers).
  - Per-chunk & full-document caches store only verified translations.
  - Per-call engine skip list avoids wasting time retrying a 429'd engine on later chunks.
  - 5-tier failover with strict target-script verification:
      1. Google Chrome-Ext endpoint (`clients5.google.com/translate_a/t`, stdlib POST)
      2. MyMemory REST API (stdlib GET, batched <= 450-char chunks)
      3. Google GTX endpoint (`translate.googleapis.com/translate_a/single`, stdlib POST)
      4. deep_translator.GoogleTranslator (optional fallback if installed)
      5. deep_translator.MyMemoryTranslator (optional fallback if installed)
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from config import Config

_TRANSLATION_CACHE: dict[tuple[str, str, str], str] = {}
_CHUNK_CACHE: dict[tuple[str, str, str], str] = {}
_CACHE_LOCK = threading.Lock()

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_MYMEMORY_CODES = {
    "en": "en-US",
    "te": "te-IN",
    "hi": "hi-IN",
    "ta": "ta-IN",
    "kn": "kn-IN",
    "ml": "ml-IN",
    "bn": "bn-IN",
    "mr": "mr-IN",
    "gu": "gu-IN",
    "es": "es-ES",
}

_TARGET_SCRIPT_RANGES: dict[str, tuple[int, int]] = {
    "te": (0x0C00, 0x0C7F),  # Telugu
    "ta": (0x0B80, 0x0BFF),  # Tamil
    "kn": (0x0C80, 0x0CFF),  # Kannada
    "ml": (0x0D00, 0x0D7F),  # Malayalam
    "bn": (0x0980, 0x09FF),  # Bengali
    "gu": (0x0A80, 0x0AFF),  # Gujarati
    "hi": (0x0900, 0x097F),  # Devanagari (Hindi)
    "mr": (0x0900, 0x097F),  # Devanagari (Marathi)
}

_BAD_RESPONSES = (
    "mymemory warning",
    "you used all available free translations",
    "query length limit exceeded",
    "too many requests",
)


def _has_letters(text: str) -> bool:
    return any(ch.isalpha() for ch in text)


def _contains_target_script(text: str, target_lang: str) -> bool:
    """Verify translated output actually uses the target Indic script when applicable."""
    bounds = _TARGET_SCRIPT_RANGES.get(target_lang)
    if not bounds:
        return True
    low, high = bounds
    return any(low <= ord(ch) <= high for ch in text)


def _is_valid_translation(source: str, candidate: str, target_lang: str) -> bool:
    """Return True only when candidate is non-empty, error-free, and genuinely translated."""
    cand = (candidate or "").strip()
    if not cand:
        return False
    lower_cand = cand.lower()
    if any(token in lower_cand for token in _BAD_RESPONSES):
        return False
    if not _has_letters(source):
        return True
    if target_lang in _TARGET_SCRIPT_RANGES:
        return _contains_target_script(cand, target_lang)
    src_clean = source.strip()
    if lower_cand == src_clean.lower() and len(src_clean) > 25:
        return False
    return True


def _split_into_chunks(text: str, max_chars: int = 4800) -> list[str]:
    """Pack paragraphs/lines into large chunks to minimize HTTP requests."""
    paragraphs = text.split("\n\n")
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if len(current) + len(para) + 2 <= max_chars:
            current = f"{current}\n\n{para}" if current else para
        else:
            if current:
                chunks.append(current)
            if len(para) <= max_chars:
                current = para
            else:
                lines = para.split("\n")
                buf = ""
                for line in lines:
                    line = line.strip()
                    if not line:
                        continue
                    if len(buf) + len(line) + 1 <= max_chars:
                        buf = f"{buf}\n{line}" if buf else line
                    elif len(line) <= max_chars:
                        if buf:
                            chunks.append(buf)
                        buf = line
                    else:
                        words = line.split(" ")
                        for word in words:
                            if len(buf) + len(word) + 1 <= max_chars:
                                buf = f"{buf} {word}" if buf else word
                            else:
                                if buf:
                                    chunks.append(buf)
                                buf = word
                current = buf

    if current:
        chunks.append(current)
    return chunks


def _translate_chunk_clients5(chunk: str, src: str, target: str) -> str:
    """Primary engine: Google Chrome-Ext JSON endpoint (fast POST, separate bucket)."""
    sl = src if src in Config.SUPPORTED_LANGUAGES else "auto"
    query = urllib.parse.urlencode({"client": "dict-chrome-ex", "sl": sl, "tl": target})
    url = f"https://clients5.google.com/translate_a/t?{query}"
    body = urllib.parse.urlencode({"q": chunk}).encode("utf-8")
    headers = {
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "User-Agent": _USER_AGENT,
    }

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {exc.reason}") from exc

    payload = json.loads(raw)
    if isinstance(payload, list) and payload:
        first = payload[0]
        if isinstance(first, list) and first and isinstance(first[0], str):
            return first[0].strip()
        if isinstance(first, str):
            return first.strip()
        if all(isinstance(item, str) for item in payload):
            return "".join(payload).strip()
    if isinstance(payload, dict) and isinstance(payload.get("sentences"), list):
        return "".join(s.get("trans", "") for s in payload["sentences"]).strip()
    return ""


def _translate_chunk_mymemory_api(chunk: str, src: str, target: str) -> str:
    """Batched MyMemory REST API fallback (packs lines up to 450 chars per request)."""
    from modules.language_detection import detect_language

    resolved_src = src if src in Config.SUPPORTED_LANGUAGES else detect_language(chunk)
    if resolved_src == target:
        resolved_src = "en"

    mm_src = _MYMEMORY_CODES.get(resolved_src, "en-US")
    mm_target = _MYMEMORY_CODES.get(target, target)
    contact_email = os.environ.get("MYMEMORY_EMAIL", "").strip()

    sub_chunks = _split_into_chunks(chunk, max_chars=450)
    headers = {"User-Agent": _USER_AGENT}

    def _fetch_sub(sub: str) -> str:
        if not _has_letters(sub):
            return sub
        params_dict = {"q": sub, "langpair": f"{mm_src}|{mm_target}"}
        if contact_email:
            params_dict["de"] = contact_email
        params = urllib.parse.urlencode(params_dict)
        url = f"https://api.mymemory.translated.net/get?{params}"
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code} {exc.reason}") from exc

        status = data.get("responseStatus")
        text_out = (data.get("responseData") or {}).get("translatedText", "")
        if status != 200 or not text_out:
            raise RuntimeError(f"MyMemory API status {status}")
        if any(tok in text_out.lower() for tok in _BAD_RESPONSES):
            raise RuntimeError(text_out.strip())
        return text_out.strip()

    if len(sub_chunks) == 1:
        return _fetch_sub(sub_chunks[0])

    with ThreadPoolExecutor(max_workers=min(4, len(sub_chunks))) as pool:
        parts = list(pool.map(_fetch_sub, sub_chunks))

    return "\n\n".join(parts).strip()


def _translate_chunk_gtx(chunk: str, src: str, target: str) -> str:
    """Secondary Google GTX JSON endpoint (stdlib POST, fast fail on 429)."""
    sl = src if src in Config.SUPPORTED_LANGUAGES else "auto"
    query = urllib.parse.urlencode({"client": "gtx", "sl": sl, "tl": target, "dt": "t"})
    url = f"https://translate.googleapis.com/translate_a/single?{query}"
    body = urllib.parse.urlencode({"q": chunk}).encode("utf-8")
    headers = {
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "User-Agent": _USER_AGENT,
    }

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {exc.reason}") from exc

    payload = json.loads(raw)
    if isinstance(payload, list) and payload and isinstance(payload[0], list):
        pieces = [
            segment[0]
            for segment in payload[0]
            if isinstance(segment, list) and segment and segment[0]
        ]
        joined = "".join(pieces).strip()
        if joined:
            return joined
    return ""


def _translate_chunk_google_scraper(chunk: str, src: str, target: str) -> str:
    """Optional fallback using deep_translator.GoogleTranslator."""
    from deep_translator import GoogleTranslator

    translator = GoogleTranslator(source=src if src in Config.SUPPORTED_LANGUAGES else "auto", target=target)
    result = translator.translate(chunk)
    if result and result.strip():
        return result.strip()
    raise RuntimeError("GoogleTranslator returned empty response")


def _translate_chunk_mymemory_pkg(chunk: str, src: str, target: str) -> str:
    """Optional fallback using deep_translator.MyMemoryTranslator (batched <= 450 chars)."""
    from deep_translator import MyMemoryTranslator

    mm_src = _MYMEMORY_CODES.get(src, "en-US") if src != "auto" else "en-US"
    mm_target = _MYMEMORY_CODES.get(target, target)
    translator = MyMemoryTranslator(source=mm_src, target=mm_target)

    sub_chunks = _split_into_chunks(chunk, max_chars=450)
    parts: list[str] = []
    for idx, sub in enumerate(sub_chunks):
        if idx > 0:
            time.sleep(0.5)
        result = translator.translate(sub)
        if not result or not result.strip():
            raise RuntimeError("MyMemory returned an empty response")
        parts.append(result.strip())
    return "\n\n".join(parts).strip()


def _translate_single_chunk(
    chunk: str,
    src: str,
    target: str,
    engines: list[tuple[str, Callable[[str, str, str], str]]],
    skip_engines: set[str],
    skip_lock: threading.Lock,
) -> tuple[str, str, str]:
    """Check chunk cache, skip rate-limited engines, and run fast failover."""
    if not _has_letters(chunk):
        return chunk, "passthrough", ""

    chunk_key = (
        src,
        target,
        hashlib.sha256(chunk.encode("utf-8")).hexdigest(),
    )
    with _CACHE_LOCK:
        cached = _CHUNK_CACHE.get(chunk_key)
    if cached:
        return cached, "cache", ""

    errors: list[str] = []
    for engine_name, fn in engines:
        with skip_lock:
            if engine_name in skip_engines:
                continue
        try:
            candidate = fn(chunk, src, target)
            if _is_valid_translation(chunk, candidate, target):
                with _CACHE_LOCK:
                    _CHUNK_CACHE[chunk_key] = candidate
                return candidate, engine_name, ""
            errors.append(f"{engine_name} returned untranslated text")
        except Exception as exc:
            msg = str(exc)
            errors.append(f"{engine_name}: {msg}")
            # Immediately skip missing packages or 429'd endpoints for sibling chunks
            if "429" in msg or "No module named" in msg or "Too Many Requests" in msg:
                with skip_lock:
                    skip_engines.add(engine_name)

    return chunk, "failed", "; ".join(errors)


def translate_text(text: str, source_lang: str = "auto", target_lang: str = "te") -> dict:
    """Translate text of any length into target_lang using parallel chunk workers."""
    clean_input = (text or "").strip()
    if not clean_input:
        return {
            "ok": False,
            "translated_text": "",
            "engine": "none",
            "warning": "No text provided for translation.",
        }

    if target_lang not in Config.SUPPORTED_LANGUAGES:
        return {
            "ok": False,
            "translated_text": clean_input,
            "engine": "none",
            "warning": f"Unsupported target language '{target_lang}'.",
        }

    src = "auto" if source_lang not in Config.SUPPORTED_LANGUAGES else source_lang

    if src == target_lang and src != "auto" and _contains_target_script(clean_input, target_lang):
        return {
            "ok": True,
            "translated_text": clean_input,
            "engine": "same_language",
            "warning": "",
        }

    cache_key = (
        src,
        target_lang,
        hashlib.sha256(clean_input.encode("utf-8")).hexdigest(),
    )
    with _CACHE_LOCK:
        cached_full = _TRANSLATION_CACHE.get(cache_key)
    if cached_full:
        return {
            "ok": True,
            "translated_text": cached_full,
            "engine": "cache",
            "warning": "",
        }

    engines: list[tuple[str, Callable[[str, str, str], str]]] = [
        ("google_clients5", _translate_chunk_clients5),
        ("mymemory_api", _translate_chunk_mymemory_api),
        ("google_gtx", _translate_chunk_gtx),
        ("google_translator", _translate_chunk_google_scraper),
        ("mymemory_pkg", _translate_chunk_mymemory_pkg),
    ]

    effective_src = "auto" if src == target_lang else src
    chunks = _split_into_chunks(clean_input, max_chars=14000)
    skip_engines: set[str] = set()
    skip_lock = threading.Lock()

    if len(chunks) == 1:
        results = [
            _translate_single_chunk(chunks[0], effective_src, target_lang, engines, skip_engines, skip_lock)
        ]
    else:
        workers = min(8, len(chunks))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(
                pool.map(
                    lambda ch: _translate_single_chunk(
                        ch, effective_src, target_lang, engines, skip_engines, skip_lock
                    ),
                    chunks,
                )
            )

    translated_parts: list[str] = []
    used_engines: list[str] = []
    failed_chunks = 0
    last_err = ""

    for piece, engine_used, err_msg in results:
        translated_parts.append(piece)
        if engine_used == "failed":
            failed_chunks += 1
            last_err = err_msg
        elif engine_used != "passthrough":
            used_engines.append(engine_used)

    combined = "\n\n".join(translated_parts).strip()
    primary_engine = used_engines[0] if used_engines else "failed"

    if failed_chunks == len(chunks) or not _is_valid_translation(clean_input, combined, target_lang):
        target_name = Config.SUPPORTED_LANGUAGES[target_lang]["name"]
        return {
            "ok": False,
            "translated_text": "",
            "engine": "failed",
            "warning": (
                f"Could not translate into {target_name} right now ({last_err or 'service returned untranslated text'}). "
                "Please wait 15–30 seconds and click Retry Translation."
            ),
        }

    warning = ""
    if failed_chunks > 0:
        warning = (
            f"{failed_chunks} of {len(chunks)} section(s) could not be translated due to rate limiting "
            "and were kept in the original language. Click Retry Translation — finished sections are cached."
        )
    elif primary_engine in ("mymemory_api", "mymemory_pkg"):
        warning = "Translated cleanly using the backup MyMemory engine."
    else:
        with _CACHE_LOCK:
            _TRANSLATION_CACHE[cache_key] = combined

    return {
        "ok": True,
        "translated_text": combined,
        "engine": primary_engine,
        "warning": warning,
    }
