# Supercedric

Supercedric is a voice and text assistant that moves an opportunity between stages in the public EspoCRM demo. It opens in a docked browser panel. You can watch it find the deal and prepare the edit in the CRM tab, correct its proposal, then confirm the change and see the saved stage.

- [Technical notes (PDF)](technical-notes.pdf)
- [Build plan and iteration checkpoints](PLAN.md)
- [Coding agent guidelines](AGENTS.md)

## Run locally

Use a desktop with a graphical session and an OpenAI API key with access to the models in `.env.example`. The setup was tested on macOS with Python 3.14. Microphone access is optional for the text walkthrough.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install --no-shell --no-remove chromium
test -f .env || cp .env.example .env
```

In `.env`, set `OPENAI_API_KEY` to your API key and `ESPOCRM_DEMO_URL` to the English demo URL below. Keep the model and voice settings from `.env.example` unless you need to use different models.

```dotenv
ESPOCRM_DEMO_URL="https://demo.eu.espocrm.com/?login=1&l=en_US"
```

```sh
.venv/bin/python -m supercedric.in_browser
```

The launcher starts FastAPI on loopback and opens EspoCRM in a fresh Chromium profile with the extension already loaded. Select **Supercedric** in the lower-right corner of the CRM tab. To end the session, close that tab.

## Reviewer walkthrough

On the hosted demo link, the viewer enables microphone forwarding when it connects. Allow microphone access in your browser if prompted, then click **Supercedric** inside EspoCRM.

1. Type in the panel or select **Start voice**. If a microphone setup tab opens, select **Allow microphone** and approve Chromium’s prompt. The setup tab closes after access is granted.
2. Say or type “Move 15 Tablets Purchase to Proposal.” Watch the CRM open the deal and check the proposed change in the panel. If the deal is already at Proposal, ask for another available stage.
3. During the readback, ask “What stage is it in now?” Then say or type “Actually, make it Negotiation.” If needed, choose a stage that differs from both the current and proposed stages. Check that the revised preview matches the CRM editor. Expand **CRM activity** to see the browser actions.
4. Say “Save it, please” or select **Confirm change** to apply the preview. Wait for **Stage verified** and check the saved stage on the reopened opportunity in the same tab. To discard a pending preview, say “Cancel” or select **Cancel**. To switch to a different deal during review, give its name and target stage. To switch to text at any time, select **Stop voice**.

## How it works

FastAPI keeps one proposal and chat transcript for both input modes. Playwright uses the visible CRM controls in the attached tab. Before Save, the backend checks the confirmation against the active proposal and reloads the record to check its current stage. After Save, it reloads the same record again to verify the outcome.

OpenAI Realtime transcribes microphone input over WebRTC. The server synthesizes the displayed reply for playback, and the panel stops playback when the reviewer starts a new turn. The OpenAI API key stays on the server.

## Limits and verification

- The public CRM is shared and its data can change. Confirm only changes to demo records you intend to update.
- The launcher runs locally. Voice needs microphone access and connectivity to OpenAI. You can use the text composer if microphone access is denied.
- The side panel edits the opportunity stage. Contact creation is available through the separate `supercedric.create_contact` command.
- A manual voice walkthrough on the public demo reported a verified move to Negotiation. Confirmed writes and read-back also passed on a local browser fixture.

Run the automated tests from the project root.

```sh
.venv/bin/python -m unittest discover -s tests
```
