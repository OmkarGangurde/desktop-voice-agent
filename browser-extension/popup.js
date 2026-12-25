const statusEl = document.getElementById("status");
const tabsEl = document.getElementById("tabs");

chrome.runtime.sendMessage({ type: "popup_status" }, (res) => {
  if (!res) {
    statusEl.textContent = "Reload ext";
    return;
  }
  if (res.connected) {
    statusEl.textContent = "Connected";
    statusEl.className = "badge ok";
  } else {
    statusEl.textContent = "Mama Offline";
    statusEl.className = "badge off";
  }
  const tabs = res.tabs || [];
  if (!tabs.length) {
    tabsEl.innerHTML = '<div class="empty">Open YouTube, Netflix, Spotify Web, Prime Video, or Twitch to control from Mama even in background tabs.</div>';
    return;
  }
  tabsEl.innerHTML = "";
  for (const t of tabs) {
    const div = document.createElement("div");
    div.className = "item";
    div.innerHTML = `<div class="app">${t.app} · ${t.playing ? "Playing" : "Paused"}</div><div>${String(t.title || "").slice(0, 48)}</div>`;
    tabsEl.appendChild(div);
  }
});
