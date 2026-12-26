"""Study mode generator creating localized flashcards and comprehension prompts.

Uses the active target/translated text so flashcards and key terms match the same
language selected by the user across all 10 supported languages.
"""

from __future__ import annotations

import re

from modules.document_analytics import analyze_document
from modules.summarization import split_sentences

_PROMPTS: dict[str, dict[str, str]] = {
    "en": {
        "fill": "Fill in the blank: {cloze}",
        "summarize": "Summarize the key idea from this passage.",
        "concept": "Concept {idx}",
        "review": "How does the document describe '{kw}'?",
        "reveal": "Reveal Answer",
    },
    "te": {
        "fill": "ఖాళీని పూరించండి: {cloze}",
        "summarize": "ఈ భాగం నుండి ముఖ్య భావాన్ని సంగ్రహించండి.",
        "concept": "భావన {idx}",
        "review": "పత్రం '{kw}' గురించి ఎలా వివరిస్తుంది?",
        "reveal": "సమాధానం చూడండి",
    },
    "hi": {
        "fill": "रिक्त स्थान भरें: {cloze}",
        "summarize": "इस अनुच्छेद के मुख्य विचार का सारांश दें।",
        "concept": "अवधारणा {idx}",
        "review": "दस्तावेज़ '{kw}' का वर्णन कैसे करता है?",
        "reveal": "उत्तर देखें",
    },
    "ta": {
        "fill": "வெற்றிடத்தை நிரப்பவும்: {cloze}",
        "summarize": "இந்த பகுதியின் முக்கிய கருத்தை சுருக்கவும்.",
        "concept": "கருத்து {idx}",
        "review": "ஆவணம் '{kw}' பற்றி எவ்வாறு விளக்குகிறது?",
        "reveal": "பதிலைக் காண்க",
    },
    "kn": {
        "fill": "ಖಾಲಿ ಜಾಗವನ್ನು ಭರ್ತಿ ಮಾಡಿ: {cloze}",
        "summarize": "ಈ ಭಾಗದ ಮುಖ್ಯ ಆಶಯವನ್ನು ಸಂಕ್ಷಿಪ್ತವಾಗಿ ಹೇಳಿ.",
        "concept": "ಪರಿಕಲ್ಪನೆ {idx}",
        "review": "ದಾಖಲೆಯು '{kw}' ಅನ್ನು ಹೇಗೆ ವಿವರಿಸುತ್ತದೆ?",
        "reveal": "ಉತ್ತರ ನೋಡಿ",
    },
    "ml": {
        "fill": "വിട്ടഭാഗം പൂരിപ്പിക്കുക: {cloze}",
        "summarize": "ഈ ഭാഗത്തിലെ പ്രധാന ആശയം സംഗ്രഹിക്കുക.",
        "concept": "ആശയം {idx}",
        "review": "രേഖ '{kw}' എങ്ങനെ വിവരിക്കുന്നു?",
        "reveal": "ഉത്തരം കാണുക",
    },
    "bn": {
        "fill": "শূন্যস্থান পূরণ করুন: {cloze}",
        "summarize": "এই অংশের মূল ধারণা সংক্ষেপে বলুন।",
        "concept": "ধারণা {idx}",
        "review": "নথিতে '{kw}' কীভাবে বর্ণনা করা হয়েছে?",
        "reveal": "উত্তর দেখুন",
    },
    "mr": {
        "fill": "रिकामी जागा भरा: {cloze}",
        "summarize": "या उताऱ्यातील मुख्य कल्पना थोडक्यात सांगा.",
        "concept": "संकल्पना {idx}",
        "review": "दस्तऐवजात '{kw}' चे वर्णन कसे केले आहे?",
        "reveal": "उत्तर पहा",
    },
    "gu": {
        "fill": "ખાલી જગ્યા પૂરો: {cloze}",
        "summarize": "આ ફકરાનો મુખ્ય વિચાર ટૂંકમાં જણાવો.",
        "concept": "વિભાવના {idx}",
        "review": "દસ્તાવેજ '{kw}' નું વર્ણન કેવી રીતે કરે છે?",
        "reveal": "જવાબ જુઓ",
    },
    "es": {
        "fill": "Complete el espacio en blanco: {cloze}",
        "summarize": "Resuma la idea principal de este pasaje.",
        "concept": "Concepto {idx}",
        "review": "¿Cómo describe el documento '{kw}'?",
        "reveal": "Ver respuesta",
    },
}


def _replace_word_unicode(sentence: str, kw: str) -> str:
    """Safely blank out kw across both Latin and Indic scripts."""
    escaped = re.escape(kw)
    if kw.isascii() and kw.isalnum():
        return re.sub(rf"\b{escaped}\b", "______", sentence, count=1, flags=re.IGNORECASE)
    return sentence.replace(kw, "______", 1)


def build_study_kit(text: str, max_cards: int = 6, lang: str = "en") -> dict:
    """Build interactive flashcards and comprehension questions in the selected language."""
    labels = _PROMPTS.get(lang, _PROMPTS["en"])
    sentences = split_sentences(text)
    analytics = analyze_document(text)
    keywords = [kw["word"] for kw in analytics["top_keywords"][:max_cards]]

    flashcards: list[dict] = []
    for kw in keywords:
        matching = next(
            (s for s in sentences if kw.lower() in s.lower()),
            "",
        )
        if matching:
            cloze = _replace_word_unicode(matching, kw)
            term_display = kw.capitalize() if kw.isascii() else kw
            flashcards.append(
                {
                    "term": term_display,
                    "prompt": labels["fill"].format(cloze=cloze),
                    "answer": matching,
                    "reveal_label": labels["reveal"],
                }
            )

    if not flashcards and sentences:
        for idx, sent in enumerate(sentences[:max_cards], start=1):
            flashcards.append(
                {
                    "term": labels["concept"].format(idx=idx),
                    "prompt": labels["summarize"],
                    "answer": sent,
                    "reveal_label": labels["reveal"],
                }
            )

    review_questions = [labels["review"].format(kw=kw) for kw in keywords[:4]]

    return {
        "flashcards": flashcards,
        "review_questions": review_questions,
        "key_terms": keywords,
        "reveal_label": labels["reveal"],
    }
