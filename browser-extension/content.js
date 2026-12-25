(() => {
  const HOST_APP_MAP = [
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
    ["vimeo.com", "Vimeo"],
    ["dailymotion.com", "Dailymotion"],
    ["kick.com", "Kick"],
    ["bilibili.com", "Bilibili"],
  ];

  const IS_TOP = (() => {
    try {
      return window === window.top;
    } catch (_) {
      return false;
    }
  })();

  function prettyHost(hostname) {
    const clean = String(hostname || "")
      .toLowerCase()
      .replace(/^www\./, "");
    return clean || "Web Media";
  }

  function detectApp() {
    const h = location.hostname.toLowerCase();
    for (const [needle, label] of HOST_APP_MAP) {
      if (h.includes(needle)) return label;
    }
    return prettyHost(h);
  }

  function isRealMediaElement(el) {
    if (!el) return false;
    if (!el.paused && !el.ended) return true;
    const dur = Number.isFinite(el.duration) ? el.duration : 0;
    if (dur >= 15) return true;
    if (el.tagName === "VIDEO" && (el.videoWidth || 0) >= 240 && el.readyState >= 2) return true;
    if (el.tagName === "AUDIO" && dur >= 8 && el.readyState >= 2) return true;
    return false;
  }

  function findMediaElement() {
    const els = Array.from(document.querySelectorAll("video, audio"));
    if (!els.length) return null;
    // Prefer actively playing un-ended media element first
    const playing = els.find((el) => !el.paused && !el.ended && el.readyState >= 1);
    if (playing) return playing;
    const real = els.filter(isRealMediaElement);
    if (!real.length) return null;
    return real.sort((a, b) => (b.duration || 0) - (a.duration || 0))[0] || null;
  }

  function cleanTitle(app) {
    let t = (document.title || "").replace(/^\(\d+\)\s*/, "").trim();
    const suffixes = [
      " - YouTube",
      " - Netflix",
      " - Prime Video",
      " - Twitch",
      " - SoundCloud",
      " - Spotify",
      " - JioHotstar",
      " - Hotstar",
    ];
    for (const s of suffixes) {
      if (t.endsWith(s)) t = t.slice(0, -s.length).trim();
    }
    return t || app;
  }

  function getArtist(app) {
    if (app === "YouTube") {
      const ch = document.querySelector("#owner #channel-name a, ytd-channel-name a");
      if (ch && ch.textContent) return ch.textContent.trim().slice(0, 60);
    }
    if (app === "Spotify Web") {
      const artist = document.querySelector('[data-testid="context-item-info-artist"], [data-testid="context-item-info-subtitles"]');
      if (artist && artist.textContent) return artist.textContent.trim().slice(0, 60);
    }
    if (navigator.mediaSession && navigator.mediaSession.metadata && navigator.mediaSession.metadata.artist) {
      return String(navigator.mediaSession.metadata.artist).slice(0, 60);
    }
    return app;
  }

  function getState() {
    const app = detectApp();
    const el = findMediaElement();
    const hasMeta = Boolean(
      IS_TOP &&
        navigator.mediaSession &&
        navigator.mediaSession.metadata &&
        navigator.mediaSession.metadata.title
    );
    const metaTitle = hasMeta ? String(navigator.mediaSession.metadata.title).trim() : "";
    if (!el && !hasMeta) {
      return { active: false, is_frame: !IS_TOP, app, playing: false, muted: false, position_sec: 0, duration_sec: 0 };
    }
    const dur = el && Number.isFinite(el.duration) ? Math.max(0, el.duration) : 0;
    const pos = el && Number.isFinite(el.currentTime) ? Math.max(0, el.currentTime) : 0;
    const playing = el ? !el.paused && !el.ended : navigator.mediaSession?.playbackState === "playing";
    const title = (metaTitle || cleanTitle(app)).slice(0, 100);
    return {
      active: true,
      is_frame: !IS_TOP,
      app,
      title,
      artist: getArtist(app),
      playing: Boolean(playing),
      muted: Boolean(el ? el.muted || el.volume === 0 : false),
      position_sec: Math.round(pos * 10) / 10,
      duration_sec: Math.round(dur * 10) / 10,
      url: location.href,
    };
  }

  function executeCommand(msg) {
    const action = String(msg.action || "");
    const seconds = Math.max(1, Math.min(600, Number(msg.seconds || 10)));
    const app = detectApp();
    const el = findMediaElement();

    if (action === "play") {
      if (el) { el.play().catch(() => {}); return { ok: true, action }; }
      const btn = document.querySelector('[data-testid="control-button-playpause"], .ytp-play-button, [aria-label*="Play" i]');
      if (btn) { btn.click(); return { ok: true, action }; }
    } else if (action === "pause" || action === "stop") {
      if (el) { el.pause(); if (action === "stop") el.currentTime = 0; return { ok: true, action }; }
    } else if (action === "play_pause") {
      if (el) {
        if (el.paused) el.play().catch(() => {});
        else el.pause();
        return { ok: true, action, playing: !el.paused };
      }
      const btn = document.querySelector('[data-testid="control-button-playpause"], .ytp-play-button');
      if (btn) { btn.click(); return { ok: true, action }; }
    } else if (action === "seek_forward" && el) {
      const target = el.currentTime + seconds;
      el.currentTime = Number.isFinite(el.duration) ? Math.min(el.duration - 0.5, target) : target;
      return { ok: true, action, seconds };
    } else if (action === "seek_backward" && el) {
      el.currentTime = Math.max(0, el.currentTime - seconds);
      return { ok: true, action, seconds };
    } else if (action === "mute_player" && el) {
      el.muted = !el.muted;
      if (!el.muted && el.volume === 0) el.volume = 0.8;
      return { ok: true, action, muted: el.muted };
    } else if (action === "mute_on" && el) {
      el.muted = true;
      return { ok: true, action, muted: true };
    } else if (action === "mute_off" && el) {
      el.muted = false;
      if (el.volume === 0) el.volume = 0.8;
      return { ok: true, action, muted: false };
    } else if (action === "set_speed" && el) {
      const rate = Math.max(0.25, Math.min(3.0, Number(msg.playback_rate || 1.0)));
      el.playbackRate = rate;
      return { ok: true, action, playback_rate: rate };
    } else if (action === "fullscreen") {
      if (document.fullscreenElement) {
        document.exitFullscreen().catch(() => {});
      } else if (el && el.requestFullscreen) {
        el.requestFullscreen().catch(() => {});
      } else {
        const fsBtn = document.querySelector(".ytp-fullscreen-button, [aria-label*='fullscreen' i]");
        if (fsBtn) fsBtn.click();
      }
      return { ok: true, action };
    } else if (action === "next") {
      const btn =
        document.querySelector(".ytp-next-button") ||
        document.querySelector('[data-testid="control-button-skip-forward"]') ||
        document.querySelector('[aria-label*="Next" i]');
      if (btn) { btn.click(); return { ok: true, action }; }
    } else if (action === "previous") {
      const btn =
        document.querySelector(".ytp-prev-button") ||
        document.querySelector('[data-testid="control-button-skip-back"]') ||
        document.querySelector('[aria-label*="Previous" i]');
      if (btn) { btn.click(); return { ok: true, action }; }
      if (el) { el.currentTime = 0; return { ok: true, action: "restart" }; }
    }
    return { ok: false, error: `Could not execute ${action} on ${app}` };
  }

  let lastSig = "";
  function pushState() {
    try {
      const st = getState();
      const sig = `${st.active}|${st.playing}|${st.title}|${Math.floor(st.position_sec / 2)}|${st.muted}`;
      if (sig === lastSig) return;
      // Avoid spamming inactive non-top frames on every blank iframe load
      if (!st.active && !lastSig) return;
      lastSig = sig;
      chrome.runtime.sendMessage({ type: "media_state", state: st });
    } catch (_) {
      // Extension context may reload cleanly
    }
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === "execute_media_command") {
      const res = executeCommand(msg);
      sendResponse(res);
      lastSig = "";
      setTimeout(pushState, 160);
      return true;
    }
    if (msg && msg.type === "request_media_state") {
      sendResponse(getState());
      return true;
    }
    return false;
  });

  setInterval(pushState, 1500);
  setTimeout(pushState, 500);
})();
