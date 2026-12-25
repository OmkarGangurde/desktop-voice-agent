const WS_URL = "ws://127.0.0.1:8000/ws/browser-media";

let ws = null;
let reconnectDelay = 1000;
let reconnectTimer = null;
let connected = false;

// tabId -> Map(frameId -> state)
const tabFrames = new Map();
// tabId -> { title, url, app, audible, muted }
const tabMeta = new Map();

function hostToApp(urlStr) {
  try {
    const h = new URL(urlStr).hostname.toLowerCase().replace(/^www\./, "");
    const known = [
      ["youtube.com", "YouTube"],
      ["netflix.com", "Netflix"],
      ["primevideo.com", "Prime Video"],
      ["hotstar.com", "JioHotstar"],
      ["jiocinema.com", "JioCinema"],
      ["open.spotify.com", "Spotify Web"],
      ["twitch.tv", "Twitch"],
      ["soundcloud.com", "SoundCloud"],
      ["crunchyroll.com", "Crunchyroll"],
      ["sonyliv.com", "SonyLIV"],
      ["zee5.com", "ZEE5"],
      ["mxplayer.in", "MX Player"],
      ["music.apple.com", "Apple Music"],
    ];
    for (const [needle, label] of known) {
      if (h.includes(needle)) return label;
    }
    return h || "Browser";
  } catch (_) {
    return "Browser";
  }
}

function cleanTabTitle(raw, fallback) {
  let t = String(raw || "").replace(/^\(\d+\)\s*/, "").trim();
  for (const s of [" - YouTube", " - Netflix", " - Prime Video", " - Twitch", " - SoundCloud", " - Spotify"]) {
    if (t.endsWith(s)) t = t.slice(0, -s.length).trim();
  }
  return (t || fallback || "Media").slice(0, 100);
}

function pickBestFrame(frameMap) {
  if (!frameMap || frameMap.size === 0) return null;
  let best = null;
  let bestScore = -1;
  for (const [frameId, st] of frameMap.entries()) {
    if (!st || !st.active) continue;
    const score =
      (st.playing ? 1000 : 0) +
      (st.duration_sec >= 15 ? 200 : 0) +
      (st.is_frame ? 50 : 100) +
      Math.min(100, st.duration_sec || 0);
    if (score > bestScore) {
      bestScore = score;
      best = { frameId, st };
    }
  }
  return best;
}

function buildSnapshot() {
  const tabs = [];
  for (const [tabId, meta] of tabMeta.entries()) {
    const best = pickBestFrame(tabFrames.get(tabId));
    if (best) {
      const st = best.st;
      const appFromTab = hostToApp(meta.url || st.url);
      // Prefer parent tab's clean title & hostname for cross-origin iframe embeds (e.g., fprime.at)!
      const app = st.is_frame ? appFromTab : st.app || appFromTab;
      const title = st.is_frame ? cleanTabTitle(meta.title, st.title || app) : st.title || cleanTabTitle(meta.title, app);
      const artist = st.is_frame ? appFromTab : st.artist || app;
      const tabMuted = Boolean(meta.muted);
      tabs.push({
        tab_id: tabId,
        frame_id: best.frameId,
        active: true,
        playing: Boolean(st.playing),
        title,
        artist,
        app,
        muted: Boolean(st.muted || tabMuted),
        position_sec: Number(st.position_sec || 0),
        duration_sec: Number(st.duration_sec || 0),
        url: meta.url || st.url || "",
      });
    } else if (meta.audible) {
      // Fallback: catch ANY audible Chrome tab even if player hides <video> in an iframe/shadow DOM
      const app = hostToApp(meta.url);
      tabs.push({
        tab_id: tabId,
        frame_id: 0,
        active: true,
        playing: true,
        title: cleanTabTitle(meta.title, app),
        artist: app,
        app,
        muted: Boolean(meta.muted),
        position_sec: 0,
        duration_sec: 0,
        url: meta.url || "",
        audible_only: true,
      });
    }
  }
  return tabs;
}

function sendTabsSnapshot() {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  const tabs = buildSnapshot();
  try {
    ws.send(JSON.stringify({ type: "tabs_sync", tabs }));
  } catch (_) {}
}

