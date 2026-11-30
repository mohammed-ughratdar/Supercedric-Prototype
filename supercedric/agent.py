"""Interpret text turns without giving the model control of Save."""

import json
import logging
from typing import Literal

from openai import AsyncOpenAI, OpenAIError
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class Intent(BaseModel):
    action: Literal["change", "status", "cancel", "unsupported_edit", "help"]
    opportunity: str | None
    stage: str | None


class InterpretationError(Exception):
    """The text model could not interpret the current turn."""


INSTRUCTIONS = """
Interpret one message for a demo that moves EspoCRM opportunities between stages.
Use change for a requested stage move or correction, or an answer supplying a missing
opportunity name or stage for that workflow.
Use status for questions about the current stage or the pending stage change.
Use unsupported_edit for requests to edit other fields, such as probability or amount,
or to create, delete, or otherwise modify records outside this workflow. Use it even if
the same message also requests a stage change. A probability or amount is never a stage.
Use cancel when the user clearly wants to discard the change. Use help for other
requests and for unclear fragments or acknowledgments without a clear stage update.
Return a deal name or target stage only when the user supplies it in this message.
Treat references like “this deal” as an omitted name so the application can resolve them.
Always copy the complete opportunity name from an explicit request. Preserve any
numbers or symbols in the name. For example, “move the bulk order 24 into proposal”
gives opportunity “bulk order 24” and stage “proposal”.
Phrases like “in the proposal phase” and “to qualification” specify the target stage.
In a stage-only reply, “two qualification” can be a transcription of “to qualification”.
Use the context flags to interpret a short reply supplying a missing name or stage.
When awaiting_confirmation is true, use change only for a clear new stage or an
explicit move naming a new deal and stage. An isolated name or unclear fragment
like “sear it” does not revise the preview.
Refer to help when a message discusses approval or saving without requesting a different edit.
Use null for omitted fields.
The server handles approvals separately. You can never approve or save a change.
"""


class TextInterpreter:
    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self.client = client
        self.model = model

    async def __call__(self, text: str, context: dict[str, bool]) -> Intent:
        try:
            result = await self.client.with_options(max_retries=1, timeout=14).responses.parse(
                model=self.model,
                instructions=INSTRUCTIONS,
                input=json.dumps({"message": text, "context": context}),
                text_format=Intent,
                max_output_tokens=512,
                store=False,
            )
        except OpenAIError as error:
            logger.warning("Text interpretation failed (%s, status %s)", type(error).__name__, getattr(error, "status_code", None))
            raise InterpretationError from error
        if result.output_parsed is None:
            logger.warning("Text interpretation returned no structured result (status %s)", result.status)
            raise InterpretationError
        return result.output_parsed
