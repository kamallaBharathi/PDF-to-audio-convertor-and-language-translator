"""Online PDF Audio Translator - Flask Web Application.

Supports PDF/TXT/Image upload, OCR fallback, text cleaning, automatic language
detection, translation across Telugu, Hindi, English, and 7 other languages,
extractive summarization, document analytics, study mode flashcards/quiz,
document-grounded Q&A chat, and MP3 text-to-speech playback & download.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

from config import Config
from modules.document_analytics import analyze_document
from modules.language_detection import detect_language, get_language_label
from modules.pdf_chat import answer_question
from modules.pdf_processing import process_uploaded_document
from modules.quizz import build_quiz, grade_quiz
from modules.study_mode import build_study_kit
from modules.summarization import generate_summary
from modules.text_cleaning import clean_text
from modules.text_to_speech import generate_speech_file
from modules.translation import translate_text
from utils.audio_handler import get_audio_duration_estimate
from utils.file_handler import (
    allowed_file,
    read_text_safe,
    safe_resolve,
    save_text_output,
    save_uploaded_file,
)


def create_app() -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    app.config.from_object(Config)
    Config.ensure_directories()

    # In-memory lightweight document store keyed by session token
    # (for production multi-worker deploys, replace with Redis or SQLite).
    app.extensions["doc_store"] = {}

    def _get_store() -> dict:
        sid = session.get("session_id")
        if not sid:
            sid = os.urandom(16).hex()
            session["session_id"] = sid
        store = app.extensions["doc_store"]
        if sid not in store:
            store[sid] = {
                "filename": "",
                "page_count": 0,
                "method": "",
                "raw_text": "",
                "cleaned_text": "",
                "source_lang": "en",
                "detected_lang": "en",
                "target_lang": Config.DEFAULT_TARGET_LANG,
                "translated_text": "",
                "translation_ok": True,
                "translation_warning": "",
                "translation_engine": "",
                "summary": "",
                "bullet_points": [],
                "original_audio": "",
                "translated_audio": "",
                "translated_file": "",
                "summary_file": "",
                "updated_at": "",
            }
        return store[sid]

    @app.context_processor
    def inject_globals() -> dict:
        return {
            "languages": Config.SUPPORTED_LANGUAGES,
            "current_year": datetime.now().year,
        }

    # ------------------------------------------------------------------
    # Page routes
    # ------------------------------------------------------------------

    @app.route("/")
    def index():
        state = _get_store()
        return render_template("index.html", state=state)

    @app.route("/upload", methods=["GET", "POST"])
    def upload():
        state = _get_store()
        if request.method == "POST":
            pasted_text = request.form.get("pasted_text", "").strip()
            file = request.files.get("document")

            if file and file.filename:
                if not allowed_file(file.filename, Config.ALLOWED_EXTENSIONS, file.mimetype or ""):
                    flash("Unsupported file format. Please upload a PDF (digital or scanned), TXT, PNG, or JPG.", "error")
                    return redirect(url_for("upload"))

                saved_path = save_uploaded_file(file, Config.UPLOAD_FOLDER)
                result = process_uploaded_document(saved_path)

                if not result["text"].strip():
                    flash(
                        result.get("warning")
                        or "No readable text could be extracted from this file.",
                        "error",
                    )
                    return redirect(url_for("upload"))

                cleaned = clean_text(result["text"])
                detected = detect_language(cleaned)

                state.update(
                    {
                        "filename": saved_path.name,
                        "page_count": result.get("pages", 1),
                        "method": result.get("method", "direct"),
                        "raw_text": result["text"],
                        "cleaned_text": cleaned,
                        "source_lang": detected,
                        "detected_lang": detected,
                        "translated_text": "",
                        "translation_ok": True,
                        "translation_warning": "",
                        "translation_engine": "",
                        "summary": "",
                        "bullet_points": [],
                        "original_audio": "",
                        "translated_audio": "",
                        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    }
                )
                save_text_output(cleaned, Config.EXTRACTED_TEXT_FILE)

                if result.get("warning"):
                    flash(result["warning"], "warning")
                else:
                    flash(
                        f"Extracted {len(cleaned.split())} words using {result.get('method', 'parser')}.",
                        "success",
                    )
                return redirect(url_for("language"))

            if pasted_text:
                cleaned = clean_text(pasted_text)
                detected = detect_language(cleaned)
                state.update(
                    {
                        "filename": "pasted_notes.txt",
                        "page_count": 1,
                        "method": "direct_text",
                        "raw_text": pasted_text,
                        "cleaned_text": cleaned,
                        "source_lang": detected,
                        "detected_lang": detected,
                        "translated_text": "",
                        "translation_ok": True,
                        "translation_warning": "",
                        "translation_engine": "",
                        "summary": "",
                        "bullet_points": [],
                        "original_audio": "",
                        "translated_audio": "",
                        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    }
                )
                save_text_output(cleaned, Config.EXTRACTED_TEXT_FILE)
                flash("Text loaded and cleaned successfully.", "success")
                return redirect(url_for("language"))

            flash("Please choose a file or paste text to continue.", "error")
            return redirect(url_for("upload"))

        return render_template("upload.html", state=state)

    @app.route("/language", methods=["GET", "POST"])
    def language():
        state = _get_store()
        if not state["cleaned_text"]:
            flash("Please upload a document or paste text first.", "warning")
            return redirect(url_for("upload"))

        if request.method == "POST":
            source_lang = request.form.get("source_lang", "auto")
            target_lang = request.form.get("target_lang", Config.DEFAULT_TARGET_LANG)
            generate_audio = request.form.get("generate_audio") == "on"

            if target_lang not in Config.SUPPORTED_LANGUAGES:
                flash("Selected target language is not supported.", "error")
                return redirect(url_for("language"))

            resolved_source = (
                state.get("detected_lang") or detect_language(state["cleaned_text"])
                if source_lang == "auto"
                else source_lang
            )

            translation_result = translate_text(
                state["cleaned_text"],
                source_lang=resolved_source,
                target_lang=target_lang,
            )

            translated = translation_result.get("translated_text", "")
            translation_ok = bool(translation_result.get("ok", bool(translated.strip())))
            translation_warning = translation_result.get("warning", "")
            translation_engine = translation_result.get("engine", "")
            feature_source = translated if (translation_ok and translated.strip()) else state["cleaned_text"]
            summary_data = generate_summary(feature_source, max_sentences=4)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            trans_filename = f"translated_{target_lang}_{timestamp}.txt"
            sum_filename = f"summary_{timestamp}.txt"

            if translation_ok and translated.strip():
                save_text_output(translated, Config.TRANSLATED_TEXT_DIR / trans_filename)
                state["translated_file"] = trans_filename
            else:
                state["translated_file"] = ""

            save_text_output(
                summary_data["summary"] + "\n\nKey Points:\n- " + "\n- ".join(summary_data["bullets"]),
                Config.SUMMARIES_DIR / sum_filename,
            )

            previous_target = state.get("target_lang")
            state["source_lang"] = resolved_source
            if not state.get("detected_lang"):
                state["detected_lang"] = detect_language(state["cleaned_text"])
            state["target_lang"] = target_lang
            state["translated_text"] = translated
            state["translation_ok"] = translation_ok
            state["translation_warning"] = translation_warning
            state["translation_engine"] = translation_engine
            state["summary"] = summary_data["summary"]
            state["bullet_points"] = summary_data["bullets"]
            state["summary_file"] = sum_filename
            if previous_target != target_lang or not translation_ok:
                state["translated_audio"] = ""
            state["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")

            if translation_warning:
                flash(translation_warning, "warning" if translation_ok else "error")

            if generate_audio and translation_ok and translated.strip():
                with ThreadPoolExecutor(max_workers=2) as pool:
                    orig_future = pool.submit(
                        generate_speech_file,
                        state["cleaned_text"],
                        lang=resolved_source if resolved_source in Config.SUPPORTED_LANGUAGES else "en",
                        output_dir=Config.ORIGINAL_AUDIO_DIR,
                        prefix="original",
                    )
                    trans_future = pool.submit(
                        generate_speech_file,
                        translated,
                        lang=target_lang,
                        output_dir=Config.TRANSLATED_AUDIO_DIR,
                        prefix=f"translated_{target_lang}",
                    )
                    orig_audio = orig_future.result()
                    trans_audio = trans_future.result()
                if orig_audio.get("filename"):
                    state["original_audio"] = orig_audio["filename"]
                if trans_audio.get("filename"):
                    state["translated_audio"] = trans_audio["filename"]
                    src_file = Config.TRANSLATED_AUDIO_DIR / trans_audio["filename"]
                    if src_file.exists():
                        (Config.GENERATED_AUDIO_DIR / trans_audio["filename"]).write_bytes(
                            src_file.read_bytes()
                        )
                if orig_audio.get("warning"):
                    flash(orig_audio["warning"], "warning")
                if trans_audio.get("warning"):
                    flash(trans_audio["warning"], "warning")

            if translation_ok:
                flash(
                    f"Translated from {get_language_label(resolved_source)} to {get_language_label(target_lang)} successfully.",
                    "success",
                )
            return redirect(url_for("result"))

        return render_template("language.html", state=state)

    def _get_feature_context(state: dict) -> tuple[str, str, bool]:
        """Use the translated target-language text for all Features when available."""
        if state.get("translation_ok") and state.get("translated_text", "").strip():
            return state["translated_text"], state.get("target_lang", "en"), True
        return state.get("cleaned_text", ""), state.get("source_lang", "en"), False

    @app.route("/features")
    def features():
        state = _get_store()
        if not state["cleaned_text"]:
            flash("Upload a document to unlock analytics, summaries, and study mode.", "warning")
            return redirect(url_for("upload"))

        feature_text, feature_lang, using_translated = _get_feature_context(state)
        analytics = analyze_document(feature_text)
        summary_data = generate_summary(feature_text, max_sentences=4)
        state["summary"] = summary_data["summary"]
        state["bullet_points"] = summary_data["bullets"]

        study_kit = build_study_kit(feature_text, lang=feature_lang)
        quiz_items = build_quiz(feature_text, max_questions=5, lang=feature_lang)
        audio_est = get_audio_duration_estimate(feature_text)

        return render_template(
            "features.html",
            state=state,
            analytics=analytics,
            study_kit=study_kit,
            quiz_items=quiz_items,
            audio_est=audio_est,
            feature_lang=feature_lang,
            feature_lang_label=get_language_label(feature_lang),
            using_translated=using_translated,
        )

    @app.route("/player")
    def player():
        state = _get_store()
        if not state["cleaned_text"]:
            flash("Upload and translate a document first to use the audio player.", "warning")
            return redirect(url_for("upload"))

        return render_template(
            "player.html",
            state=state,
            orig_duration=get_audio_duration_estimate(state["cleaned_text"]),
            trans_duration=get_audio_duration_estimate(state["translated_text"] or state["cleaned_text"]),
        )

    @app.route("/result")
    def result():
        state = _get_store()
        if not state["cleaned_text"]:
            flash("No processed document yet. Upload a file to begin.", "warning")
            return redirect(url_for("upload"))

        analytics = analyze_document(state["cleaned_text"])
        return render_template("result.html", state=state, analytics=analytics)

    # ------------------------------------------------------------------
    # JSON API routes for interactive features
    # ------------------------------------------------------------------

    @app.route("/api/generate-audio", methods=["POST"])
    def api_generate_audio():
        state = _get_store()
        payload = request.get_json(silent=True) or {}
        track = payload.get("track", "translated")

        text = state["translated_text"] if track == "translated" else state["cleaned_text"]
        lang = state["target_lang"] if track == "translated" else state["source_lang"]

        if not text.strip():
            return jsonify({"ok": False, "error": "No text available for audio synthesis."}), 400

        output_dir = (
            Config.TRANSLATED_AUDIO_DIR if track == "translated" else Config.ORIGINAL_AUDIO_DIR
        )
        res = generate_speech_file(
            text,
            lang=lang,
            output_dir=output_dir,
            prefix=track,
        )

        if not res.get("filename"):
            return jsonify(
                {
                    "ok": False,
                    "engine": res.get("engine", "browser_fallback"),
                    "error": res.get("warning", "Audio synthesis failed."),
                }
            ), 502

        if track == "translated":
            state["translated_audio"] = res["filename"]
            src = output_dir / res["filename"]
            if src.exists():
                (Config.GENERATED_AUDIO_DIR / res["filename"]).write_bytes(src.read_bytes())
        else:
            state["original_audio"] = res["filename"]

        audio_url = url_for("serve_audio", track=track, filename=res["filename"])
        download_url = (
            url_for("download_output", kind="audio", filename=res["filename"])
            if track == "translated"
            else audio_url
        )
        return jsonify(
            {
                "ok": True,
                "url": audio_url,
                "download_url": download_url,
                "filename": res["filename"],
                "engine": res.get("engine", ""),
                "voice": res.get("voice", ""),
                "warning": res.get("warning", ""),
            }
        )

    @app.route("/api/player-texts")
    def api_player_texts():
        state = _get_store()
        return jsonify(
            {
                "ok": True,
                "original": {
                    "text": state.get("cleaned_text", ""),
                    "lang": state.get("source_lang", "en"),
                },
                "translated": {
                    "text": state.get("translated_text", ""),
                    "lang": state.get("target_lang", "te"),
                },
            }
        )

    @app.route("/api/chat", methods=["POST"])
    def api_chat():
        state = _get_store()
        if not state["cleaned_text"]:
            return jsonify({"ok": False, "error": "Please upload a document first."}), 400

        payload = request.get_json(silent=True) or {}
        question = str(payload.get("question", "")).strip()
        if not question:
            return jsonify({"ok": False, "error": "Please enter a question."}), 400

        feature_text, feature_lang, _ = _get_feature_context(state)
        answer = answer_question(
            feature_text,
            question,
            fallback_source_text=state.get("cleaned_text", ""),
            lang=feature_lang,
        )
        return jsonify({"ok": True, "answer": answer, "lang": feature_lang})

    @app.route("/api/quiz", methods=["GET", "POST"])
    def api_quiz():
        state = _get_store()
        if not state["cleaned_text"]:
            return jsonify({"ok": False, "error": "Please upload a document first."}), 400

        feature_text, feature_lang, _ = _get_feature_context(state)
        questions = build_quiz(feature_text, max_questions=5, lang=feature_lang)
        if request.method == "POST":
            payload = request.get_json(silent=True) or {}
            submitted = payload.get("answers", {})
            if not isinstance(submitted, dict):
                submitted = {}
            coerced = {}
            for k, v in submitted.items():
                try:
                    coerced[str(k)] = int(v)
                except (TypeError, ValueError):
                    continue
            return jsonify({"ok": True, "lang": feature_lang, **grade_quiz(questions, coerced)})

        return jsonify({"ok": True, "lang": feature_lang, "questions": questions})

    @app.route("/api/languages")
    def api_languages():
        return jsonify(Config.SUPPORTED_LANGUAGES)

    # ------------------------------------------------------------------
    # Safe download & audio streaming routes
    # ------------------------------------------------------------------

    @app.route("/audio/<track>/<filename>")
    def serve_audio(track: str, filename: str):
        base = Config.TRANSLATED_AUDIO_DIR if track == "translated" else Config.ORIGINAL_AUDIO_DIR
        target = safe_resolve(base, filename)
        if not target or not target.exists():
            return "Audio file not found", 404
        return send_from_directory(str(base), target.name)

    @app.route("/download/<kind>/<filename>")
    def download_output(kind: str, filename: str):
        mapping = {
            "extracted": Config.EXTRACTED_TEXT_DIR,
            "translated": Config.TRANSLATED_TEXT_DIR,
            "summary": Config.SUMMARIES_DIR,
            "audio": Config.GENERATED_AUDIO_DIR,
        }
        base = mapping.get(kind)
        if not base:
            return "Invalid download category", 400

        target = safe_resolve(base, filename)
        if not target or not target.exists():
            return "Requested file not found", 404
        return send_from_directory(str(base), target.name, as_attachment=True)

    @app.route("/health")
    def health():
        return jsonify({"status": "ok", "languages": len(Config.SUPPORTED_LANGUAGES)})

    @app.route("/extracted-preview")
    def extracted_preview():
        return jsonify({"text": read_text_safe(Config.EXTRACTED_TEXT_FILE)})

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
