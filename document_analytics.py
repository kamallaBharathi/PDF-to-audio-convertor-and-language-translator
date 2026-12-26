"""Document analytics: counts, reading time, lexical diversity, and keyword extraction.

Preserves complete words for English, Spanish, and all 8 Indic scripts (Telugu, Hindi,
Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati) without splitting on vowel marks.
"""

from __future__ import annotations

import re
from collections import Counter

_WORD_SPLIT_RE = re.compile(r"[\s.,;:!?\"'()\[\]{}<>«»“”‘’—–|।॥/\\]+")

_STOPWORDS = {
    # English
    "the", "and", "for", "that", "this", "with", "from", "your", "are", "was",
    "were", "have", "has", "had", "not", "but", "can", "will", "would", "could",
    "should", "about", "into", "over", "after", "before", "between", "under",
    "which", "their", "there", "these", "those", "been", "being", "also", "more",
    "most", "some", "such", "than", "then", "them", "they", "what", "when", "where",
    "while", "who", "each", "both", "any", "onto", "upon", "like", "made",
    # Spanish
    "para", "como", "pero", "sobre", "entre", "esta", "este", "estos", "estas",
    "todos", "todas", "donde", "cuando", "porque", "desde", "hasta", "también",
    # Common Indic function words (Telugu, Hindi, Marathi, Tamil, etc.)
    "మరియు", "ఉంది", "ఉన్నాయి", "కోసం", "లేదా", "ద్వారా", "నుండి", "అని", "ఒక",
    "और", "है", "हैं", "था", "थी", "थे", "लिए", "साथ", "द्वारा", "यह", "वह", "इस", "उस", "किया", "गया",
    "आणि", "आहे", "आहेत", "नाही", "साठी", "किंवा",
    "மற்றும்", "உள்ளது", "ஒரு", "இந்த",
    "ಮತ್ತು", "ಇದೆ", "ಒಂದು", "ಈ",
    "ഒരു", "ഈ", "ആണ്", "എന്ന",
    "এবং", "একটি", "এই", "জন্য", "করে",
    "અને", "એક", "આ", "માટે", "છે",
}


def extract_words(text: str) -> list[str]:
    """Extract intact Unicode words across Latin and Indic scripts."""
    return [
        tok.strip("-_")
        for tok in _WORD_SPLIT_RE.split(text or "")
        if tok.strip("-_") and any(ch.isalpha() or ch.isdigit() for ch in tok)
    ]


def analyze_document(text: str) -> dict:
    """Compute core linguistic and reading analytics for the uploaded document."""
    cleaned = (text or "").strip()
    if not cleaned:
        return {
            "word_count": 0,
            "char_count": 0,
            "sentence_count": 0,
            "paragraph_count": 0,
            "unique_words": 0,
            "lexical_diversity": 0.0,
            "reading_minutes": 0.0,
            "avg_words_per_sentence": 0.0,
            "top_keywords": [],
        }

    tokens = extract_words(cleaned)
    words_lower = [t.lower() for t in tokens]
    word_count = len(tokens)
    unique_words = len(set(words_lower))
    sentences = [s for s in re.split(r"[.!?।\n]+", cleaned) if s.strip()]
    paragraphs = [p for p in cleaned.split("\n\n") if p.strip()]

    filtered = [
        w
        for w in words_lower
        if len(w) >= 3 and not w.isdigit() and w not in _STOPWORDS
    ]
    counts = Counter(filtered).most_common(10)
    max_count = counts[0][1] if counts else 1
    top_keywords = [
        {"word": word, "count": count, "pct": round((count / max_count) * 100)}
        for word, count in counts
    ]

    return {
        "word_count": word_count,
        "char_count": len(cleaned),
        "sentence_count": max(1, len(sentences)),
        "paragraph_count": max(1, len(paragraphs)),
        "unique_words": unique_words,
        "lexical_diversity": round((unique_words / max(1, word_count)) * 100, 1),
        "reading_minutes": round(word_count / 200, 1),
        "avg_words_per_sentence": round(word_count / max(1, len(sentences)), 1),
        "top_keywords": top_keywords,
    }
