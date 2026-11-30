import asyncio
import unittest
from unittest.mock import ANY, AsyncMock

from supercedric.agent import Intent
from supercedric.espocrm import CRMError, Opportunity, OpportunityLookupError, OpportunityStageChange, SaveInterrupted
from supercedric.session import DemoSession


class ConfirmationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.crm = AsyncMock()
        self.crm.prepare_stage_change.side_effect = self.prepare
        self.crm.revise_stage_change.side_effect = lambda change, stage: self.prepare(change.name, stage)
        self.crm.save_stage_change.return_value = "https://crm.example/#Opportunity/view/deal"
        self.interpret = AsyncMock(return_value=Intent(action="change", opportunity="Demo Deal", stage="Proposal"))
        self.session = DemoSession(self.crm, self.interpret)

    @staticmethod
    def prepare(opportunity, stage):
        return OpportunityStageChange(opportunity, "https://crm.example/#Opportunity/view/deal", "Prospecting", stage)

    async def test_correction_invalidates_old_confirmation_and_save_runs_once(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        self.interpret.return_value = Intent(action="change", opportunity=None, stage="Negotiation")
        await self.session.submit("Actually, make it Negotiation", original)
        revised = self.session.snapshot()["proposal"]
        self.assertNotEqual(revised["id"], original)
        self.assertEqual(revised["target_stage"], "Negotiation")

        await self.session.submit("yes", original)
        self.crm.save_stage_change.assert_not_awaited()

        await asyncio.gather(
            self.session.submit("yes", revised["id"]),
            self.session.submit("yes", revised["id"]),
        )
        self.crm.save_stage_change.assert_awaited_once_with(self.prepare("Demo Deal", "Negotiation"), can_save=ANY)
        self.assertEqual(self.session.snapshot()["verified"]["target_stage"], "Negotiation")

    async def test_question_keeps_the_pending_proposal(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        self.interpret.return_value = Intent(action="status", opportunity=None, stage=None)
        await self.session.submit("What stage is it in now?", original)
        self.assertEqual(self.session.snapshot()["proposal"]["id"], original)
        self.assertIn("Prospecting", self.session.snapshot()["messages"][-1]["text"])
        self.crm.save_stage_change.assert_not_awaited()

    async def test_unsupported_voice_edit_revokes_pending_confirmation(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        self.interpret.return_value = Intent(action="unsupported_edit", opportunity=None, stage=None)
        self.session.begin_voice_turn("probability")
        response = await self.session.submit("Could you update the probability to 95?", original, voice_turn="probability")
        self.assertIsNone(response["proposal"])
        self.assertIn("Stage field", response["reply"])
        self.assertIn("discarded", response["reply"])
        self.crm.discard_stage_change.assert_awaited_once_with(self.prepare("Demo Deal", "Proposal"))
        await self.session.submit("Yes, save it", original)
        self.crm.save_stage_change.assert_not_awaited()
        self.interpret.return_value = Intent(action="change", opportunity=None, stage="Negotiation")
        response = await self.session.submit("Move it to Negotiation")
        self.assertNotEqual(response["proposal"]["id"], original)
        self.assertEqual(response["proposal"]["target_stage"], "Negotiation")

    async def test_unclear_voice_turns_keep_the_preview_open_for_a_retry(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        turns = (
            ("Sim.", Intent(action="change", opportunity=None, stage=None)),
            ("Give me place.", Intent(action="help", opportunity=None, stage=None)),
            ("Sear it.", Intent(action="change", opportunity=None, stage=None)),
            ("Yes, David.", Intent(action="help", opportunity=None, stage=None)),
            ("Save it?", Intent(action="help", opportunity=None, stage=None)),
            ("Steroid.", Intent(action="change", opportunity="Steroid", stage=None)),
        )
        for text, intent in turns:
            self.interpret.return_value = intent
            self.session.begin_voice_turn(text)
            response = await self.session.submit(text, original, voice_turn=text)
            self.assertIsNotNone(response["proposal"], text)
            self.assertEqual(response["proposal"]["id"], original)
            self.assertIn("Repeat your confirmation", response["reply"])
        self.crm.prepare_stage_change.assert_awaited_once()
        self.crm.revise_stage_change.assert_not_awaited()
        self.crm.save_stage_change.assert_not_awaited()

    async def test_voice_accepts_direct_and_polite_confirmation(self):
        phrases = ("Save it.", "Save it, please.", "Could you please save this change?", "No, I am saying you to save it.")
        for text in phrases:
            with self.subTest(text=text):
                self.crm.save_stage_change.reset_mock()
                await self.session.submit("Move Demo Deal to Proposal")
                original = self.session.snapshot()["proposal"]["id"]
                self.session.begin_voice_turn("confirmation")
                response = await self.session.submit(text, original, voice_turn="confirmation")
                self.crm.save_stage_change.assert_awaited_once_with(self.prepare("Demo Deal", "Proposal"), can_save=ANY)
                self.assertEqual(response["phase"], "verified")

    async def test_mentions_of_save_do_not_apply_the_preview(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        self.interpret.return_value = Intent(action="help", opportunity=None, stage=None)
        for text in ("How do I save it?", "I didn't say save it.", "Save it if I say yes.", "Save it and change the stage."):
            with self.subTest(text=text):
                await self.session.submit(text, original)
                self.crm.save_stage_change.assert_not_awaited()
                self.assertEqual(self.session.snapshot()["proposal"]["id"], original)

    async def test_go_back_discards_the_active_preview(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        response = await self.session.submit("Go back.", original)
        self.assertIsNone(response["proposal"])
        self.assertEqual(response["phase"], "ready")
        self.crm.discard_stage_change.assert_awaited_once_with(self.prepare("Demo Deal", "Proposal"))
        await self.session.submit("Save it, please.", original)
        self.crm.save_stage_change.assert_not_awaited()

    async def test_failed_correction_cannot_save_original_proposal(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        self.interpret.return_value = Intent(action="change", opportunity=None, stage="Unavailable")
        self.crm.revise_stage_change.side_effect = CRMError("Choose an available stage.")
        await self.session.submit("Actually, make it Unavailable", original)
        self.assertIsNone(self.session.snapshot()["proposal"])
        await self.session.submit("yes", original)
        self.crm.save_stage_change.assert_not_awaited()

    async def test_failed_lookup_does_not_reuse_the_old_name(self):
        self.interpret.return_value = Intent(action="change", opportunity="bulk order", stage="Proposal")
        self.crm.prepare_stage_change.side_effect = OpportunityLookupError("Which Bulk Order do you mean?")
        first = await self.session.submit("Move the bulk order to Proposal")
        self.assertIsNone(first["proposal"])
        self.assertIsNone(self.session.opportunity)

        self.interpret.return_value = Intent(action="change", opportunity=None, stage="Qualification")
        second = await self.session.submit("Move it to Qualification")
        self.assertIn("Which opportunity", second["reply"])
        self.crm.prepare_stage_change.assert_awaited_once()

        self.crm.prepare_stage_change.side_effect = self.prepare
        self.interpret.return_value = Intent(action="change", opportunity="Office Equipment Repairs", stage=None)
        third = await self.session.submit("Office Equipment Repairs")
        self.assertEqual(third["proposal"]["name"], "Office Equipment Repairs")
        self.assertEqual(third["proposal"]["target_stage"], "Qualification")
        self.interpret.assert_awaited_with(
            "Office Equipment Repairs", {"has_opportunity": False, "has_target_stage": True, "awaiting_confirmation": False}
        )

    async def test_transcribed_stage_words_still_prepare_the_requested_stage(self):
        for spoken, stage in (("qualification phase", "qualification"), ("closed one", "Closed Won")):
            self.interpret.return_value = Intent(action="change", opportunity="Demo Deal", stage=spoken)
            response = await self.session.submit(f"Move Demo Deal in {spoken}")
            self.assertEqual(response["proposal"]["target_stage"], stage)

    async def test_same_tab_request_resolves_the_open_deal(self):
        self.crm.current_opportunity.return_value = Opportunity(
            "Open Deal", "https://crm.example/#Opportunity/view/open", "Prospecting"
        )
        self.interpret.return_value = Intent(action="change", opportunity="this deal", stage="Proposal")
        session = DemoSession(self.crm, self.interpret, use_current_tab=True)
        await session.submit("Move this deal to Proposal")
        self.crm.prepare_stage_change.assert_awaited_once_with("Open Deal", "Proposal")
        self.assertEqual(session.snapshot()["proposal"]["name"], "Open Deal")
        self.crm.save_stage_change.assert_not_awaited()

    async def test_speech_holds_clicks_and_ignores_an_older_transcript(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        self.session.begin_voice_turn("earlier")
        self.session.begin_voice_turn("current")
        await self.session.submit("yes", original)
        await self.session.submit("yes", original, voice_turn="earlier")
        self.crm.save_stage_change.assert_not_awaited()
        self.interpret.return_value = Intent(action="change", opportunity=None, stage="Negotiation")
        response = await self.session.submit("Actually, make it Negotiation", original, voice_turn="current")
        self.assertEqual(response["proposal"]["target_stage"], "Negotiation")
        self.assertFalse(response["voice_busy"])

    async def test_speech_start_interrupts_a_save_before_the_click(self):
        await self.session.submit("Move Demo Deal to Proposal")
        original = self.session.snapshot()["proposal"]["id"]
        rechecking = asyncio.Event()
        proceed = asyncio.Event()
        clicks = []

        async def save(change, *, can_save):
            rechecking.set()
            await proceed.wait()
            if not can_save():
                raise SaveInterrupted()
            clicks.append(change)
            return change.record_url

        self.crm.save_stage_change.side_effect = save
        confirmation = asyncio.create_task(self.session.submit("yes", original))
        await asyncio.wait_for(rechecking.wait(), timeout=1)
        self.session.begin_voice_turn("correction")
        proceed.set()
        result = await confirmation
        self.assertEqual(clicks, [])
        self.assertEqual(result["proposal"]["id"], original)
        self.assertIsNone(result["reply"])

    async def test_an_interrupted_preparation_cannot_publish_an_older_preview(self):
        preparing = asyncio.Event()
        proceed = asyncio.Event()

        async def prepare(opportunity, stage):
            preparing.set()
            await proceed.wait()
            return self.prepare(opportunity, stage)

        self.crm.prepare_stage_change.side_effect = prepare
        self.session.begin_voice_turn("initial")
        original = asyncio.create_task(self.session.submit("Move Demo Deal to Proposal", voice_turn="initial"))
        await asyncio.wait_for(preparing.wait(), timeout=1)
        self.session.begin_voice_turn("correction")
        proceed.set()
        result = await original
        self.assertIsNone(result["proposal"])
        self.assertIsNone(result["reply"])
        self.assertTrue(result["voice_busy"])

    async def test_only_the_current_transcript_reply_is_available_for_speech(self):
        first = await self.session.submit("Move Demo Deal to Proposal")
        first_reply = first["reply_number"]
        self.assertEqual(self.session.speech_reply(first_reply), first["messages"][-1]["text"])

        self.session.begin_voice_turn("interruption")
        self.session.cancel_voice_turn("interruption")
        self.assertIsNone(self.session.speech_reply(first_reply))

        self.interpret.return_value = Intent(action="change", opportunity=None, stage="Negotiation")
        second = await self.session.submit("Actually, make it Negotiation")
        self.assertNotEqual(first_reply, second["reply_number"])
        self.assertIsNone(self.session.speech_reply(first_reply))
        self.assertEqual(self.session.speech_reply(second["reply_number"]), second["messages"][-1]["text"])
