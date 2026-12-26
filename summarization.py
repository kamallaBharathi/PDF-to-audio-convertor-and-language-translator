"""Extractive text summarization using sentence frequency scoring (works fully offline).

Supports Latin and all 8 Indic scripts without breaking combining vowel marks.
"""

from __future__ import annotations

import re
from collections import Counter

from modules.document_analytics import _STOPWORDS, extract_words


def split_sentences(text: str) -> list[str]:
    """Split text into readable sentences across Latin, Indic danda, and line breaks."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    raw = re.split(r"(?<=[.!?।॥])\s+|\n{2,}", cleaned)
    sentences = [s.strip() for s in raw if len(s.strip()) > 12]
    if not sentences:
        sentences = [line.strip() for line in cleaned.splitlines() if line.strip()]
    return sentences


def generate_summary(text: str, max_sentences: int = 4) -> dict:
    """Produce a concise extractive summary and bullet takeaways in the same language."""
    sentences = split_sentences(text)
    if not sentences:
        snippet = (text or "").strip()[:300]
        return {"summary": snippet, "bullets": [snippet] if snippet else []}

    if len(sentences) <= max_sentences:
        return {"summary": " ".join(sentences), "bullets": sentences}

    words = [
        w.lower()
        for w in extract_words(text)
        if len(w) >= 3 and not w.isdigit() and w.lower() not in _STOPWORDS
    ]
    freq = Counter(words)
    if not freq:
        chosen = sentences[:max_sentences]
        return {"summary": " ".join(chosen), "bullets": chosen}

    max_f = max(freq.values())
    normalized = {word: count / max_f for word, count in freq.items()}

    scored: list[tuple[int, float, str]] = []
    for idx, sentence in enumerate(sentences):
        tokens = [w.lower() for w in extract_words(sentence) if len(w) >= 3]
        if not tokens:
            continue
        score = sum(normalized.get(tok, 0.0) for tok in tokens) / (len(tokens) ** 0.5)
        if idx == 0:
            score *= 1.15
        scored.append((idx, score, sentence))

    top = sorted(scored, key=lambda item: item[1], reverse=True)[:max_sentences]
    ordered = sorted(top, key=lambda item: item[0])
    chosen_sentences = [item[2] for item in ordered]

    return {
        "summary": " ".join(chosen_sentences),
        "bullets": chosen_sentences,
    }
