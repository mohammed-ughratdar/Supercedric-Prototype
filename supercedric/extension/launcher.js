async function addLauncher() {
  if (document.getElementById("supercedric-launcher")) return;
  const response = await chrome.runtime.sendMessage({ type: "check-tab" });
  if (!response?.ok) return;

  const host = document.createElement("span");
  host.id = "supercedric-launcher";
  const root = host.attachShadow({ mode: "open" });
  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-label", "Open Supercedric assistant");
  button.textContent = "Supercedric";

  const style = document.createElement("style");
  style.textContent = `
    :host { position: fixed; bottom: 22px; right: 22px; z-index: 1100; }
    button { display: flex; align-items: center; gap: 8px; font: 650 14px/1 system-ui, sans-serif;
      min-height: 42px; padding: 0 15px; color: white; background: #143044; border: 1px solid #143044;
      border-radius: 9px; box-shadow: 0 5px 18px #132d403d; cursor: pointer; }
    button::before { content: ''; display: block; width: 9px; height: 9px; background: #8ce2c4; border-radius: 50%; }
    button:hover { background: #214560; }
    button:focus-visible { outline: 3px solid #54adcd; outline-offset: 3px; }
  `;
  button.addEventListener("click", async (event) => {
    if (!event.isTrusted) return;
    const opened = await chrome.runtime.sendMessage({ type: "open-panel" }).catch(() => null);
    if (!opened?.ok) {
      button.textContent = "Try opening Supercedric again";
      return;
    }
    button.textContent = "Supercedric";
  });
  root.append(style, button);
  document.body.append(host);

  const restoreLauncher = new MutationObserver(() => {
    if (!host.isConnected && document.body) document.body.append(host);
  });
  restoreLauncher.observe(document.documentElement, { childList: true, subtree: true });
}

addLauncher().catch(() => {});
