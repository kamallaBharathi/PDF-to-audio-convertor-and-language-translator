"""Audio utility helpers for duration estimation and safe file listing."""

from __future__ import annotations

from pathlib import Path


def get_audio_duration_estimate(text: str, words_per_minute: int = 145) -> dict:
    """Estimate spoken audio duration from word count."""
    words = len(text.split())
    if words == 0:
        return {"words": 0, "seconds": 0, "formatted": "0:00"}

    total_seconds = max(1, round((words / max(words_per_minute, 60)) * 60))
    minutes, seconds = divmod(total_seconds, 60)
    return {
        "words": words,
        "seconds": total_seconds,
        "formatted": f"{minutes}:{seconds:02d}",
    }


def list_audio_files(audio_dir: Path) -> list[str]:
    """Return sorted list of MP3/WAV filenames inside a directory."""
    if not audio_dir.exists():
        return []
    return sorted(
        p.name for p in audio_dir.iterdir() if p.is_file() and p.suffix.lower() in {".mp3", ".wav"}
    )
