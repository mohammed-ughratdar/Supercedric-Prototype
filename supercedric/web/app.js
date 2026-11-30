import { VoicePanel } from "./voice.js";

const byId = (id) => document.getElementById(id);
const attachedPanel = globalThis.supercedricPanel;

const stateLabel = {
  ready: "Ready",
  thinking: "Reading your message",
  browsing: "Working in EspoCRM",
  review: "Waiting for confirmation",
  saving: "Saving and verifying",
  verified: "Stage verified",
  error: "Needs attention",
};

const elements = {
  state: byId("session-state"),
  messages: byId("messages"),
  error: byId("connection-error"),
  example: byId("example"),
  composer: byId("composer-form"),
  input: byId("message"),
  send: byId("send"),
  proposal: byId("proposal"),
  noProposal: byId("no-proposal"),
  proposalState: byId("proposal-state"),
  dealName: byId("deal-name"),
  currentLabel: byId("current-label"),
  currentStage: byId("current-stage"),
  targetLabel: byId("target-label"),
  targetStage: byId("target-stage"),
  decision: byId("decision"),
  confirm: byId("confirm"),
  cancel: byId("cancel"),
  verifiedLink: byId("verified-link"),
  browserState: byId("browser-state"),
  browserPlaceholder: byId("browser-placeholder"),
  frame: byId("browser-frame"),
  activity: byId("activity"),
  noActivity: byId("no-activity"),
};

let sessionId;
let snapshot;
let sending = false;
let example = null;
let frameUrl;

const voicePanel = byId("voice-toggle") ? new VoicePanel({
  button: byId("voice-toggle"),
  status: byId("voice-status"),
  audio: byId("voice-playback"),
  api: (action, data, options) => request(`/api/sessions/${sessionId}/voice/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
    ...options,
  }, action === "speech"),
  submit: postMessage,
  proposal: () => snapshot?.proposal?.id,
  render,
  report: showError,
  change: updateControls,
}) : null;

async function request(path, options, binary = false) {
  const url = attachedPanel ? new URL(path, attachedPanel.apiBase) : path;
  const response = await fetch(url, { cache: "no-store", ...options });
  if (binary && response.ok) return response.blob();
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "The request failed. Try again.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function showError(message) {
  elements.error.textContent = message || "";
  elements.error.hidden = !message;
}

function updateControls() {
  const busy = ["thinking", "browsing", "saving"].includes(snapshot?.phase);
  const disabled = !sessionId || sending || busy || snapshot?.voice_busy || voicePanel?.busy;
  elements.input.disabled = !sessionId;
  elements.send.disabled = disabled;
  elements.example.disabled = disabled;
  elements.confirm.disabled = disabled;
  elements.cancel.disabled = disabled;
  if (voicePanel) voicePanel.button.disabled = !sessionId;
}

function renderMessages(messages) {
  const bottom = elements.messages.scrollHeight - elements.messages.scrollTop - elements.messages.clientHeight < 48;
  const nodes = messages.map(({ role, text }) => {
    const message = document.createElement("div");
    message.className = "message";
    message.dataset.role = role;
    const label = document.createElement("p");
    label.className = "message-label";
    label.textContent = role === "user" ? "You" : "Supercedric";
    const body = document.createElement("p");
    body.className = "message-text";
    body.textContent = text;
    message.append(label, body);
    return message;
  });
  elements.messages.replaceChildren(...nodes);
  if (bottom) elements.messages.scrollTop = elements.messages.scrollHeight;
}

function renderActivity(activity) {
  const nodes = activity.map((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    return item;
  });
  elements.activity.replaceChildren(...nodes);
  elements.activity.hidden = activity.length === 0;
  elements.noActivity.hidden = activity.length > 0;
}

function render(data) {
  if (snapshot && data.revision < snapshot.revision) return;
  if (JSON.stringify(data.messages) !== JSON.stringify(snapshot?.messages)) renderMessages(data.messages);
  if (JSON.stringify(data.activity) !== JSON.stringify(snapshot?.activity)) renderActivity(data.activity);
  snapshot = data;

  const status = stateLabel[data.phase];
  if (elements.state.textContent !== status) elements.state.textContent = status;
  elements.state.dataset.phase = data.phase;

  const change = data.proposal || data.verified;
  if (elements.noProposal) elements.noProposal.hidden = Boolean(change);
  elements.proposal.hidden = !change;
  elements.proposalState.hidden = !change;
  if (change) {
    elements.proposalState.textContent = data.proposal ? "Awaiting confirmation" : "Verified";
    elements.dealName.textContent = change.name;
    elements.currentLabel.textContent = data.proposal ? "Current stage" : "Previous stage";
    elements.currentStage.textContent = change.current_stage;
    elements.targetStage.textContent = change.target_stage;
    elements.targetLabel.textContent = data.proposal ? "Proposed stage" : "Saved stage";
  }
  elements.decision.hidden = !data.proposal;
  if (elements.verifiedLink) {
    elements.verifiedLink.hidden = !data.verified;
    if (data.verified) elements.verifiedLink.href = data.verified.record_url;
  }

  if (Object.hasOwn(data, "example")) {
    example = data.example;
    elements.example.textContent = example ? `Try: ${example}` : "";
    elements.example.hidden = !example;
  }
  updateControls();
}

function postMessage(text, proposalId, voice) {
  return request(`/api/sessions/${sessionId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: text, proposal_id: proposalId, voice }),
  });
}

