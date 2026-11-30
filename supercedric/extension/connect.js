chrome.runtime.sendMessage({ type: "bind", token: location.hash.slice(1) }).then(({ ok }) => {
  document.body.dataset.bound = ok ? "true" : "false";
}).catch(() => {
  document.body.dataset.bound = "false";
});
