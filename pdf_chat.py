"""Lightweight document Q&A retrieval engine working across all 10 supported languages.

Searches the translated target-language document first using intact Unicode words
(so Indic scripts like Telugu and Hindi match cleanly). If a user types an English
question against a translated document, matches the corresponding sentence index
from the original text and returns the answer in the target language.
"""

from __future__ import annotations

from modules.document_analytics import _STOPWORDS, extract_words
from modules.summarization import split_sentences

_NO_MATCH_MSG: dict[str, str] = {
    "en": "I could not find an exact match for those terms. Try asking about one of the main concepts or check the Summary tab.",
    "te": "ఆ పదాలకు ఖచ్చితమైన సమాచారం దొరకలేదు. దయచేసి ముఖ్య భావనల గురించి అడగండి లేదా సారాంశాన్ని చూడండి.",
    "hi": "उन शब्दों का सटीक मिलान नहीं मिला। कृपया मुख्य अवधारणाओं के बारे में पूछें या सारांश देखें।",
    "ta": "அந்தச் சொற்களுக்குப் பொருத்தமான தகவல் கிடைக்கவில்லை. முக்கிய கருத்துகளைப் பற்றி கேட்கவும்.",
    "kn": "ಆ ಪದಗಳಿಗೆ ನಿಖರವಾದ ಮಾಹಿತಿ ಸಿಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮುಖ್ಯ ಪರಿಕಲ್ಪನೆಗಳ ಬಗ್ಗೆ ಕೇಳಿ.",
    "ml": "ആ പദങ്ങൾക്ക് കൃത്യമായ വിവരം കണ്ടെത്താനായില്ല. പ്രധാന ആശയങ്ങളെക്കുറിച്ച് ചോദിക്കുക.",
    "bn": "সেই শব্দগুলোর সঠিক মিল পাওয়া যায়নি। মূল ধারণা সম্পর্কে জিজ্ঞাসা করুন।",
    "mr": "त्या शब्दांशी जुळणारी माहिती सापडली नाही. कृपया मुख्य संकल्पनांबद्दल विचारा.",
    "gu": "તે શબ્દો માટે ચોક્કસ માહિતી મળી નથી. કૃપા કરીને મુખ્ય વિષયો વિશે પૂછો.",
    "es": "No encontré una coincidencia exacta para esos términos. Intente preguntar sobre los conceptos principales.",
}


def answer_question(
    document_text: str,
    question: str,
    fallback_source_text: str = "",
    lang: str = "en",
) -> str:
    """Return the most relevant passages in the active target language."""
    sentences = split_sentences(document_text)
    if not sentences:
        return "No document text is loaded yet. Please upload a PDF or paste text first."

    q_tokens = {
        tok.lower()
        for tok in extract_words(question or "")
        if len(tok) >= 2 and tok.lower() not in _STOPWORDS
    }

    if not q_tokens:
        return " ".join(sentences[:2])

    ranked: list[tuple[int, str]] = []
    for sent in sentences:
        s_tokens = {tok.lower() for tok in extract_words(sent)}
        overlap = len(q_tokens & s_tokens)
        if overlap > 0:
            ranked.append((overlap, sent))

    if ranked:
        ranked.sort(key=lambda item: item[0], reverse=True)
        return " ".join(item[1] for item in ranked[:3])

    # Cross-language bridge: if user asked in English/source against translated text,
    # map the best matching original sentence index to the translated sentence!
    if fallback_source_text and fallback_source_text.strip() != document_text.strip():
        src_sentences = split_sentences(fallback_source_text)
        src_ranked: list[tuple[int, int]] = []
        for idx, sent in enumerate(src_sentences):
            s_tokens = {tok.lower() for tok in extract_words(sent)}
            overlap = len(q_tokens & s_tokens)
            if overlap > 0:
                src_ranked.append((overlap, idx))
        if src_ranked:
            src_ranked.sort(key=lambda item: item[0], reverse=True)
            mapped: list[str] = []
            for _, src_idx in src_ranked[:2]:
                if src_idx < len(sentences):
                    mapped.append(sentences[src_idx])
            if mapped:
                return " ".join(mapped)

    return _NO_MATCH_MSG.get(lang, _NO_MATCH_MSG["en"])
