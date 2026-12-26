"""Ultra-fast, resilient Text-to-Speech synthesis for all 10 languages.

Speed & reliability upgrades:
  1. Persistent disk + memory cache (outputs/generated_audio/.cache) — repeats return in <0.01s.
  2. Tier 1: Parallel `edge-tts` neural voices (Semaphore(8), 4200-char chunks, no 429 limits).
  3. Tier 2: Parallel stdlib `urllib` Google TTS (`translate.googleapis.com/translate_tts`,
     zero extra packages, 8 workers, instant circuit-breaker on 429).
  4. Tier 3: Parallel `gTTS` fallback (6 workers, no artificial sleep delays).
  5. Tier 4: Offline `pyttsx3` WAV synthesis.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from config import Config

# Default neural voices per language for Microsoft Edge TTS
EDGE_VOICES: dict[str, str] = {
    "en": "en-IN-NeerjaNeural",
    "te": "te-IN-ShrutiNeural",
    "hi": "hi-IN-SwaraNeural",
    "ta": "ta-IN-PallaviNeural",
    "kn": "kn-IN-SapnaNeural",
    "ml": "ml-IN-SobhanaNeural",
    "bn": "bn-IN-TanishaaNeural",
    "mr": "mr-IN-AarohiNeural",
    "gu": "gu-IN-DhwaniNeural",
    "es": "es-ES-ElviraNeural",
}

_AUDIO_CACHE: dict[tuple[str, str], tuple[bytes, str]] = {}
_MAX_CACHE_ITEMS = 16


def _split_tts_chunks(text: str, max_chars: int = 3600) -> list[str]:
    """Split text on paragraph, sentence, or word boundaries for smooth synthesis."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(current) + len(para) + 2 <= max_chars:
            current = f"{current}\n\n{para}" if current else para
        else:
            if current:
                chunks.append(current)
            if len(para) <= max_chars:
                current = para
            else:
                words = para.split(" ")
                buf = ""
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
    return chunks or [text]


