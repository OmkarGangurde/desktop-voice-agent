# Mama v5 — Production Audit, Gap Analysis & Upgrade Plan

**Date:** 2026-12-24
**Goal:** Finalize **Mama** for production Windows distribution across any laptop, fixing UI navigation lag, choppy TTS, STT accuracy/latency, adding safe DB clearing with warning confirmation, and documenting exact build progress.

---

## 1. Research Summary & Decisions

| Area | Finding | Production Change |
| :--- | :--- | :--- |
| **STT Accuracy & Latency (EN/HI/MR/TE)** | `base` (74M) struggles on Indic scripts & Indian English. `large-v3-turbo` (809M) is too slow on CPU (>0.8–1.5× RTF). **`small` int8 (244M, ~240 MB, <1.5 GB RAM)** is the exact CPU sweet spot for accuracy + speed on modern laptops. | Upgrade default multilingual STT model on ≥12 GB RAM laptops to **`small`** (keep `base` on 8 GB laptops) + enable **`without_timestamps=True`** (~20–30% faster Whisper decode). |
| **Continuous Gemini-Live-Style TTS** | Calling `sd.play()` per clause re-opens Windows WASAPI repeatedly, causing pops & 80–250 ms dead gaps. | Replace per-clause `sd.play()` with a **persistent `sounddevice.OutputStream` callback ring-buffer (24 kHz)** inside `SpeakerEngine`, plus tighter `ClauseChunker` (`18` / `55` chars) and instant `<10 ms` barge-in buffer flush. |
| **UI Navigation Lag** | (1) `useVoiceWS()` + `useSettings()` lived inside each page, tearing down/reconnecting WebSocket and re-fetching 4 APIs on every tab click! (2) Recharts ran entrance animations on all 7 charts simultaneously. (3) `next dev` compiles routes lazily on click. | Lift WebSocket & Settings into a single persistent **`AppDataProvider`** in `layout.tsx` (`0` reconnects, `<16 ms` tab switches!) + disable Recharts mount animations (`isAnimationActive={false}`). |
| **Clear DB Safety** | No UI/API exists to wipe historical logs cleanly. | Add **`POST /api/analytics/clear-db`** requiring exact `{"confirm": "CLEAR"}` (keeps API keys & Settings intact!) + warning modal on `/analytics` with row counts, optional workspace checkbox, and typed confirmation. |
| **Multi-Laptop Packaging Audit** | `tauri.conf.json` had `"resources": []` and `build-sidecar.ps1` lacked v3/v4 hidden imports (`ddgs`, `bs4`, `win32clipboard`, `wmi`, `pyperclip`, `screen_brightness_control`). | Wire `resources` in `tauri.conf.json` (commented note or exact path once sidecar rebuilt) and update `build-sidecar.ps1` with all v3/v4 hidden imports & CUDA audit. |

---

## 2. Production Readiness Status

### Working & Verified
- Isolated CPU-only Python 3.12 venv + PyInstaller `--onedir` build script
- Hardware auto-detector (`RTX 3050 Ti · 100% GPU` + `GpuPreference=2;` dGPU registry helper)
- Windows Credential Manager API vault (`Gemini`, `Serper`, `Tavily` — zero plaintext keys)
- Hybrid LLM router with privacy gate (`sensitive_turn` latch), HTTP `429` circuit breaker, persistent HTTP pool
- Key-free + API-key multi-tier web search (`Serper News/Search → Tavily → ddgs.news → ddgs.text → DDG HTML`) + 90s TTL cache
- 33+ Windows automation tools (apps, volume, brightness, media, window management/snap, files, Downloads organizer HITL-gated, clipboard, dev/git, screenshot → `CF_DIB` clipboard, memory, notes, to-dos, spoken reminder scheduler)
- Multilingual `"Mama"` wake word + 10s follow-up window + silent sleep mode
- 9 HD Edge-TTS voice packs (EN/HI/MR/TE) + Speed/Pitch controls
- Permanent SQLite archive (`date_local`, `time_local` stored on all 8 tables) + timestamped CSV exports
- Plain-language portfolio `/analytics` dashboard (API limits, latency waterfall, speed distribution, PC health, action reliability)

### Still Needed After v5 for Public Release
1. Rebuild `backend/dist/voice-agent-backend/` via updated `scripts/build-sidecar.ps1`
2. Add built sidecar into `tauri.conf.json` `bundle.resources` and run `npx tauri build` to produce the standalone Windows `.exe` NSIS installer
3. Test installer on a **clean second Windows laptop** (without Python/Node/Ollama)
4. Code-signing certificate (optional, eliminates Windows SmartScreen warning)
5. Optional: true bidirectional **Gemini Live WebSocket native audio** mode (paid tier) for sub-300 ms voice-to-voice conversation
6. Optional: **Auto-updater** (`tauri-plugin-updater`) and **git-ignored CI build** via GitHub Actions

---

## 3. Execution Order
1. Backend: `POST /api/analytics/clear-db` + `SpeakerEngine` persistent `OutputStream` ring buffer + `WhisperTranscriber` `without_timestamps=True` & `small` tier upgrade
2. Frontend: Persistent `AppDataProvider` (eliminates WS reconnect & fetch lag on navigation) + Recharts `isAnimationActive={false}` + Clear Database Warning Modal on `/analytics`
3. Packaging: Update `scripts/build-sidecar.ps1` with all v3/v4 hidden imports & portability guard
4. Verification: `pytest`, `tsc --noEmit`, `npm run build`, live audio/TTS/DB-clear API tests
