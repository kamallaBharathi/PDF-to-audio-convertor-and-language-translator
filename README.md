# PDF to Audio Convertor and Language Translator

A complete, modular Python **Flask** web application that extracts text from PDFs, images (with optional Tesseract OCR), or plain text, automatically detects the source language, translates across **Telugu, Hindi, English, and 7 other languages**, generates **MP3 speech audio**, and provides **summarization, document analytics, study flashcards/quizzes, and document Q&A chat**.

## Supported Languages (10)

| Code | Language | Native Script |
| --- | --- | --- |
| `en` | English | English |
| `te` | Telugu | తెలుగు |
| `hi` | Hindi | हिन्दी |
| `ta` | Tamil | தமிழ் |
| `kn` | Kannada | ಕನ್ನಡ |
| `ml` | Malayalam | മലയാളം |
| `bn` | Bengali | বাংলা |
| `mr` | Marathi | मराठी |
| `gu` | Gujarati | ગુજરાતી |
| `es` | Spanish | Español |

## Quick Start

1. **Create a virtual environment (recommended):**
   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # macOS / Linux:
   source venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **(Optional) Install Tesseract OCR for scanned PDFs/images:**
   - Windows: download from UB Mannheim Tesseract installer and set `TESSERACT_CMD` if not on `PATH`.
   - macOS: `brew install tesseract`
   - Ubuntu/Debian: `sudo apt-get install tesseract-ocr`

4. **Run the application:**
   ```bash
   python app.py
   ```

5. **Open in your browser:**
   ```
   http://127.0.0.1:5000
   ```

## Project Structure

- `app.py` — Main Flask application factory, page routes, and JSON APIs
- `config.py` — Directory paths, upload limits, and 10-language metadata
- `modules/` — Modular NLP, PDF, OCR, translation, analytics, study mode, interactive quiz (`quizz.py`), chat, and TTS engines
- `utils/` — Safe file handling and audio duration helpers
- `templates/` — Clean Jinja2 HTML templates (`index`, `upload`, `language`, `features`, `player`, `result`)
- `static/` — CSS, JS, logo image, and generated audio folders
- `dataset/language_data/` — Language reference dataset (`languages.json`)
- `uploads/uploaded_pdfs/` — Stored user uploads
- `extracted_text/` — Cleaned extracted transcript (`extracted_content.txt`)
- `outputs/` — Exported translated text, summaries, and generated MP3 audio files

## Notes

- Translation uses `deep-translator` (GoogleTranslator backend, free & no API key required) with automatic chunking for long PDFs.
- Text-to-Speech uses `gTTS` to synthesize downloadable MP3 files for all 10 supported languages.
- Internet connectivity is required for `deep-translator` and `gTTS`. When offline, the app preserves the original text and shows clear, non-crashing notices.
