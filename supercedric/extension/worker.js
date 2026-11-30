importScripts("config.js");

const config = globalThis.supercedricPanel;

function isCrm(url) {
  try {
    return new URL(url).origin === config.crmOrigin;
  } catch {
    return false;
  }
}

async function bindTab(tabId) {
  const { crmTabId } = await chrome.storage.session.get("crmTabId");
  if (crmTabId !== undefined && crmTabId !== tabId) return false;
  await chrome.storage.session.set({ crmTabId: tabId });
  return true;
}

async function enablePanel(tabId, enabled) {
  const { crmTabId } = await chrome.storage.session.get("crmTabId");
  if (crmTabId !== tabId) return false;
  await chrome.sidePanel.setOptions({ tabId, path: "panel.html", enabled });
  return enabled;
}

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  const tabId = sender.tab?.id;
  if (tabId === undefined || sender.frameId !== 0) return false;

  if (message.type === "bind") {
    const isConnector = sender.url?.split("#")[0] === chrome.runtime.getURL("connect.html");
    if (!isConnector || message.token !== config.bindToken) return false;
    bindTab(tabId).then((ok) => respond({ ok })).catch(() => respond({ ok: false }));
    return true;
  }

  if (!isCrm(sender.url)) return false;
  if (message.type === "check-tab") {
    enablePanel(tabId, true).then((ok) => respond({ ok })).catch(() => respond({ ok: false }));
    return true;
  }

  if (message.type === "open-panel") {
    // The native panel must open during the launcher's user gesture.
    chrome.sidePanel.open({ tabId }).then(() => respond({ ok: true })).catch(() => respond({ ok: false }));
    return true;
  }
  return false;
});

chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.url && !isCrm(change.url)) enablePanel(tabId, false).catch(() => {});
});
