# Mama v6 — Autonomous Windows PC Operator & Dynamic Island Live Activities Plan

## 1. Problems Solved in Mama v6
1. **`"open YouTube on Chrome"` only opened Chrome** (and Ollama hallucinated `"You are now on YouTube in Chrome."`).
   - **Fix:** Add deterministic multilingual website & search intents (`open <site> [on/in chrome/edge/browser]`, `search youtube for <q>`, `play <q> on youtube`, `search google for <q>`) dispatching `open_url` with exact URLs (and launching Chrome when explicitly requested, never bare `open_app("chrome")`).
   - Also expand `_TOOL_CATEGORY_RULES` in `backend/main.py` so website names (`youtube`, `gmail`, `github`, `chatgpt`, `whatsapp`, etc.) always expose the `web` tool category to the agent.
2. **Local-First Smart Routing (flip `auto_hybrid`)**
   - Previously, `auto_hybrid` routed to **Gemini first** on 4 GB VRAM laptops (even for everyday chat and news summaries!).
   - **New policy:** Under `auto_hybrid` when local Ollama is reachable (`100% GPU`, free, private):
     - **Local Ollama FIRST** for everyday chat, news/web summaries, tool execution, and quick Q&A.
     - **Escalate to Gemini FIRST** ONLY for hard/complex tasks (`is_complex_task(prompt)` — long multi-part prompts > 450 chars, coding/debugging/architecture/refactoring/deep analysis/comparisons/essays, or explicit `"use gemini"` / `"ask gemini"`), with Ollama as fallback.
     - **Fallback to Gemini** automatically if Ollama is offline, times out, or errors.
     - **Private/clipboard/secret turns** ALWAYS stay strictly local-only.
     - `force_local` = Ollama only; `cloud_first` = Gemini first.
3. **API Key Vault UX (remove cramped green pills, add Eye reveal & clean edit)**
   - Replace loud green masked pills with clean editable input fields displaying saved status subtly (`Saved`), inline **Eye (`Show`/`Hide`)** toggle (loopback-only reveal endpoint — never cached in `localStorage`), **Save / Update**, **Test**, and **Delete** buttons.
4. **Interactive Top Navbar Mode Pill (`Hybrid`)**
   - Clicking the top navbar pill cycles `Hybrid (Local + Gemini)` → `Local Only` → `Gemini First` and persists live via `PATCH /api/settings` across both Dashboard and Dynamic Island.
5. **Multilingual Voice Pack Auto-Switching**
   - Settings now explicitly documents that detected languages auto-match native HD voices (`EN → Ava`, `HI → Swara`, `MR → Aarohi`, `TE → Shruti`).

---

## 2. Dynamic Island Live Activities Matrix (Apple-Inspired on Windows)

| Live Activity | Trigger | Compact Pill UI | Expanded / Interactive Controls | Phase |
| :--- | :--- | :--- | :--- | :--- |
| **Now Playing (GSMTC)** | Spotify, Chrome/Edge YouTube, VLC, Apple Music playing audio | Album/music icon + scrolling track title + mini emerald equalizer | Hover/click: Track, Artist, Source App, **Prev / Play-Pause / Next** | **v6 Phase 1 (Now)** |
| **Live Toast HUD** | Screenshot→Clipboard, Volume, Brightness, Mute, Settings saved | crisp icon + `"Screenshot copied"` / `"Volume → 50%"` | Auto-dismisses after 2.5s back to idle/media | **v6 Phase 1 (Now)** |
| **Reminder Countdown** | Active reminder due within 60 minutes | Bell icon + `MM:SS` ticking badge | Shows reminder text on hover/fire | **v6 Phase 1 (Now)** |
| **Voice & Agent Steps** | Wake `"Mama"`, STT, LLM, Tool chain | Animated waveform / spinner + `"Step 2/6 · Searching web…"` | Tap to interrupt (barge-in) | Done (v3–v5) |
| **HITL Approval Card** | Destructive tools (`delete_file`, `run_powershell`, `kill_process`, `system_power`, `organize_downloads`) | Amber border warning card | **Approve (`↵`) / Cancel (`Esc`)** | Done (v2) |
| **Battery / Charging Alert** | Plugged in, unplugged, or battery ≤ 20% | Battery icon + `%` warning toast | Quick link to Battery Saver settings | Phase 2 |
| **Focus / Pomodoro Timer** | `"start 25 minute focus timer"` | Timer icon + ticking `24:59` ring | Pause / Cancel / Auto-DND | Phase 2 |
| **Download Complete Pill** | New file appears in `Downloads/` | Download arrow + filename | `"Open"` / `"Organize"` quick actions | Phase 3 |

