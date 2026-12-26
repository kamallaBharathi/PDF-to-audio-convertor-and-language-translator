"""Interactive quiz generator creating multiple-choice questions in the active language.

Works fully offline for English, Spanish, and all 8 Indic scripts (Telugu, Hindi,
Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati) using intact Unicode words
and localized question prompts.
"""

from __future__ import annotations

import hashlib
import random
import re

from modules.document_analytics import analyze_document, extract_words
from modules.summarization import split_sentences

_QUIZ_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "fill": "Fill in the blank based on the document: {blanked}",
        "fallback_q": "Which statement best matches the content of the document?",
        "fallback_ok": "Information presented directly in the translated document",
        "fallback_w1": "An unrelated weather forecast",
        "fallback_w2": "A software license notice",
        "fallback_w3": "Empty placeholder metadata",
        "source": "Source",
    },
    "te": {
        "fill": "పత్రం ఆధారంగా ఖాళీని పూరించండి: {blanked}",
        "fallback_q": "పత్రంలోని విషయానికి సరిపోయే సరైన వాక్యం ఏది?",
        "fallback_ok": "అనువదించిన పత్రంలో నేరుగా ఉన్న సమాచారం",
        "fallback_w1": "సంబంధం లేని వాతావరణ నివేదిక",
        "fallback_w2": "సాఫ్ట్‌వేర్ లైసెన్స్ ప్రకటన",
        "fallback_w3": "ఖాళీ మెటాడేటా",
        "source": "మూలం",
    },
    "hi": {
        "fill": "दस्तावेज़ के आधार पर रिक्त स्थान भरें: {blanked}",
        "fallback_q": "कौन-सा कथन दस्तावेज़ की सामग्री से सबसे अधिक मेल खाता है?",
        "fallback_ok": "अनुवादित दस्तावेज़ में सीधे दी गई जानकारी",
        "fallback_w1": "असंबंधित मौसम पूर्वानुमान",
        "fallback_w2": "सॉफ़्टवेयर लाइसेंस सूचना",
        "fallback_w3": "खाली मेटाडेटा",
        "source": "स्रोत",
    },
    "ta": {
        "fill": "ஆவணத்தின் அடிப்படையில் வெற்றிடத்தை நிரப்பவும்: {blanked}",
        "fallback_q": "ஆவண உள்ளடக்கத்துடன் பொருந்தும் சரியான கூற்று எது?",
        "fallback_ok": "மொழிபெயர்க்கப்பட்ட ஆவணத்தில் நேரடியாக உள்ள தகவல்",
        "fallback_w1": "தொடர்பில்லாத வானிலை அறிக்கை",
        "fallback_w2": "மென்பொருள் உரிம அறிவிப்பு",
        "fallback_w3": "காலியான மெட்டாடேட்டா",
        "source": "மூலம்",
    },
    "kn": {
        "fill": "ದಾಖಲೆಯ ಆಧಾರದ ಮೇಲೆ ಖಾಲಿ ಜಾಗವನ್ನು ಭರ್ತಿ ಮಾಡಿ: {blanked}",
        "fallback_q": "ದಾಖಲೆಯ ವಿಷಯಕ್ಕೆ ಯಾವ ಹೇಳಿಕೆ ಸರಿಯಾಗಿ ಹೊಂದಿಕೆಯಾಗುತ್ತದೆ?",
        "fallback_ok": "ಅನುವಾದಿಸಿದ ದಾಖಲೆಯಲ್ಲಿ ನೇರವಾಗಿ ಇರುವ ಮಾಹಿತಿ",
        "fallback_w1": "ಸಂಬಂಧವಿಲ್ಲದ ಹವಾಮಾನ ವರದಿ",
        "fallback_w2": "ಸಾಫ್ಟ್‌ವೇರ್ ಪರವಾನಗಿ ಸೂಚನೆ",
        "fallback_w3": "ಖಾಲಿ ಮೆಟಾಡೇಟಾ",
        "source": "ಮೂಲ",
    },
    "ml": {
        "fill": "രേഖയെ അടിസ്ഥാനമാക്കി വിട്ടഭാഗം പൂരിപ്പിക്കുക: {blanked}",
        "fallback_q": "രേഖയിലെ ഉള്ളടക്കവുമായി യോജിക്കുന്ന പ്രസ്താവന ഏത്?",
        "fallback_ok": "വിവർത്തനം ചെയ്ത രേഖയിൽ നേരിട്ടുള്ള വിവരം",
        "fallback_w1": "ബന്ധമില്ലാത്ത കാലാവസ്ഥാ റിപ്പോർട്ട്",
        "fallback_w2": "സോഫ്റ്റ്‌വെയർ ലൈസൻസ് അറിയിപ്പ്",
        "fallback_w3": "ശൂന്യമായ മെറ്റാഡാറ്റ",
        "source": "ഉറവിടം",
    },
    "bn": {
        "fill": "নথির ভিত্তিতে শূন্যস্থান পূরণ করুন: {blanked}",
        "fallback_q": "কোন বিবৃতিটি নথির বিষয়বস্তুর সাথে সবচেয়ে ভালো মেলে?",
        "fallback_ok": "অনূদিত নথিতে সরাসরি দেওয়া তথ্য",
        "fallback_w1": "অসম্পর্কিত আবহাওয়ার পূর্বাভাস",
        "fallback_w2": "সফটওয়্যার লাইসেন্স বিজ্ঞপ্তি",
        "fallback_w3": "খালি মেটাডেটা",
        "source": "উৎস",
    },
    "mr": {
        "fill": "दस्तऐवजाच्या आधारे रिकामी जागा भरा: {blanked}",
        "fallback_q": "कोणते विधान दस्तऐवजातील मजकुराशी जुळते?",
        "fallback_ok": "भाषांतरित दस्तऐवजात थेट दिलेली माहिती",
        "fallback_w1": "असंबंधित हवामान अंदाज",
        "fallback_w2": "सॉफ्टवेअर परवाना सूचना",
        "fallback_w3": "रिकामे मेटाडेटा",
        "source": "स्रोत",
    },
    "gu": {
        "fill": "દસ્તાવેજના આધારે ખાલી જગ્યા પૂરો: {blanked}",
        "fallback_q": "કયું વિધાન દસ્તાવેજની સામગ્રી સાથે બંધબેસે છે?",
        "fallback_ok": "અનુવાદિત દસ્તાવેજમાં સીધી આપેલી માહિતી",
        "fallback_w1": "અસંબંધિત હવામાન આગાહી",
        "fallback_w2": "સોફ્ટવેર લાઇસન્સ સૂચના",
        "fallback_w3": "ખાલી મેટાડેટા",
        "source": "સ્રોત",
    },
    "es": {
        "fill": "Complete el espacio en blanco según el documento: {blanked}",
        "fallback_q": "¿Qué afirmación coincide mejor con el contenido del documento?",
        "fallback_ok": "Información presentada directamente en el documento traducido",
        "fallback_w1": "Un pronóstico del tiempo no relacionado",
        "fallback_w2": "Un aviso de licencia de software",
        "fallback_w3": "Metadatos vacíos",
        "source": "Fuente",
    },
}


