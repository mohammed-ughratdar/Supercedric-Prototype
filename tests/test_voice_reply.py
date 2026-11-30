import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import HTTPException

from supercedric.agent import Intent
from supercedric.app import VoiceReply, speak_reply
from supercedric.session import DemoSession


class VoiceReplyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.session = DemoSession(AsyncMock(), AsyncMock(return_value=Intent(action="help", opportunity=None, stage=None)))
        self.voice = SimpleNamespace(synthesize=AsyncMock(return_value=b"speech"))
        runtime = SimpleNamespace(voice=self.voice, voice_session=lambda session_id, connection_id: self.session)
        self.request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(runtime=runtime)))
        turn = await self.session.submit("What can you do?")
        self.reply = VoiceReply(connection_id="connected", reply_number=turn["reply_number"])
        self.text = turn["messages"][-1]["text"]

    async def test_synthesizes_the_displayed_reply(self):
        response = await speak_reply(self.request, "session", self.reply)
        self.voice.synthesize.assert_awaited_once_with(self.text)
        self.assertEqual(response.body, b"speech")
        self.assertEqual(response.media_type, "audio/wav")

    async def test_interruption_discards_audio_that_was_still_generating(self):
        async def synthesize(text):
            self.session.begin_voice_turn("new-turn")
            return b"stale audio"

        self.voice.synthesize.side_effect = synthesize
        with self.assertRaises(HTTPException) as failure:
            await speak_reply(self.request, "session", self.reply)
        self.assertEqual(failure.exception.status_code, 409)
