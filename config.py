"""Configuration settings for Online PDF Audio Translator."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Config:
    """Application configuration with safe local defaults."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-change-this-secret-key-in-production")
    MAX_CONTENT_LENGTH = None  # No file size limit for digital and scanned PDFs

    # Directory layout
    DATASET_DIR = BASE_DIR / "dataset" / "language_data"
    UPLOAD_FOLDER = BASE_DIR / "uploads" / "uploaded_pdfs"
    EXTRACTED_TEXT_DIR = BASE_DIR / "extracted_text"
    EXTRACTED_TEXT_FILE = EXTRACTED_TEXT_DIR / "extracted_content.txt"

    STATIC_DIR = BASE_DIR / "static"
    ORIGINAL_AUDIO_DIR = STATIC_DIR / "audio" / "original_audio"
    TRANSLATED_AUDIO_DIR = STATIC_DIR / "audio" / "translated_audio"

    OUTPUTS_DIR = BASE_DIR / "outputs"
    TRANSLATED_TEXT_DIR = OUTPUTS_DIR / "translated_text"
    SUMMARIES_DIR = OUTPUTS_DIR / "summaries"
    GENERATED_AUDIO_DIR = OUTPUTS_DIR / "generated_audio"

    ALLOWED_EXTENSIONS = {"pdf", "txt", "png", "jpg", "jpeg"}

    # 10 supported languages: Telugu, Hindi, English + 7 more languages
    SUPPORTED_LANGUAGES = {
        "en": {"name": "English", "native": "English", "gtts": "en", "region": "Global"},
        "te": {"name": "Telugu", "native": "తెలుగు", "gtts": "te", "region": "India"},
        "hi": {"name": "Hindi", "native": "हिन्दी", "gtts": "hi", "region": "India"},
        "ta": {"name": "Tamil", "native": "தமிழ்", "gtts": "ta", "region": "India"},
        "kn": {"name": "Kannada", "native": "ಕನ್ನಡ", "gtts": "kn", "region": "India"},
        "ml": {"name": "Malayalam", "native": "മലയാളം", "gtts": "ml", "region": "India"},
        "bn": {"name": "Bengali", "native": "বাংলা", "gtts": "bn", "region": "India"},
        "mr": {"name": "Marathi", "native": "मराठी", "gtts": "mr", "region": "India"},
        "gu": {"name": "Gujarati", "native": "ગુજરાતી", "gtts": "gu", "region": "India"},
        "es": {"name": "Spanish", "native": "Español", "gtts": "es", "region": "Global"},
    }

    DEFAULT_SOURCE_LANG = "auto"
    DEFAULT_TARGET_LANG = "te"
    TTS_CHUNK_SIZE = 3500  # Segment size per gTTS call (all segments are combined with no total limit)

    # Optional external OCR path on Windows/custom installs
    TESSERACT_CMD = os.environ.get("TESSERACT_CMD", "")

    @classmethod
    def ensure_directories(cls) -> None:
        """Create all required runtime directories if missing."""
        for folder in (
            cls.DATASET_DIR,
            cls.UPLOAD_FOLDER,
            cls.EXTRACTED_TEXT_DIR,
            cls.ORIGINAL_AUDIO_DIR,
            cls.TRANSLATED_AUDIO_DIR,
            cls.TRANSLATED_TEXT_DIR,
            cls.SUMMARIES_DIR,
            cls.GENERATED_AUDIO_DIR,
        ):
            folder.mkdir(parents=True, exist_ok=True)