function scheduleReconnect() {
  if (reconnectTimer) clearTimeout(reconnectTimer);
  const wait = reconnectDelay;
  reconnectDelay = Math.min(8000, Math.round(reconnectDelay * 1.5));
  reconnectTimer = setTimeout(connectWS, wait);
}

// Executed directly in ALL frames (including cross-origin embeds!) via chrome.scripting
// when a tab hasn't been refreshed after extension reload or uses a nested player iframe.
function injectedMediaCommand(cmd) {
  function findEl() {
    const els = Array.from(document.querySelectorAll("video, audio"));
    if (!els.length) return null;
    const playing = els.find((el) => !el.paused && !el.ended && el.readyState >= 1);
    if (playing) return playing;
    const real = els.filter((el) => {
      const dur = Number.isFinite(el.duration) ? el.duration : 0;
      return dur >= 10 || (el.tagName === "VIDEO" && (el.videoWidth || 0) >= 200);
    });
    if (real.length) return real.sort((a, b) => (b.duration || 0) - (a.duration || 0))[0];
    return els[0];
  }
  const el = findEl();
  if (!el) return { ok: false, reason: "no_el" };
  const action = String(cmd.action || "");
  const seconds = Math.max(1, Math.min(600, Number(cmd.seconds || 10)));
  try {
    if (action === "play") {
      el.play().catch(() => {});
      return { ok: true, action, playing: true, muted: el.muted };
    }
    if (action === "pause" || action === "stop") {
      el.pause();
      if (action === "stop") el.currentTime = 0;
      return { ok: true, action, playing: false, muted: el.muted };
    }
    if (action === "play_pause") {
      if (el.paused) {
        el.play().catch(() => {});
        return { ok: true, action, playing: true, muted: el.muted };
      }
      el.pause();
      return { ok: true, action, playing: false, muted: el.muted };
    }
    if (action === "seek_forward") {
      const t = el.currentTime + seconds;
      el.currentTime = Number.isFinite(el.duration) ? Math.min(el.duration - 0.5, t) : t;
      return { ok: true, action, seconds };
    }
    if (action === "seek_backward") {
      el.currentTime = Math.max(0, el.currentTime - seconds);
      return { ok: true, action, seconds };
    }
    if (action === "mute_player") {
      el.muted = !el.muted;
      if (!el.muted && el.volume === 0) el.volume = 0.8;
      return { ok: true, action, muted: el.muted };
    }
    if (action === "mute_on") {
      el.muted = true;
      return { ok: true, action, muted: true };
    }
    if (action === "mute_off") {
      el.muted = false;
      if (el.volume === 0) el.volume = 0.8;
      return { ok: true, action, muted: false };
    }
    if (action === "set_speed") {
      const rate = Math.max(0.25, Math.min(3.0, Number(cmd.playback_rate || 1.0)));
      el.playbackRate = rate;
      return { ok: true, action, playback_rate: rate };
    }
    if (action === "fullscreen") {
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      else if (el.requestFullscreen) el.requestFullscreen().catch(() => {});
      return { ok: true, action };
    }
    if (action === "next") {
      const btn = document.querySelector(".ytp-next-button, [data-testid='control-button-skip-forward'], [aria-label*='Next' i]");
      if (btn) { btn.click(); return { ok: true, action }; }
    }
    if (action === "previous") {
      const btn = document.querySelector(".ytp-prev-button, [data-testid='control-button-skip-back'], [aria-label*='Previous' i]");
      if (btn) { btn.click(); return { ok: true, action }; }
      el.currentTime = 0;
      return { ok: true, action: "restart" };
    }
    return { ok: false, reason: "unsupported" };
  } catch (err) {
    return { ok: false, reason: String(err) };
  }
}

