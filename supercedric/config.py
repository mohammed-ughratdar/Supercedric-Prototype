"""Server-side runtime configuration for the CRM demo."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv


def get_demo_url() -> str:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    url = os.environ.get("ESPOCRM_DEMO_URL", "").strip()
    if not url:
        raise ValueError("Set ESPOCRM_DEMO_URL in .env or in your environment.")

    try:
        parsed = urlsplit(url)
        valid = parsed.scheme in {"http", "https"} and bool(parsed.hostname)
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("ESPOCRM_DEMO_URL must be a complete HTTP or HTTPS URL.")
    return url


@dataclass(frozen=True)
class TextSettings:
    demo_url: str
    api_key: str = field(repr=False)
    model: str
    browser_channel: str | None
    example: str | None


@dataclass(frozen=True)
class VoiceSettings:
    model: str
    transcription_model: str
    speech_model: str
    speech_voice: str


def get_voice_settings() -> VoiceSettings | None:
    model = os.environ.get("OPENAI_REALTIME_MODEL", "").strip()
    transcription_model = os.environ.get("OPENAI_TRANSCRIPTION_MODEL", "").strip()
    speech_model = os.environ.get("OPENAI_SPEECH_MODEL", "").strip()
    speech_voice = os.environ.get("OPENAI_SPEECH_VOICE", "").strip() or os.environ.get("OPENAI_REALTIME_VOICE", "").strip()
    if not all((model, transcription_model, speech_model, speech_voice)):
        return None
    return VoiceSettings(model, transcription_model, speech_model, speech_voice)


def get_text_settings() -> TextSettings:
    demo_url = get_demo_url()
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    key_fd = os.environ.pop("SUPERCEDRIC_OPENAI_KEY_FD", None)
    if key_fd is not None:
        with os.fdopen(int(key_fd), encoding="utf-8") as key_file:
            api_key = key_file.read().strip()
    model = os.environ.get("OPENAI_TEXT_MODEL", "").strip()
    if not api_key or not model:
        raise ValueError("Set OPENAI_API_KEY and OPENAI_TEXT_MODEL in .env or in your environment.")
    opportunity = os.environ.get("ESPOCRM_EXAMPLE_OPPORTUNITY", "").strip()
    stage = os.environ.get("ESPOCRM_EXAMPLE_STAGE", "").strip()
    return TextSettings(
        demo_url=demo_url,
        api_key=api_key,
        model=model,
        browser_channel=os.environ.get("ESPOCRM_BROWSER_CHANNEL", "").strip() or None,
        example=f"Move {opportunity} to {stage}" if opportunity and stage else None,
    )
