/* Lock Hunter — Walled Sites Companion : popup.js
 * Save the pairing code and show live connection status. */
const $ = (id) => document.getElementById(id);

function refresh() {
  chrome.storage.local.get(["token"], (c) => {
    const el = $("token");
    if (document.activeElement !== el) el.value = c.token || "";
  });
  chrome.runtime.sendMessage({ type: "ping" }, (res) => {
    const s = $("status");
    if (chrome.runtime.lastError || !res) {
      s.textContent = "○ Extension starting… reopen this popup in a moment.";
      s.className = "status no";
      return;
    }
    if (res.connected) {
      s.textContent = "● Connected to Lock Hunter (port " + res.port + ")";
      s.className = "status ok";
    } else if (!res.hasToken) {
      s.textContent = "○ Paste the pairing code, then click Save & connect.";
      s.className = "status no";
    } else {
      s.textContent = "○ Not connected — is Lock Hunter open with the walled-" +
                      "sites box ticked?";
      s.className = "status no";
    }
  });
}

$("save").addEventListener("click", () => {
  const token = $("token").value.trim();
  chrome.storage.local.set({ token }, () => {
    chrome.runtime.sendMessage({ type: "start" }, () => {});
    setTimeout(refresh, 700);
  });
});

refresh();
setInterval(refresh, 2000);
