"""Keep text, preview, and confirmation state together for one CRM browser."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from time import monotonic, monotonic_ns
from uuid import uuid4

from playwright.async_api import Error as PlaywrightError

from supercedric.agent import Intent, InterpretationError
from supercedric.espocrm import CRMError, EspoCRM, OpportunityLookupError, OpportunityStageChange, SaveInterrupted

CONFIRM_WORDING = {"yes", "yes please", "go ahead"}
CONFIRM_COMMAND = r"(?:save(?: it| (?:this|the) (?:change|deal|opportunity))?|confirm(?: it| (?:this |the )?change)?)"
CONFIRM_REQUEST = re.compile(
    rf"(?:(?:yes|okay|ok|just) )?(?:please )?{CONFIRM_COMMAND}(?: please)?"
    rf"|(?:can|could|would|will) you (?:please )?{CONFIRM_COMMAND}(?: please)?\??"
    rf"|(?:no )?(?:i(?: am|'m) (?:asking you to|telling you to|saying (?:you )?to)"
    rf"|i (?:mean|want you to)) (?:please )?{CONFIRM_COMMAND}(?: please)?"
)
CANCEL_WORDING = {
    "cancel", "cancel it", "cancel change", "cancel this change", "discard", "discard it",
    "discard change", "discard this change", "go back", "don't save", "don't save it",
    "do not save", "do not save it",
}
ON_SCREEN_REFERENCES = {
    "it", "this", "this deal", "this opportunity", "current deal", "current opportunity",
    "the current deal", "the current opportunity", "the deal on screen", "the opportunity on screen",
}


@dataclass(frozen=True)
class Proposal:
    id: str
    change: OpportunityStageChange


class DemoSession:
    def __init__(
        self,
        crm: EspoCRM,
        interpret: Callable[[str, dict[str, bool]], Awaitable[Intent]],
        *,
        use_current_tab: bool = False,
    ) -> None:
        self.crm = crm
        self.interpret = interpret
        self.use_current_tab = use_current_tab
        self.lock = asyncio.Lock()
        self.last_active = monotonic()
        self.phase = "ready"
        self.opportunity: str | None = None
        self.stage: str | None = None
        self.proposal: Proposal | None = None
        self.verified: OpportunityStageChange | None = None
        self.voice_turn: str | None = None
        self.voice_revision = 0
        self.speakable_reply: int | None = None
        self.messages = [{
            "role": "assistant",
            "text": "Which opportunity would you like to move, and to what stage?",
        }]
        self.activity: list[str] = []

    def snapshot(self) -> dict:
        proposal = self.proposal
        return {
            "revision": monotonic_ns() // 1000,
            "phase": self.phase,
            "messages": self.messages[-50:],
            "activity": self.activity[-12:],
            "proposal": {"id": proposal.id, **asdict(proposal.change)} if proposal else None,
            "verified": asdict(self.verified) if self.verified else None,
            "voice_busy": self.voice_turn is not None,
        }

    def begin_voice_turn(self, turn: str) -> None:
        if self.voice_turn != turn:
            self.voice_turn = turn
            self.voice_revision += 1
            self.speakable_reply = None

    def cancel_voice_turn(self, turn: str | None = None) -> None:
        if self.voice_turn is not None and (turn is None or self.voice_turn == turn):
            self.voice_turn = None
            self.voice_revision += 1

    def speech_reply(self, reply_number: int) -> str | None:
        if self.voice_turn is not None or reply_number != self.speakable_reply:
            return None
        return self.messages[reply_number - 1]["text"]

    async def submit(self, text: str, proposal_id: str | None = None, *, voice_turn: str | None = None) -> dict:
        revision = self.voice_revision
        async with self.lock:
            if revision != self.voice_revision or voice_turn != self.voice_turn:
                return {**self.snapshot(), "reply": None, "reply_number": None}
            self.last_active = monotonic()
            self.speakable_reply = None
            self.messages.append({"role": "user", "text": text})
            try:
                wording = " ".join(text.casefold().replace("’", "'").replace(",", " ").split()).rstrip(".!").strip()
                if wording in CONFIRM_WORDING or CONFIRM_REQUEST.fullmatch(wording):
                    await self._confirm(proposal_id, revision)
                elif wording.removeprefix("please ").removesuffix(" please") in CANCEL_WORDING:
                    if proposal_id and (not self.proposal or self.proposal.id != proposal_id):
                        self._reply("That proposal is no longer open.")
                    else:
                        await self._cancel(revision)
                else:
                    await self._handle_message(text, revision)
            finally:
                if voice_turn and revision == self.voice_revision:
                    self.voice_turn = None
            last = self.messages[-1]
            reply = last["text"] if revision == self.voice_revision and last["role"] == "assistant" else None
            if reply is not None:
                self.speakable_reply = len(self.messages)
            return {**self.snapshot(), "reply": reply, "reply_number": self.speakable_reply}

    def _interrupted(self, revision: int) -> bool:
        if revision == self.voice_revision:
            return False
        self._rest()
        return True

    async def _handle_message(self, text: str, revision: int) -> None:
        self.phase = "thinking"
        try:
            intent = await self.interpret(text, {
                "has_opportunity": self.opportunity is not None,
                "has_target_stage": self.stage is not None,
                "awaiting_confirmation": self.proposal is not None,
            })
        except InterpretationError:
            if self._interrupted(revision):
                return
            if self.proposal:
                self._prompt_for_confirmation(self.proposal)
            else:
                self.phase = "error"
                self._reply("I couldn’t interpret that message. Please restate the opportunity and target stage.")
            return

        if self._interrupted(revision):
            return
        if intent.action == "change":
            await self._prepare(intent, revision)
        elif intent.action == "status":
            await self._status(intent.opportunity, revision)
        elif intent.action == "cancel":
            await self._cancel(revision)
        elif intent.action == "unsupported_edit":
            await self._unsupported_edit(revision)
        elif self.proposal:
            self._prompt_for_confirmation(self.proposal)
        else:
            self._rest()
            self._reply("I can move an EspoCRM opportunity to another stage. Tell me the deal name and target stage.")

    async def _prepare(self, intent: Intent, revision: int) -> None:
        name = (intent.opportunity or "").strip()
        target = re.sub(r"\s+(?:phase|stage)$", "", (intent.stage or "").strip(), flags=re.IGNORECASE)
        if target.casefold() == "closed one":
            target = "Closed Won"
        if name.casefold().rstrip(".?!") in ON_SCREEN_REFERENCES:
            name = ""
        pending = self.proposal
        if pending and not target:
            self._prompt_for_confirmation(pending)
            return

        previous, self.proposal = self.proposal, None
        self.verified = None
        if not name and self.use_current_tab:
            try:
                record = await self.crm.current_opportunity()
            except PlaywrightError as error:
                if not self._interrupted(revision):
                    self._browser_error(error)
                return
            if self._interrupted(revision):
                return
            if record:
                name = record.name
        if name and self.opportunity and name.casefold() != self.opportunity.casefold():
            self.stage = None
        self.opportunity = name or self.opportunity
        self.stage = target or self.stage

        if not self.opportunity or not self.stage:
            self.phase = "ready"
            self._reply("Which opportunity should I move?" if not self.opportunity else f"What stage should {self.opportunity} move to?")
            return

        self.phase = "browsing"
        self.activity.append(f"Looking up {self.opportunity} in EspoCRM.")
        try:
            if previous and previous.change.name.casefold() == self.opportunity.casefold():
                change = await self.crm.revise_stage_change(previous.change, self.stage)
            else:
                change = await self.crm.prepare_stage_change(self.opportunity, self.stage)
        except (CRMError, PlaywrightError, AssertionError) as error:
            if not self._interrupted(revision):
                self._browser_error(error)
            return

        if self._interrupted(revision):
            return
        self.opportunity, self.stage = change.name, change.target_stage
        self.proposal = Proposal(uuid4().hex, change)
        self.phase = "review"
        self.activity.append(f"Previewed {change.current_stage} → {change.target_stage}. Waiting for confirmation.")
        self._reply(f"{change.name} is in {change.current_stage}. Move it to {change.target_stage}?")

    async def _status(self, opportunity: str | None, revision: int) -> None:
        name = (opportunity or "").strip()
        if name.casefold().rstrip(".?!") in ON_SCREEN_REFERENCES:
            name = ""
        if self.proposal:
            change = self.proposal.change
            self.phase = "review"
            if name and name.casefold() != change.name.casefold():
                self._reply(f"The open preview is for {change.name}. Give me a new move request to switch deals.")
            else:
                self._reply(f"{change.name} is in {change.current_stage}. The move to {change.target_stage} is waiting for confirmation.")
            return

        name = name or self.opportunity or ""
        if not name:
            self._rest()
            self._reply("Which opportunity should I look up?")
            return
        self.phase = "browsing"
        self.activity.append(f"Reading the current stage for {name}.")
        try:
            record = await self.crm.find_opportunity(name)
        except (CRMError, PlaywrightError, AssertionError) as error:
            if not self._interrupted(revision):
                self._browser_error(error)
            return
        if self._interrupted(revision):
            return
        if self.opportunity != record.name:
            self.stage = None
            self.verified = None
        self.opportunity = record.name
        self._rest()
        self._reply(f"{record.name} is currently in {record.stage}.")

    async def _cancel(self, revision: int) -> None:
        self.opportunity = self.stage = None
        await self._discard_preview()
        if not self._interrupted(revision):
            self._reply("Cancelled the pending request. Tell me what you’d like to move next.")

    async def _unsupported_edit(self, revision: int) -> None:
        self.stage = None
        discarded = await self._discard_preview()
        if self._interrupted(revision):
            return
        scope = "This demo can only edit the opportunity’s Stage field."
        if discarded:
            self._reply(f"{scope} I discarded the pending stage change. Tell me the target stage to prepare a fresh preview.")
        else:
            self._reply(f"{scope} Tell me the deal name and target stage.")

    async def _discard_preview(self) -> bool:
        proposal, self.proposal = self.proposal, None
        self._rest()
        if proposal:
            try:
                await self.crm.discard_stage_change(proposal.change)
            except PlaywrightError:
                self.activity.append("The browser preview could not be refreshed.")
            self.activity.append("Discarded the pending change.")
        return proposal is not None

    async def _confirm(self, proposal_id: str | None, revision: int) -> None:
        proposal = self.proposal
        if not proposal or proposal.id != proposal_id:
            self._reply("There’s no matching proposal for that confirmation. Review the current preview before confirming.")
            return

        self.proposal = None
        self.phase = "saving"
        change = proposal.change
        self.activity.append(f"Confirmed. Checking {change.name} before Save.")
        try:
            await self.crm.save_stage_change(change, can_save=lambda: revision == self.voice_revision)
        except SaveInterrupted:
            self.proposal = proposal
            self.phase = "review"
            self.activity.append("Paused the Save because a new voice turn started.")
            return
        except (CRMError, PlaywrightError, AssertionError) as error:
            self._browser_error(error)
            return

        self.verified = change
        self.phase = "verified"
        self.activity.append("Reopened the opportunity and verified the saved stage.")
        self._reply(f"I reopened {change.name} and verified it’s now in {change.target_stage}.")

    def _prompt_for_confirmation(self, proposal: Proposal) -> None:
        self.phase = "review"
        self._reply(
            f"The preview to {proposal.change.target_stage} is still open. "
            "Repeat your confirmation, use the button, or tell me a new stage."
        )

    def _rest(self) -> None:
        self.phase = "review" if self.proposal else "verified" if self.verified else "ready"

    def _reply(self, text: str) -> None:
        self.messages.append({"role": "assistant", "text": text})

    def _browser_error(self, error: Exception) -> None:
        if isinstance(error, OpportunityLookupError):
            self.opportunity = None
            self.phase = "ready"
            self.activity.append("Waiting for a more specific opportunity name.")
            self._reply(str(error))
            return
        self.phase = "error"
        self.activity.append("The CRM action could not be completed.")
        if isinstance(error, CRMError):
            self._reply(str(error))
        else:
            self._reply("I couldn’t read or verify the expected CRM screen. Check the browser view before trying again.")