def _split_short_tts_chunks(text: str, max_chars: int = 180) -> list[str]:
    """Split text cleanly into <=180-char segments for fast parallel HTTP TTS."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?\u0964\n])\s+", text) if s.strip()]
    chunks: list[str] = []
    current = ""

    for sent in sentences:
        if len(current) + len(sent) + 1 <= max_chars:
            current = f"{current} {sent}" if current else sent
            continue
        if current:
            chunks.append(current)
            current = ""
        if len(sent) <= max_chars:
            current = sent
        else:
            words = sent.split()
            buf = ""
            for w in words:
                if len(buf) + len(w) + 1 <= max_chars:
                    buf = f"{buf} {w}" if buf else w
                else:
                    if buf:
                        chunks.append(buf)
                    # Hard-slice a single extremely long token if necessary
                    while len(w) > max_chars:
                        chunks.append(w[:max_chars])
                        w = w[max_chars:]
                    buf = w
            current = buf

    if current:
        chunks.append(current)
    return chunks or [text[:max_chars]]


def _synthesize_edge_tts(content: str, lang_code: str) -> bytes:
    """Synthesize full text to MP3 via edge-tts in parallel (8 concurrent workers)."""
    import edge_tts

    voice = EDGE_VOICES.get(lang_code, EDGE_VOICES["en"])
    chunks = _split_tts_chunks(content, max_chars=4200)

    async def _synth_one(sem: asyncio.Semaphore, chunk: str) -> bytes:
        async with sem:
            buf = bytearray()
            communicate = edge_tts.Communicate(chunk, voice=voice)
            async for item in communicate.stream():
                if item.get("type") == "audio":
                    buf.extend(item["data"])
            return bytes(buf)

    async def _run() -> bytes:
        sem = asyncio.Semaphore(8)
        results = await asyncio.gather(*[_synth_one(sem, ch) for ch in chunks])
        return b"".join(results)

    audio_bytes = asyncio.run(_run())
    if not audio_bytes:
        raise RuntimeError("edge-tts returned empty audio data")
    return audio_bytes


def _synthesize_google_tts_fast(content: str, gtts_lang: str) -> bytes:
    """Ultra-fast parallel HTTP MP3 synthesis using Python stdlib urllib (zero extra deps)."""
    chunks = _split_short_tts_chunks(content, max_chars=180)
    abort_event = threading.Event()
    first_error: list[Exception] = []

    def _fetch_one(chunk: str) -> bytes:
        if abort_event.is_set():
            raise RuntimeError("Aborted after upstream error")
        query = urllib.parse.quote(chunk, safe="")
        url = (
            f"https://translate.googleapis.com/translate_tts"
            f"?ie=UTF-8&client=tw-ob&tl={urllib.parse.quote(gtts_lang)}&q={query}"
        )
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                ),
                "Accept": "audio/mpeg,*/*",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = resp.read()
                if not data:
                    raise RuntimeError("Empty audio chunk")
                return data
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                abort_event.set()
            if not first_error:
                first_error.append(exc)
            raise
        except Exception as exc:
            if not first_error:
                first_error.append(exc)
            raise

    workers = min(8, max(1, len(chunks)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            parts = list(pool.map(_fetch_one, chunks))
        except Exception:
            if first_error:
                raise first_error[0]
            raise

    audio_bytes = b"".join(parts)
    if not audio_bytes:
        raise RuntimeError("google_tts_fast returned empty MP3 data")
    return audio_bytes


def _synthesize_gtts(content: str, gtts_lang: str) -> bytes:
    """Parallel gTTS fallback with zero artificial sleep and immediate 429 failover."""
    from gtts import gTTS

    chunks = _split_tts_chunks(content, max_chars=min(2800, Config.TTS_CHUNK_SIZE))
    abort_event = threading.Event()
    first_error: list[Exception] = []

    def _one(chunk: str) -> bytes:
        if abort_event.is_set():
            raise RuntimeError("Aborted after 429")
        try:
            buf = io.BytesIO()
            gTTS(text=chunk, lang=gtts_lang, tld="com", slow=False).write_to_fp(buf)
            data = buf.getvalue()
            if not data:
                raise RuntimeError("gTTS returned empty chunk")
            return data
        except Exception as exc:
            if "429" in str(exc) or "too many requests" in str(exc).lower():
                abort_event.set()
            if not first_error:
                first_error.append(exc)
            raise

    workers = min(6, max(1, len(chunks)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            parts = list(pool.map(_one, chunks))
        except Exception:
            if first_error:
                raise first_error[0]
            raise

    return b"".join(parts)


def _synthesize_pyttsx3(content: str, dest_wav: Path) -> bytes:
    """Offline fallback using pyttsx3 WAV synthesis."""
    import pyttsx3

    engine = pyttsx3.init()
    engine.save_to_file(content, str(dest_wav))
    engine.runAndWait()
    if not dest_wav.exists() or dest_wav.stat().st_size == 0:
        raise RuntimeError("pyttsx3 did not create an audio file")
    return dest_wav.read_bytes()


def generate_speech_file(
    text: str,
    lang: str,
    output_dir: Path,
    prefix: str = "audio",
) -> dict:
    """Synthesize full text to MP3 quickly with disk + memory caching and 4-tier failover."""
    content = (text or "").strip()
    if not content:
        return {"filename": "", "engine": "none", "warning": "No text available to convert to audio."}

    output_dir.mkdir(parents=True, exist_ok=True)
    lang_code = lang if lang in Config.SUPPORTED_LANGUAGES else "en"
    lang_info = Config.SUPPORTED_LANGUAGES[lang_code]
    gtts_lang = lang_info["gtts"]

    text_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:24]
    cache_key = (lang_code, text_hash)
    cache_dir = Config.GENERATED_AUDIO_DIR / ".cache"
    disk_mp3 = cache_dir / f"{lang_code}_{text_hash}.mp3"

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    mp3_filename = f"{prefix}_{gtts_lang}_{timestamp}.mp3"
    wav_filename = f"{prefix}_{gtts_lang}_{timestamp}.wav"
    mp3_dest = output_dir / mp3_filename
    wav_dest = output_dir / wav_filename

    # 1. Instant in-memory cache hit
    if cache_key in _AUDIO_CACHE:
        cached_bytes, cached_ext = _AUDIO_CACHE[cache_key]
        out_name = mp3_filename if cached_ext == ".mp3" else wav_filename
        (output_dir / out_name).write_bytes(cached_bytes)
        return {
            "filename": out_name,
            "engine": "cache",
            "voice": EDGE_VOICES.get(lang_code, gtts_lang),
            "warning": "",
        }

    # 2. Instant persistent disk cache hit
    if disk_mp3.exists() and disk_mp3.stat().st_size > 0:
        data = disk_mp3.read_bytes()
        mp3_dest.write_bytes(data)
        _AUDIO_CACHE[cache_key] = (data, ".mp3")
        return {
            "filename": mp3_filename,
            "engine": "disk_cache",
            "voice": EDGE_VOICES.get(lang_code, gtts_lang),
            "warning": "",
        }

    def _save_cache(data: bytes, ext: str) -> None:
        if len(_AUDIO_CACHE) >= _MAX_CACHE_ITEMS:
            _AUDIO_CACHE.pop(next(iter(_AUDIO_CACHE)))
        _AUDIO_CACHE[cache_key] = (data, ext)
        if ext == ".mp3":
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                disk_mp3.write_bytes(data)
            except Exception:
                pass

    errors: list[str] = []

    # Tier 1: Parallel edge-tts neural voice (fastest for long PDFs, no 429)
    try:
        audio_bytes = _synthesize_edge_tts(content, lang_code)
        mp3_dest.write_bytes(audio_bytes)
        _save_cache(audio_bytes, ".mp3")
        return {
            "filename": mp3_filename,
            "engine": "edge_tts",
            "voice": EDGE_VOICES.get(lang_code, EDGE_VOICES["en"]),
            "warning": "",
        }
    except Exception as exc:
        errors.append(f"edge-tts: {exc}")

    # Tier 2: Parallel stdlib Google TTS (works with zero extra packages!)
    try:
        audio_bytes = _synthesize_google_tts_fast(content, gtts_lang)
        mp3_dest.write_bytes(audio_bytes)
        _save_cache(audio_bytes, ".mp3")
        return {
            "filename": mp3_filename,
            "engine": "google_tts_fast",
            "voice": f"Google TTS ({gtts_lang})",
            "warning": "",
        }
    except Exception as exc:
        errors.append(f"google_tts_fast: {exc}")

    # Tier 3: Parallel gTTS fallback
    try:
        audio_bytes = _synthesize_gtts(content, gtts_lang)
        mp3_dest.write_bytes(audio_bytes)
        _save_cache(audio_bytes, ".mp3")
        return {
            "filename": mp3_filename,
            "engine": "gtts",
            "voice": f"gTTS ({gtts_lang})",
            "warning": "",
        }
    except Exception as exc:
        errors.append(f"gTTS: {exc}")

    # Tier 4: Offline pyttsx3 WAV fallback
    try:
        _synthesize_pyttsx3(content, wav_dest)
        return {
            "filename": wav_filename,
            "engine": "pyttsx3",
            "voice": "Offline voice",
            "warning": "Online TTS was rate-limited; generated using your local offline voice.",
        }
    except Exception as exc:
        errors.append(f"offline: {exc}")

    return {
        "filename": "",
        "engine": "browser_fallback",
        "voice": "",
        "warning": (
            f"Server MP3 generation was unavailable ({'; '.join(errors)}). "
            "Click Play Live Speech to listen immediately, or run `pip install edge-tts`."
        ),
    }
