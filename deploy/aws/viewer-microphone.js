const microphone = 'button[aria-label="Unmute Microphone"], button[aria-label="Mute Microphone"]';

function prepareMicrophone() {
  const button = document.querySelector(microphone);
  if (!button || !button.getClientRects().length || button.matches(":disabled, [aria-disabled='true']")) return;

  // Attempt once on entry so a subsequent manual mute stays in effect.
  observer.disconnect();
  if (button.getAttribute("aria-label") === "Unmute Microphone") button.click();
}

const observer = new MutationObserver(prepareMicrophone);
if (window.isSecureContext && navigator.mediaDevices?.getUserMedia) {
  observer.observe(document.body, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: ["aria-label", "aria-disabled", "disabled", "hidden", "class"],
  });
  prepareMicrophone();
}