function injectedProbeFrame() {
  const els = Array.from(document.querySelectorAll("video, audio"));
  if (!els.length) return null;
  const playing = els.find((el) => !el.paused && !el.ended && el.readyState >= 1);
  const el =
    playing ||
    els
      .filter((e) => (Number.isFinite(e.duration) && e.duration >= 15) || (e.tagName === "VIDEO" && (e.videoWidth || 0) >= 240))
      .sort((a, b) => (b.duration || 0) - (a.duration || 0))[0];
  if (!el) return null;
  let isFrame = false;
  try { isFrame = window !== window.top; } catch (_) { isFrame = true; }
  return {
    active: true,
    is_frame: isFrame,
    playing: !el.paused && !el.ended,
    muted: Boolean(el.muted || el.volume === 0),
    position_sec: Math.round((Number.isFinite(el.currentTime) ? el.currentTime : 0) * 10) / 10,
    duration_sec: Math.round((Number.isFinite(el.duration) ? el.duration : 0) * 10) / 10,
    url: location.href,
  };
}

async function execViaScripting(tabId, cmd) {
  if (!chrome.scripting || !chrome.scripting.executeScript) {
    return { ok: false, error: "scripting_unavailable" };
  }
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      func: injectedMediaCommand,
      args: [cmd],
    });
    for (const r of results || []) {
      if (r && r.result && r.result.ok) {
        return { ...r.result, method: "browser_script", frame_id: r.frameId };
      }
    }
    return { ok: false, error: "No controllable <video>/<audio> element found in any frame." };
  } catch (err) {
    return { ok: false, error: String(err) };
  }
}

async function probeTabFrames(tabId) {
  if (!chrome.scripting || !chrome.scripting.executeScript) return;
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      func: injectedProbeFrame,
    });
    let fmap = tabFrames.get(tabId);
    for (const r of results || []) {
      if (r && r.result && r.result.active) {
        if (!fmap) {
          fmap = new Map();
          tabFrames.set(tabId, fmap);
        }
        fmap.set(typeof r.frameId === "number" ? r.frameId : 0, r.result);
      }
    }
  } catch (_) {}
}

function pickTargetEntry(targetApp, targetTabId) {
  const snapshot = buildSnapshot();
  if (!snapshot.length) return null;
  if (typeof targetTabId === "number") {
    const exact = snapshot.find((t) => t.tab_id === targetTabId);
    if (exact) return exact;
  }
  const want = String(targetApp || "").trim().toLowerCase();
  if (want) {
    const matched = snapshot.filter((t) => {
      const app = String(t.app || "").toLowerCase();
      const title = String(t.title || "").toLowerCase();
      const url = String(t.url || "").toLowerCase();
      return (
        app === want ||
        app.includes(want) ||
        want.includes(app) ||
        url.includes(want) ||
        title.includes(want) ||
        want === "chrome" ||
        want === "edge" ||
        want === "browser"
      );
    });
    if (!matched.length) return null;
    return matched.find((t) => t.playing) || matched[0];
  }
  return snapshot.find((t) => t.playing) || snapshot[0];
}

function connectWS() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  try {
    ws = new WebSocket(WS_URL);
  } catch (_) {
    scheduleReconnect();
    return;
  }

  ws.onopen = () => {
    connected = true;
    reconnectDelay = 1000;
    refreshAllTabs().then(sendTabsSnapshot);
  };

  ws.onclose = () => {
    connected = false;
    ws = null;
    scheduleReconnect();
  };

  ws.onerror = () => {
    try { ws && ws.close(); } catch (_) {}
  };

  ws.onmessage = async (event) => {
    let msg;
    try { msg = JSON.parse(String(event.data)); } catch (_) { return; }
    if (msg.type !== "media_command") return;

    const cmdId = msg.cmd_id;
    const action = String(msg.action || "");
    const cmdPayload = {
      type: "execute_media_command",
      action,
      seconds: msg.seconds || 10,
      playback_rate: msg.playback_rate,
    };
    const target = pickTargetEntry(msg.target_app, msg.tab_id);
    let result = { ok: false, error: "No matching browser media tab." };

    if (target) {
      const tabId = target.tab_id;
      const frameId = typeof target.frame_id === "number" ? target.frame_id : 0;

      // 1. Try existing content script in the tracked frame (fastest <5ms path)
      if (!target.audible_only) {
        try {
          const r = await chrome.tabs.sendMessage(tabId, cmdPayload, { frameId });
          if (r && r.ok) result = { ...r, app: target.app, tab_id: tabId };
        } catch (_) {}
      }

      // 2. If content script wasn't injected (pre-existing tab / sandboxed iframe), execute across ALL frames!
      if (!result || !result.ok) {
        const sr = await execViaScripting(tabId, cmdPayload);
        if (sr && sr.ok) {
          result = { ...sr, app: target.app, tab_id: tabId };
        } else if (action === "mute_player" || action === "mute_on" || action === "mute_off") {
          // 3. Guaranteed tab-level mute fallback via Chrome tabs API
          try {
            const tab = await chrome.tabs.get(tabId);
            const curMuted = Boolean(tab?.mutedInfo?.muted);
            const nextMuted = action === "mute_on" ? true : action === "mute_off" ? false : !curMuted;
            await chrome.tabs.update(tabId, { muted: nextMuted });
            result = { ok: true, action, muted: nextMuted, method: "browser_tab_mute", app: target.app, tab_id: tabId };
          } catch (e2) {
            result = { ok: false, error: String(e2) };
          }
        } else if (sr && sr.error) {
          result = sr;
        }
      }
    }

    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "command_result", cmd_id: cmdId, ...result }));
    }
    setTimeout(() => refreshAllTabs().then(sendTabsSnapshot), 180);
  };
}

