"""Transcribe microphone input and synthesize approved transcript replies."""

import asyncio
from urllib.parse import urlsplit

from openai import AsyncOpenAI, OpenAIError

from supercedric.config import VoiceSettings


class RealtimeVoice:
    def __init__(self, client: AsyncOpenAI, settings: VoiceSettings | None) -> None:
        self.client = client
        self.settings = settings
        self.connection_id: str | None = None
        self.call_id: str | None = None
        self.lock = asyncio.Lock()

    async def connect(self, connection_id: str, sdp: str) -> str:
        settings = self.settings
        if settings is None:
            raise ValueError("Configure the Realtime, transcription, and speech settings in .env.")
        async with self.lock:
            await self._hang_up()
            answer = await self.client.realtime.calls.create(
                sdp=sdp,
                session={
                    "type": "realtime",
                    "model": settings.model,
                    "output_modalities": ["text"],
                    "audio": {
                        "input": {
                            "noise_reduction": {"type": "near_field"},
                            "transcription": {"model": settings.transcription_model, "language": "en"},
                            "turn_detection": {
                                "type": "server_vad",
                                "threshold": 0.5,
                                "prefix_padding_ms": 300,
                                "silence_duration_ms": 480,
                                "create_response": False,
                                "interrupt_response": False,
                            },
                        },
                    },
                },
            )
            self.connection_id = connection_id
            location = answer.response.headers.get("location", "")
            self.call_id = urlsplit(location).path.rsplit("/", 1)[-1] or None
            return answer.text

    async def synthesize(self, text: str) -> bytes:
        settings = self.settings
        if settings is None:
            raise ValueError("Configure OPENAI_SPEECH_MODEL and OPENAI_SPEECH_VOICE in .env.")
        audio = await self.client.audio.speech.create(
            model=settings.speech_model,
            voice=settings.speech_voice,
            input=text,
            response_format="wav",
        )
        return audio.content

    async def disconnect(self, connection_id: str | None = None) -> None:
        async with self.lock:
            if connection_id is None or connection_id == self.connection_id:
                await self._hang_up()

    async def _hang_up(self) -> None:
        call_id, self.call_id = self.call_id, None
        self.connection_id = None
        if call_id:
            try:
                await self.client.realtime.calls.hangup(call_id, timeout=3)
            except OpenAIError:
                pass
