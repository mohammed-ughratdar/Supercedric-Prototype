# Supercedric Prototype Build Plan

**Status** · Iterations 1–5 complete. Manual voice Save exercised on the public demo.

Build a take-home demo for the Cedric Voice AI and Browser Automation role. The reviewer opens Supercedric from a launcher inside EspoCRM, speaks or types in a docked assistant panel, and watches the agent find and update an opportunity in the same CRM tab.

After approval, build one iteration at a time in this workspace. Follow [AGENTS.md](AGENTS.md), use each checkpoint to verify the iteration, and report the result and any open issues before moving on. Bring material scope or design changes back for discussion.

## Workflow and scope

- Find the named opportunity, read its current stage from the CRM, and resolve the requested stage from that record’s available options. Ask the reviewer to clarify an ambiguous deal or stage.
- Keep the real CRM page interactive while the panel is open. Show the conversation, microphone state, opportunity name, current and proposed stages, and CRM activity in the panel.
- Read back the exact deal and stage change and ask for explicit confirmation before clicking **Save**. A correction requires fresh confirmation. Keep the proposed change available during a mid-flow question so the reviewer can resume.
- Reopen the same opportunity and check that it displays the confirmed stage. Leave the verified record visible. If the save outcome is uncertain, check the record before offering a retry.

## Technical approach