let lastProbeTs = 0;
async function refreshAllTabs() {
  try {
    const tabs = await chrome.tabs.query({});
    const liveIds = new Set();
    const shouldProbe = Date.now() - lastProbeTs > 4500;
    if (shouldProbe) lastProbeTs = Date.now();
    for (const tab of tabs) {
      if (!tab.id) continue;
      liveIds.add(tab.id);
      tabMeta.set(tab.id, {
        title: tab.title || "",
        url: tab.url || "",
        audible: Boolean(tab.audible),
        muted: Boolean(tab.mutedInfo?.muted),
      });
      // Auto-discover <video> iframes in audible tabs even if user never refreshed the tab!
      if (shouldProbe && tab.audible && !tabFrames.has(tab.id)) {
        probeTabFrames(tab.id);
      }
    }
    for (const id of Array.from(tabMeta.keys())) {
      if (!liveIds.has(id)) tabMeta.delete(id);
    }
    for (const id of Array.from(tabFrames.keys())) {
      if (!liveIds.has(id)) tabFrames.delete(id);
    }
  } catch (_) {}
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.type === "media_state" && sender.tab && sender.tab.id) {
    const tabId = sender.tab.id;
    const frameId = typeof sender.frameId === "number" ? sender.frameId : 0;
    tabMeta.set(tabId, {
      title: sender.tab.title || "",
      url: sender.tab.url || "",
      audible: Boolean(sender.tab.audible),
      muted: Boolean(sender.tab.mutedInfo?.muted),
    });
    if (!tabFrames.has(tabId)) tabFrames.set(tabId, new Map());
    const fmap = tabFrames.get(tabId);
    if (msg.state && msg.state.active) fmap.set(frameId, msg.state);
    else fmap.delete(frameId);
    if (fmap.size === 0) tabFrames.delete(tabId);
    sendTabsSnapshot();
    return false;
  }
  if (msg && msg.type === "popup_status") {
    const tabs = buildSnapshot().map((t) => ({
      tabId: t.tab_id,
      app: t.app,
      title: t.title,
      playing: t.playing,
    }));
    sendResponse({ connected, tabs });
    return true;
  }
  return false;
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.audible !== undefined || changeInfo.mutedInfo || changeInfo.title || changeInfo.url) {
    tabMeta.set(tabId, {
      title: tab.title || "",
      url: tab.url || "",
      audible: Boolean(tab.audible),
      muted: Boolean(tab.mutedInfo?.muted),
    });
    if (changeInfo.audible && !tabFrames.has(tabId)) {
      probeTabFrames(tabId);
    }
    sendTabsSnapshot();
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  tabFrames.delete(tabId);
  tabMeta.delete(tabId);
  sendTabsSnapshot();
});

connectWS();
setInterval(() => {
  if (!ws || ws.readyState !== WebSocket.OPEN) connectWS();
  else refreshAllTabs().then(sendTabsSnapshot);
}, 2500);