def _replace_term(sentence: str, term: str, replacement: str = "______") -> str:
    """Replace the first occurrence of term safely across Latin and Indic scripts."""
    escaped = re.escape(term)
    if term.isascii() and term.isalnum():
        replaced, count = re.subn(rf"\b{escaped}\b", replacement, sentence, count=1, flags=re.IGNORECASE)
        if count > 0:
            return replaced
    return sentence.replace(term, replacement, 1)


def _deterministic_rng(text: str) -> random.Random:
    digest = hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()
    return random.Random(int(digest[:12], 16))


def _pick_distractors(
    target: str,
    pool: list[str],
    rng: random.Random,
    labels: dict[str, str],
    count: int = 3,
) -> list[str]:
    target_lower = target.lower()
    seen: set[str] = set()
    unique_candidates: list[str] = []
    for w in pool:
        key = w.lower()
        if key != target_lower and key not in seen:
            seen.add(key)
            unique_candidates.append(w)

    rng.shuffle(unique_candidates)
    chosen = unique_candidates[:count]
    fallbacks = [labels["fallback_w1"], labels["fallback_w2"], labels["fallback_w3"]]
    for fb in fallbacks:
        if len(chosen) >= count:
            break
        if fb.lower() != target_lower and fb.lower() not in {c.lower() for c in chosen}:
            chosen.append(fb)
    return chosen