- **FastAPI** owns the session, proposed stage change, and Save decision. Both channels use the same state. Confirmation applies to the exact opportunity and stage transition. The backend checks the record’s current stage before issuing one Save action.
- **Playwright** drives EspoCRM through its visible controls in the tab the reviewer is using. The local launcher starts FastAPI and a dedicated Chromium context with the extension loaded. [Playwright extension guide](https://playwright.dev/python/docs/chrome-extensions)
- **Browser extension** adds the Supercedric launcher on the configured EspoCRM demo origin. The launcher opens a docked panel bound to that tab and its FastAPI session. [Chrome Side Panel reference](https://developer.chrome.com/docs/extensions/reference/api/sidePanel)
- **OpenAI Realtime over WebRTC** transcribes live microphone input. FastAPI sends the displayed chat reply to the Speech API for playback and discards audio when the reply is superseded. `OPENAI_API_KEY` stays in the server environment. [OpenAI WebRTC guide](https://developers.openai.com/api/docs/guides/voice-webrtc), [Text-to-speech guide](https://developers.openai.com/api/docs/guides/text-to-speech)

## Iteration 1 · Verify the CRM workflow

Map the Opportunities list, search, record details, and stage selector. Build a local Playwright command that accepts a deal and target stage, shows the current and proposed stages, and pauses for confirmation. Use the CRM’s edit controls to save. [EspoCRM public demo](https://www.espocrm.com/demo/)

**Checkpoint.** Watch Playwright find a demo deal. Cancel once and confirm the stage stays the same. After confirmation, save a stage change, reopen the same deal, and read the new stage from the page.

### Run Iteration 1 locally

Set `ESPOCRM_DEMO_URL` in `.env` using `.env.example` as a template. With Google Chrome installed, run from the workspace root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m supercedric.move_opportunity --channel chrome \
  --opportunity '15 Tablets Purchase' --stage Proposal
```

Use the name of a deal and a stage available in the demo. Press Enter to cancel or type `SAVE` to apply the displayed change. The verified record stays open until you press Enter again.

The existing contact command is available as a fallback and uses the same CRM URL configuration.

## Iteration 2 · Build the text demo

Connect FastAPI and the frontend. Add chat, transcript, a preview of the stage change, live CRM view, and activity feed. Use structured model output for text and let FastAPI validate the interpreted deal and stage. Let the agent accept corrections and ask for confirmation. Test the server’s Save logic separately from the public demo.

**Checkpoint.** Complete the workflow by typing. Change the target stage after the first readback. Verify that the updated proposal needs fresh confirmation and repeated confirmation applies the change once.

The live text check found the deal and handled a stage correction, stale confirmation, and cancellation. The browser fixture verified Save, reopening, and rejection of duplicate confirmation.

### Run Iteration 2 locally

Install the requirements and use `.env.example` for the server settings. The current setup uses installed Chrome. For bundled Chromium, leave `ESPOCRM_BROWSER_CHANNEL` blank and run `.venv/bin/python -m playwright install chromium`.

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn supercedric.app:app --host 127.0.0.1 --port 8000
```

Open [the local text demo](http://127.0.0.1:8000). Use the example or name a deal and target stage. After the preview appears, ask about the current stage or request a different target. Select **Confirm change** once the preview matches your intent, or **Cancel** to discard it.

## Iteration 3 · Add the in-browser text panel

Connect the existing text conversation and stage preview to a browser extension. Add one local launch command that opens the public EspoCRM demo with a Supercedric button inside the page. Open the assistant in a docked panel so the reviewer can use the CRM controls while chatting. Bind Playwright to that exact tab and reuse the confirmation and verification logic from Iterations 1 and 2.

**Checkpoint.** Open the assistant from within EspoCRM and type a move request. Watch the agent navigate and stage the deal in that tab. Change the target stage in chat and verify the CRM editor shows the new proposal. Confirm the revised change and inspect the verified record in the same tab. If the reviewer navigates away from the deal while confirmation is pending, a stale confirmation must leave the other record untouched.

The live check opened the native panel from EspoCRM, resolved “this deal” to the open record, revised its stage preview, and rejected confirmation after navigation to another deal. The browser fixture verified one Save and the reopened stage in the bound tab.

### Run Iteration 3 locally

```sh
.venv/bin/python -m playwright install --no-shell --no-remove chromium
.venv/bin/python -m supercedric.in_browser
```

Click **Supercedric** in the lower-right corner of EspoCRM. Open an opportunity and type “Move this deal to Proposal,” or name a deal directly. Review the change in the side panel and confirm it when ready. Closing the connected CRM tab ends the session.

## Iteration 4 · Add live voice and interruptions

Add the microphone, live transcription, and spoken replies to the docked panel. Stop playback when the reviewer starts speaking. While a new turn is being processed, hold pending Save actions and disregard older responses that refer to a superseded draft. Keep the text path available with the microphone off.

**Checkpoint.** Interrupt the agent during readback, ask about the current stage, and name a different target stage. Confirm the revised change by voice and watch the agent verify the updated deal. Switch between voice and text during the same session and check that both show the same proposal.

Prerecorded speech over the real OpenAI WebRTC connection opened a preview on the public demo, interrupted playback for a status question, and let a typed correction update the open editor. The browser fixture verified that a spoken confirmation saves once and reopens the record. Automated checks also verified that late transcripts are ignored and speech can pause a Save before the click.

A regression check transcribed the generated reply audio and confirmed that its words matched the chat message. It also verified interruption, stage correction, and spoken confirmation.

### Run Iteration 4 locally

Launch `.venv/bin/python -m supercedric.in_browser` and open the Supercedric panel in EspoCRM. Select **Start voice**. If Chromium needs permission for Supercedric, select **Allow microphone** in the setup tab and approve the browser prompt. The setup tab closes and the panel resumes voice. Speak a request, ask a follow-up during the readback, or correct the stage by typing. Say “Yes, save it” when the preview matches your intent. Select **Stop voice** to turn off the microphone and continue by text.

## Iteration 5 · Rehearse the take-home demo

Try the workflow from a fresh browser session. Exercise an ambiguous deal name, an unavailable stage, a stage change made in another session, microphone denial, and an unavailable CRM. Add a README with local setup, a short reviewer walkthrough, and known limitations.

**Checkpoint.** A fresh user can run the launcher, open the assistant from EspoCRM, complete a text or voice walkthrough, interrupt it, and inspect the verified opportunity in the same tab. Report which scenarios passed and any gaps before deciding whether to deploy.

The fresh-browser rehearsal passed. The public demo opened the requested deal from speech, paused playback for a follow-up, accepted a typed correction, and returned to the original stage after cancellation.

The browser fixture handled duplicate deal names, an unavailable stage, a concurrent edit in a second tab, microphone denial, and a CRM outage. Text and spoken confirmation each produced one Save and verified the reopened stage. A clean install of the Python dependencies and bundled Chromium succeeded, and all ten unit tests passed at the rehearsal checkpoint.

The manual microphone walkthrough reported that the assistant reopened **15 Tablets Purchase** and verified its move to **Negotiation**. The follow-up fixes added a digit-form search fallback for spoken deal names and cleared pending confirmation when the user asks for an unsupported edit.

Local setup and reviewer steps are in the [README](README.md).

## Iteration 6 · Host the reviewer demo on AWS

**Reviewer link running.** The dedicated Ubuntu EC2 instance is in Stockholm (`eu-north-1`). The reviewer link opens the live EspoCRM demo and Supercedric launcher over HTTPS, using an expiring token to connect automatically. The browser session supports one connected reviewer at a time. [DCV browser client](https://docs.aws.amazon.com/dcv/latest/userguide/client-web.html), [DCV external authentication](https://docs.aws.amazon.com/dcv/latest/adminguide/external-authentication.html)

The launcher keeps FastAPI, the Playwright-controlled tab, and its confirmation state alive across turns. Lambda can recycle its execution environment between requests, so hosting this workflow there would require moving both the browser and session state outside the function. [AWS Lambda application design](https://docs.aws.amazon.com/lambda/latest/dg/concepts-application-design.html)

1. **Start a private pilot.** Use Ubuntu 24.04 and install the Python dependencies, Playwright Chromium, and the DCV web viewer. Launch the prototype in a dedicated graphical session. Verify that remote Chromium receives the microphone and that the reviewer hears the assistant. [Playwright requirements](https://playwright.dev/python/docs/intro), [DCV Linux setup](https://docs.aws.amazon.com/dcv/latest/adminguide/setting-up-installing-linux-x11-installation.html)
2. **Prepare reviewer access.** Give the reviewer a link that opens the browser session without a credential prompt. Validate the seven-day token on loopback and authorize it for the demo session. Keep FastAPI on loopback and the API key outside the browser environment. [DCV permissions](https://docs.aws.amazon.com/dcv/latest/adminguide/security-authorization.html)
3. **Rehearse from outside AWS.** Open the link in a fresh desktop browser. Check microphone access, spoken replies, interruption, stage correction, explicit confirmation, and verification of the reopened record. Reconnect once and check the session is usable. Share only the links requested by the application form.

**Checkpoint.** A reviewer with no local installation can open the link, speak to the agent, and verify a saved stage change in the streamed CRM tab. Track the EC2, disk, and network charges for the review period. [DCV pricing](https://docs.aws.amazon.com/dcv/latest/adminguide/what-is-dcv.html#dcv-pricing)

The Stockholm pilot streamed the CRM and assistant panel over trusted HTTPS. Prerecorded speech through the viewer opened **15 Tablets Purchase** for a stage read-back. The host check verified the Chromium sandbox, the loopback backend, and the separation of the OpenAI key from the browser processes. A fresh browser opened the reviewer link directly to EspoCRM, and an invalid token was denied. A physical microphone and speaker check and a confirmed hosted Save remain for the live walkthrough.

The hosted viewer now enables microphone forwarding when the reviewer link opens. The reviewer grants access through their browser if prompted and chooses **Start voice** in Supercedric to begin talking. A fresh-browser replay reached the CRM by voice without a viewer toolbar click and verified that a manual mute stayed in effect.

## Inputs and deployment

Set `ESPOCRM_DEMO_URL` to the English demo entry URL. Configure `OPENAI_API_KEY` and `OPENAI_TEXT_MODEL` on the server. Configure audio input with `OPENAI_REALTIME_MODEL` and `OPENAI_TRANSCRIPTION_MODEL`, and spoken replies with `OPENAI_SPEECH_MODEL` and `OPENAI_SPEECH_VOICE`.
