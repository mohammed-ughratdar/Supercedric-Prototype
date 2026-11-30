import { microphoneConstraints, microphoneError, microphonePermission, microphoneSetupKey, systemMicrophoneBlock } from "./microphone.js";

const requestId = new URL(location.href).searchParams.get("request");
const allow = document.getElementById("allow-microphone");
const status = document.getElementById("setup-status");
const settings = document.getElementById("microphone-settings");

async function closeSetup() {
  const tab = await chrome.tabs.getCurrent();
  if (tab?.id !== undefined) await chrome.tabs.remove(tab.id);
}

allow.addEventListener("click", async () => {
  allow.disabled = true;
  settings.hidden = true;
  status.hidden = false;
  status.textContent = "Waiting for microphone access…";
  try {
    const stream = await navigator.mediaDevices.getUserMedia(microphoneConstraints);
    stream.getTracks().forEach((track) => track.stop());
    if (requestId) await chrome.storage.session.set({ [microphoneSetupKey(requestId)]: true });
    await closeSetup();
  } catch (error) {
    status.textContent = microphoneError(error);
    settings.hidden = systemMicrophoneBlock(error) || await microphonePermission() !== "denied";
    allow.disabled = false;
  }
});

document.getElementById("back-to-crm").addEventListener("click", () => closeSetup());
settings.addEventListener("click", () => {
  chrome.tabs.create({ url: `chrome://settings/content/siteDetails?site=${encodeURIComponent(location.origin)}` });
});