def build_quiz(text: str, max_questions: int = 5, lang: str = "en") -> list[dict]:
    """Generate multiple-choice quiz questions in the requested language."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []

    labels = _QUIZ_LABELS.get(lang, _QUIZ_LABELS["en"])
    sentences = split_sentences(cleaned)
    analytics = analyze_document(cleaned)
    keyword_pool = [kw["word"] for kw in analytics.get("top_keywords", []) if kw.get("word")]

    extra_words = [
        tok
        for tok in extract_words(cleaned)
        if len(tok) >= 3 and not tok.isdigit()
    ]
    full_pool: list[str] = []
    seen_pool: set[str] = set()
    for w in keyword_pool + extra_words[:60]:
        k = w.lower()
        if k not in seen_pool:
            seen_pool.add(k)
            full_pool.append(w)

    rng = _deterministic_rng(cleaned)
    questions: list[dict] = []
    used_sentences: set[str] = set()

    for kw in keyword_pool:
        if len(questions) >= max_questions:
            break
        matching = next(
            (
                s
                for s in sentences
                if s not in used_sentences and len(s) >= 15 and kw.lower() in s.lower()
            ),
            "",
        )
        if not matching:
            continue

        blanked = _replace_term(matching, kw, "______")
        if "______" not in blanked:
            continue

        correct_label = kw.capitalize() if kw.isascii() else kw
        distractors = _pick_distractors(kw, full_pool, rng, labels, count=3)
        formatted_distractors = [d.capitalize() if d.isascii() else d for d in distractors]

        options = [correct_label, *formatted_distractors]
        rng.shuffle(options)
        correct_index = options.index(correct_label)

        used_sentences.add(matching)
        questions.append(
            {
                "id": len(questions) + 1,
                "question": labels["fill"].format(blanked=blanked),
                "options": options,
                "correct_index": correct_index,
                "answer": correct_label,
                "explanation": matching,
                "source_label": labels["source"],
            }
        )

    if not questions:
        fallback_sentence = sentences[0] if sentences else cleaned[:220]
        correct_ans = labels["fallback_ok"]
        options = [correct_ans, labels["fallback_w1"], labels["fallback_w2"], labels["fallback_w3"]]
        questions.append(
            {
                "id": 1,
                "question": labels["fallback_q"],
                "options": options,
                "correct_index": 0,
                "answer": correct_ans,
                "explanation": fallback_sentence,
                "source_label": labels["source"],
            }
        )

    return questions


def grade_quiz(questions: list[dict], submitted_answers: dict[str, int]) -> dict:
    """Grade user-submitted quiz responses keyed by question id string."""
    total = len(questions)
    correct = 0
    results: list[dict] = []

    for q in questions:
        qid = str(q["id"])
        picked = submitted_answers.get(qid)
        is_correct = isinstance(picked, int) and picked == q["correct_index"]
        if is_correct:
            correct += 1
        results.append(
            {
                "id": q["id"],
                "picked": picked,
                "correct_index": q["correct_index"],
                "is_correct": is_correct,
                "answer": q["answer"],
                "explanation": q["explanation"],
            }
        )

    percentage = round((correct / total) * 100) if total else 0
    return {
        "total": total,
        "correct": correct,
        "percentage": percentage,
        "results": results,
    }