async function send(text) {
  if (!text.trim() || elements.send.disabled) return;
  const proposalId = snapshot?.proposal?.id;
  const revision = voicePanel?.interruptPlayback();
  sending = true;
  updateControls();
  showError(null);
  try {
    const data = await postMessage(text, proposalId);
    render(data);
    voicePanel?.speak(data.reply_number, revision);
  } catch (error) {
    showError(error.message);
  } finally {
    sending = false;
    updateControls();
  }
}

elements.composer.addEventListener("submit", (event) => {
  event.preventDefault();
  const text = elements.input.value.trim();
  if (!text || elements.send.disabled) return;
  elements.input.value = "";
  send(text);
});

elements.input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    elements.composer.requestSubmit();
  }
});

elements.example.addEventListener("click", () => {
  elements.input.value = example;
  elements.input.focus();
});
elements.confirm.addEventListener("click", () => send("Confirm change"));
elements.cancel.addEventListener("click", () => send("Cancel"));

async function pollState() {
  try {
    render(await request(`/api/sessions/${sessionId}`));
  } catch (error) {
    if (error.status === 404) {
      sessionId = undefined;
      updateControls();
      showError(error.message);
      return;
    }
  }
  if (sessionId) setTimeout(pollState, 450);
}

async function pollFrame() {
  if (!sessionId) return;
  if (!document.hidden) {
    try {
      const response = await fetch(`/api/sessions/${sessionId}/frame`, { cache: "no-store" });
      if (response.status === 200) {
        const next = URL.createObjectURL(await response.blob());
        if (frameUrl) URL.revokeObjectURL(frameUrl);
        frameUrl = next;
        elements.frame.src = frameUrl;
        elements.frame.hidden = false;
        elements.browserPlaceholder.hidden = true;
        elements.browserState.textContent = "Live";
        elements.browserState.dataset.live = "true";
      }
    } catch {
      elements.browserState.textContent = "Reconnecting";
      elements.browserState.dataset.live = "false";
    }
  }
  if (sessionId) setTimeout(pollFrame, 800);
}

async function start() {
  try {
    if (attachedPanel) {
      const state = await request(`/api/sessions/${attachedPanel.sessionId}`);
      sessionId = attachedPanel.sessionId;
      render(state);
      pollState();
      return;
    }
    const saved = sessionStorage.getItem("supercedric-session");
    let state;
    if (saved) {
      try {
        state = await request(`/api/sessions/${saved}`);
        sessionId = saved;
      } catch (error) {
        if (error.status !== 404) throw error;
      }
    }
    if (!state) {
      state = await request("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
      sessionId = state.id;
      sessionStorage.setItem("supercedric-session", sessionId);
    }
    render(state);
    pollState();
    pollFrame();
  } catch (error) {
    elements.state.dataset.phase = "error";
    elements.state.textContent = "Connection failed";
    showError(error.message);
  }
}

start();