---

## 3. Complete Hands-Free Windows PC Operator Capabilities (EN / HI / MR / TE)

| Category | Voice Commands (Examples) | Mechanism / Safety | Status |
| :--- | :--- | :--- | :--- |
| **Websites & Search** | `"open YouTube on Chrome"`, `"play Arijit Singh on YouTube"`, `"search Google for Weather Pune"`, `"यूट्यूब खोलो"`, `"యూట్యూబ్ తెరువు"` | Deterministic `open_url` + browser target (`chrome`/`edge`/default) | **v6 Phase 1 (Now)** |
| **Live Web Grounding** | `"latest India news"`, `"nifty price today"`, `"आज की ताज़ा खबर"`, `"आजची बातमी"`, `"ఈరోజు వార్తలు"` | `Serper /news or /search → Tavily → ddgs.news → ddgs.text → DDG HTML`, 90s TTL cache, summarized **locally by Ollama first** | Done + Local-First in v6 |
| **Media Control** | `"play/pause"`, `"next song"`, `"previous track"`, `"गाना रोको"`, `"पुढचे गाणे"`, `"తదుపరి పాట"` | Win32 media VKs + GSMTC live state | Done + GSMTC in v6 |
| **Windows & Virtual Desktops** | `"snap Chrome left"`, `"minimize VS Code"`, `"new desktop"`, `"next desktop"`, `"previous desktop"`, `"show desktop"` | `pygetwindow` + Win32 `Win+Ctrl+Left/Right/D` / `Win+D` | **v6 Phase 1 (Now)** |
| **System Settings Shortcuts** | `"open Wi-Fi settings"`, `"Bluetooth settings"`, `"sound settings"`, `"display settings"`, `"night light"`, `"dark mode settings"` | Allowlisted `ms-settings:*` URI launcher | **v6 Phase 1 (Now)** |
| **Volume & Brightness** | `"volume 40"`, `"mute"`, `"brightness 70"`, `"आवाज 50 करो"`, `"బ్రైట్‌నెస్ 60"` | `pycaw` + `screen-brightness-control` + Island HUD toast | Done + HUD toast in v6 |
| **Screenshots & Vision** | `"take screenshot"`, `"स्क्रीनशॉट लो"`, `"స్క్రీన్‌షాట్"` | Lossless 32-bit `CF_DIB` → Windows clipboard | Done (v4) |
| **Files & Dev Operator** | `"find report.pdf"`, `"recent downloads"`, `"git status"`, `"open project assistant"`, `"organize downloads"` | Safe allowlisted paths; `organize_downloads` HITL-gated | Done (v3) |
| **Memory / Notes / To-Dos / Reminders** | `"remind me in 10 minutes"`, `"add todo buy milk"`, `"remember I prefer dark mode"` | SQLite WAL + 5s scheduler + Island countdown | Done + countdown in v6 |
| **PowerShell / Kill / Delete** | `"run git log"`, `"close stuck app"`, `"delete temp file"` | Always **HITL Approve/Cancel** on Dynamic Island | Done (v2) |
| **UI Automation / Vision Click** | `"what's on my screen?"`, `"click submit button"` | On-demand screenshot → Gemini Vision escalation (opt-in) | Phase 2 |
| **Multi-Step Macros / Routines** | `"start coding mode"` (VS Code + Terminal + Spotify + snap left/right) | Named composable tool plans | Phase 2 |
| **App-Specific Integrations** | WhatsApp Web quick chat, Gmail compose, Calendar lookup | Browser deep-links + OAuth opt-in | Phase 3 |

---

## 4. Rollout & Verification Checklist
- **Phase 1 (Current Sprint):**
  - `docs/plans/mama_v6_dynamic_island_operator.md`
  - Deterministic EN/HI/MR/TE site, YouTube/Google search, virtual desktop, and `ms-settings:*` fast intents
  - Local-first `auto_hybrid` routing with `is_complex_task()` Gemini escalation
  - Loopback-safe Key Vault reveal + clean editable UI (Eye toggle, no loud green pills)
  - Interactive top navbar mode pill (`Hybrid` / `Local Only` / `Gemini First`)
  - Explicit Voice Pack auto-matching caption
  - `backend/system/media_session.py` (Windows GSMTC via `winrt-Windows.Media.Control`) + live toast + reminder countdown on Dynamic Island
  - Full `pytest` + `tsc --noEmit` + `npm run build` + live WS verification
