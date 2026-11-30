"""Serve the local text demo and its isolated Playwright sessions."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI, OpenAIError
from playwright.async_api import Browser, Error as PlaywrightError, Page, Playwright, async_playwright
from pydantic import BaseModel, ConfigDict, Field

from supercedric.agent import TextInterpreter
from supercedric.browser import new_crm_page
from supercedric.config import TextSettings, get_text_settings, get_voice_settings
from supercedric.espocrm import EspoCRM
from supercedric.session import DemoSession
from supercedric.voice import RealtimeVoice

WEB = Path(__file__).with_name("web")


class VoiceConnection(BaseModel):
    connection_id: str = Field(min_length=1, max_length=80)


class VoiceOffer(VoiceConnection):
    sdp: str = Field(min_length=1, max_length=65536)


class VoiceTurn(VoiceConnection):
    turn_id: str = Field(min_length=1, max_length=100)


class VoiceTurnSignal(VoiceTurn):
    action: Literal["begin", "discard"]


class VoiceReply(VoiceConnection):
    model_config = ConfigDict(extra="forbid")

    reply_number: int = Field(gt=1)


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=1000)
    proposal_id: str | None = Field(default=None, max_length=32)
    voice: VoiceTurn | None = None


class DemoRuntime:
    def __init__(self, settings: TextSettings, playwright: Playwright, interpreter: TextInterpreter, voice: RealtimeVoice) -> None:
        self.settings = settings
        self.playwright = playwright
        self.interpreter = interpreter
        self.voice = voice
        self.browser: Browser | None = None
        self.sessions: dict[str, DemoSession] = {}
        self.attached_session_id: str | None = None
        self.lock = asyncio.Lock()

    def attach_session(self, session_id: str, page: Page) -> None:
        self.sessions[session_id] = DemoSession(EspoCRM(page, self.settings.demo_url), self.interpreter, use_current_tab=True)
        self.attached_session_id = session_id

    async def create_session(self) -> tuple[str, DemoSession]:
        async with self.lock:
            cutoff = monotonic() - 30 * 60
            for session_id, session in list(self.sessions.items()):
                if session_id == self.attached_session_id:
                    continue
                if session.last_active < cutoff and not session.lock.locked():
                    self.sessions.pop(session_id)
                    await session.crm.page.context.close()
            if self.browser is None or not self.browser.is_connected():
                self.browser = await self.playwright.chromium.launch(channel=self.settings.browser_channel)
            page = await new_crm_page(self.browser)
            session_id = uuid4().hex
            session = DemoSession(EspoCRM(page, self.settings.demo_url), self.interpreter)
            self.sessions[session_id] = session
            return session_id, session

    def get_session(self, session_id: str) -> DemoSession:
        session = self.sessions.get(session_id)
        if session is None or session.crm.page.is_closed():
            raise HTTPException(status_code=404, detail="This session has ended. Reload to start a new one.")
        if session_id == self.attached_session_id:
            configured = urlsplit(self.settings.demo_url)
            current = urlsplit(session.crm.page.url)
            if (current.scheme, current.netloc) != (configured.scheme, configured.netloc):
                raise HTTPException(status_code=409, detail="Return to EspoCRM in the connected tab to continue.")
        session.last_active = monotonic()
        return session

    def voice_session(self, session_id: str, connection_id: str | None = None) -> DemoSession:
        if session_id != self.attached_session_id:
            raise HTTPException(status_code=404, detail="Open the docked Supercedric panel to use voice.")
        if connection_id is not None and self.voice.connection_id != connection_id:
            raise HTTPException(status_code=409, detail="Start voice again to reconnect the microphone.")
        return self.get_session(session_id)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_text_settings()
    async with async_playwright() as playwright, AsyncOpenAI(api_key=settings.api_key, timeout=20, max_retries=0) as client:
        voice = RealtimeVoice(client, get_voice_settings())
        runtime = DemoRuntime(settings, playwright, TextInterpreter(client, settings.model), voice)
        app.state.runtime = runtime
        try:
            yield
        finally:
            await voice.disconnect()
            if runtime.browser is not None:
                await runtime.browser.close()


app = FastAPI(title="Supercedric", lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=WEB), name="assets")


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.post("/api/sessions")
async def start_session(request: Request) -> dict:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Use an application/json session request.")
    runtime = request.app.state.runtime
    try:
        session_id, session = await runtime.create_session()
    except PlaywrightError as error:
        raise HTTPException(status_code=503, detail="The CRM browser could not start. Check the server browser setup.") from error
    return {"id": session_id, "example": runtime.settings.example, **session.snapshot()}


@app.get("/api/sessions/{session_id}")
async def session_state(request: Request, session_id: str) -> dict:
    runtime = request.app.state.runtime
    session = runtime.get_session(session_id)
    return {"example": runtime.settings.example, **session.snapshot()}


@app.post("/api/sessions/{session_id}/messages")
async def message(request: Request, session_id: str, body: ChatRequest) -> dict:
    runtime = request.app.state.runtime
    if body.voice:
        session = runtime.voice_session(session_id, body.voice.connection_id)
        return await session.submit(body.message, body.proposal_id, voice_turn=body.voice.turn_id)
    return await runtime.get_session(session_id).submit(body.message, body.proposal_id)


@app.post("/api/sessions/{session_id}/voice/connect")
async def connect_voice(request: Request, session_id: str, offer: VoiceOffer) -> dict:
    runtime = request.app.state.runtime
    session = runtime.voice_session(session_id)
    session.cancel_voice_turn()
    try:
        return {"sdp": await runtime.voice.connect(offer.connection_id, offer.sdp)}
    except ValueError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except OpenAIError as error:
        raise HTTPException(status_code=502, detail="OpenAI could not start the voice connection. Try again or continue by text.") from error


@app.post("/api/sessions/{session_id}/voice/turn")
async def voice_turn(request: Request, session_id: str, body: VoiceTurnSignal) -> Response:
    session = request.app.state.runtime.voice_session(session_id, body.connection_id)
    if body.action == "begin":
        session.begin_voice_turn(body.turn_id)
    else:
        session.cancel_voice_turn(body.turn_id)
    return Response(status_code=204)


@app.post("/api/sessions/{session_id}/voice/disconnect")
async def disconnect_voice(request: Request, session_id: str, body: VoiceConnection) -> Response:
    runtime = request.app.state.runtime
    if session_id == runtime.attached_session_id:
        session = runtime.sessions.get(session_id)
        if session and runtime.voice.connection_id == body.connection_id:
            session.cancel_voice_turn()
        await runtime.voice.disconnect(body.connection_id)
    return Response(status_code=204)


@app.post("/api/sessions/{session_id}/voice/speech")
async def speak_reply(request: Request, session_id: str, body: VoiceReply) -> Response:
    runtime = request.app.state.runtime
    session = runtime.voice_session(session_id, body.connection_id)
    text = session.speech_reply(body.reply_number)
    if text is None:
        raise HTTPException(status_code=409, detail="This reply is no longer current.")
    try:
        audio = await runtime.voice.synthesize(text)
    except (OpenAIError, ValueError) as error:
        raise HTTPException(status_code=502, detail="The transcript is ready, but speech generation failed.") from error

    runtime.voice_session(session_id, body.connection_id)
    if session.speech_reply(body.reply_number) != text:
        raise HTTPException(status_code=409, detail="This reply is no longer current.")
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.get("/api/sessions/{session_id}/frame")
async def browser_frame(request: Request, session_id: str) -> Response:
    page = request.app.state.runtime.get_session(session_id).crm.page
    headers = {"Cache-Control": "no-store"}
    if page.url == "about:blank":
        return Response(status_code=204, headers=headers)
    try:
        frame = await page.screenshot(type="jpeg", quality=72, timeout=2_000)
    except PlaywrightError:
        return Response(status_code=204, headers=headers)
    return Response(frame, media_type="image/jpeg", headers=headers)
