# Mama — Portable Windows Voice & Autonomous PC-Operator Assistant

<p align="center">
  <strong>An Apple-inspired, privacy-first, local-first Windows desktop voice assistant featuring a morphing Dynamic Island floating HUD, universal media & streaming control, multilingual voice (EN / हिन्दी / मराठी / తెలుగు), live web grounding, and real-time analytics.</strong>
</p>

<p align="center">
  <a href="https://github.com/OmkarGangurde/desktop-voice-agent/releases/latest">
    <img alt="Download Windows x64" src="https://img.shields.io/badge/Download-Windows%20x64%20(v0.3.1)-0ea5e9?style=for-the-badge&logo=windows" />
  </a>
  <img alt="Version" src="https://img.shields.io/badge/version-0.3.1-10b981?style=for-the-badge" />
  <img alt="Tests" src="https://img.shields.io/badge/tests-68%20passed-22c55e?style=for-the-badge" />
  <img alt="Local AI" src="https://img.shields.io/badge/AI-Ollama%20GPU%20%2B%20Gemini-8b5cf6?style=for-the-badge" />
  <img alt="Auto Update" src="https://img.shields.io/badge/Auto--Update-Tauri%20v2%20%2B%20GitHub-06b6d4?style=for-the-badge" />
</p>

---

## Install (Windows x64)

> **Latest Release:** [Download `Mama Voice Assistant_0.3.1_x64-setup.exe`](https://github.com/OmkarGangurde/desktop-voice-agent/releases/latest)
>
> Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/) *(pending open-source onboarding; unsigned builds verify via SHA-256 checksum in the meantime)*.
>
> *(Repository: `https://github.com/OmkarGangurde/desktop-voice-agent` — also see [All Releases](https://github.com/OmkarGangurde/desktop-voice-agent/releases))*

1. Download **`Mama Voice Assistant_0.3.1_x64-setup.exe`** from the link above.
2. Run the installer. *(If Windows SmartScreen shows "Windows protected your PC" on an unsigned community build, click **More info → Run anyway** — or see [Code Signing Status](#code-signing--security).)*
3. Mama launches directly into the **top-center Dynamic Island pill** (and auto-starts hidden at login). Hover the pill and click the **Dashboard** icon to open Setup / Analytics / Settings.
4. *(Optional, recommended for full offline use)* In **Setup** or **Settings → Offline Models**, install:
   - **Ollama + `llama3.2:3b` / `1b`** (auto-scaled to your RAM/GPU tier)
   - **Whisper `base`** offline speech-to-text
   - **Piper ONNX voices** (`en_US-ryan-medium`, `hi_IN-rohan-medium`, `mr_IN-google-medium`, `te_IN-padmavathi-medium`)
5. *(Optional, for background browser tabs & ANY streaming site)* Install the bundled **Mama Media Bridge** Chrome/Edge extension:
   - Open **Settings → Browser Extension → Open Extension Folder**
   - Go to `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and select the folder.
6. *(Optional, for cloud escalation & breaking news)* Paste your free **Gemini**, **Serper**, or **Tavily** keys in **Settings → API Key Vault** (each key has a built-in **`i` setup guide**). Keys are encrypted by **Windows Credential Manager (`WinVaultKeyring`)** — never stored in plain text or `localStorage`.

### Platform & Architecture Matrix

| Platform / Arch | Status | Notes |
| --- | --- | --- |
| **Windows 10/11 `x64`** | **Production Ready (`v0.3.1`)** | Full NSIS installer + Tauri v2 auto-updater + lightweight portable sidecar + MV3 extension |
| **Windows 11 `ARM64`** | **Planned (native runner required)** | Python audio/ONNX C extensions (`ctranslate2`, `onnxruntime`, `pywin32`, `winrt`) cannot be reliably cross-compiled from x64; must build natively on `windows-11-arm` |
| **Linux (`x64`)** | **Roadmap / Partial** | Core FastAPI/LLM/Next.js UI are portable, but Windows-native automation (`winrt`, `pycaw`, `comtypes`, `pywin32`, `wmi`, `WinVaultKeyring`) requires Linux backends (`playerctl`/MPRIS, `pactl`, `libsecret`, `xdotool`) |

---

## Key Features

### 1. Dynamic Island Floating HUD (Apple-Inspired)
- **Morphing pill** across all voice states: `idle`, `listening`, `thinking`, `tool_running`, `awaiting_confirmation`, `speaking`, `degraded`, and `error`.
- **Hover anytime** (even while listening, thinking, or speaking) to reveal **Now Playing** and **Quick Actions** without losing live voice status or one-click barge-in.
- **Universal Now Playing (`1/N` switcher)** showing simultaneous media across **VLC**, **Spotify**, **YouTube**, **Netflix**, **Prime Video**, **Twitch**, **SoundCloud**, and **any 3rd-party HTML5 streaming site** (including cross-origin `<iframe>` embeds via **Mama Media Bridge v1.2.0**).
- **Per-player live volume slider + mute toggle** powered directly by Windows Volume Mixer (`pycaw` `ISimpleAudioVolume`) and Chrome `scripting` all-frames injection — zero focus theft and zero cross-player hijacking.
- **Quick Controls:** Talk, Screenshot → Clipboard, Vol −/+, live System Mute/Volume `%`, Show Desktop, Mic Mute/Unmute, Dashboard toggle, Pin, and `Ctrl+Shift+Drag` repositioning (auto-clamped inside monitor bounds).

### 2. Local-First Hybrid AI & Autonomous PC Agent
- **Routing (`auto_hybrid`):** Everyday chat, web/news summaries, and personal/private context run **first on local Ollama** (auto-detects dedicated NVIDIA GPU vs integrated GPU/CPU). Complex multi-step prompts or offline fallback escalate to **Gemini** with circuit breakers.
- **Privacy Gate:** Clipboard contents, `.env`/secret paths, and private creator/user notes stay strictly local on Ollama.
- **Deterministic Multilingual Fast Intents (`< 5 ms`, EN / HI / MR / TE):** App/website launching (`open YouTube on Chrome`), YouTube/Google searches, compound commands (`unmute VLC and increase volume to 80%`), relative/absolute volume & brightness, screenshots → clipboard, virtual desktops, Windows Settings (`ms-settings:*`), date/time, and targeted media transport/seeking/speed/fullscreen/mute.
- **Human-in-the-Loop Safety:** Destructive actions (PowerShell execution, killing processes, lock/sleep/restart/shutdown, organizing Downloads) **always** require explicit **Approve / Cancel** on Dynamic Island.
- **Lightweight Offline RAG (`backend/memory/knowledge.py`):** Instant keyword + IDF retriever for creator profile, capabilities, and strict safety rules.

### 3. Low-Latency Multilingual Speech Pipeline
- **STT:** Hands-free `"Mama"` wake-word detection + Faster-Whisper `int8` CPU transcription (`en`, `hi`, `mr`, `te`), `pycaw` live Bluetooth mic hot-plug detection, and noise/hallucination filtering.
- **TTS:** Continuous natural male defaults (`Andrew`, `Madhur`, `Manohar`, `Mohan` via Edge-TTS) with sentence-level chunking, persistent 24 kHz ring-buffer streaming for gapless playback, instant `< 80 ms` barge-in cancel, and a **60-second offline circuit breaker** that switches straight to local **Piper ONNX** voices (`en_US-ryan-medium` etc.).

### 4. Real-Time Portfolio Analytics Dashboard
- Built to showcase production **Data Science & Systems Engineering**:
  - Permanent SQLite archival (`date_local`, `time_local` on every event — never silently pruned)
  - Latency breakdowns (STT, Web Search, LLM TTFT, TTS TTFB, total turnaround)
  - Provider routing split (`Local Fast`, `Ollama`, `Gemini`), API usage/quota tracking, hardware telemetry (CPU/RAM/GPU/VRAM), and tool execution history
  - Non-repeating **dynamic AI narrative** summary via local Ollama with non-blocking loading skeletons
  - Clear Database action with explicit warning confirmation modal

---

## Architecture Overview

```mermaid
flowchart LR
    U["User Voice / Dynamic Island"] -->|"WASAPI Mic / WebSocket"| WS["FastAPI Sidecar (127.0.0.1:8000)"]
    EXT["Mama Media Bridge v1.2.0 (MV3)"] -->|"ws://127.0.0.1:8000/ws/browser-media"| WS
    WS --> FI["Fast Intents (<5ms, EN/HI/MR/TE)"]
    WS --> RAG["Offline RAG + SQLite WAL"]
    WS --> WEB["Web Grounding (Serper -> Tavily -> DDGS)"]
    WS --> RTR["Hybrid Router (Local Ollama -> Gemini)"]
    FI --> OS["Windows Control (pycaw / GSMTC / Hotkeys / Win32)"]
    RTR --> OS
    WS --> TTS["Gapless TTS (Edge-TTS <-> Piper ONNX)"]
    WS --> UI["Next.js 15 Static Export + Tauri v2 Dual Window"]
```

| Layer | Technology |
| --- | --- |
| **Desktop Shell** | Tauri v2 (Rust), dual window (`main` dashboard + frameless always-on-top `island`), single-instance lock, system tray, autostart `--hidden` |
| **Frontend UI** | Next.js 15 static export, TypeScript, Tailwind CSS, Framer Motion, Lucide Icons, Recharts |
| **Backend Sidecar** | Python 3.12, FastAPI, Uvicorn, WebSockets, SQLite (WAL), PyInstaller `--onedir` (CPU-only, zero CUDA/PyTorch DLLs) |
| **Audio / Speech** | `sounddevice`, `silero-vad`, `faster-whisper` (`ctranslate2` int8), `edge-tts`, `piper-tts` (ONNX) |
| **OS & Media** | `pycaw`, `comtypes`, `winrt-Windows.Media.Control`, `pygetwindow`, `screen-brightness-control`, `mss`, `pyperclip`, `keyring` (`WinVaultKeyring`) |
| **Browser Bridge** | Manifest V3 extension (`tabs`, `scripting`, `all_frames: true`, `<all_urls>`) |

---

## Project Layout

```text
assistant/
├── backend/
│   ├── audio/          # WASAPI listener, Faster-Whisper STT, gapless Edge-TTS/Piper speaker
│   ├── memory/         # SQLite WAL store, analytics, lightweight offline RAG
│   ├── router/         # Local-first hybrid Ollama/Gemini router + 429 circuit breakers
│   ├── system/         # Hardware/GPU detector, WinVault secrets, media_session, browser_bridge, bootstrap
│   ├── tools/          # Fast intents, Windows OS/pycaw, desktop/media agent, web search, vision, files
│   ├── tests/          # 68 pytest unit & integration tests
│   ├── main.py         # FastAPI REST + /ws/voice + /ws/browser-media hub
│   └── sidecar_entry.py
├── frontend/
│   ├── src/app/        # /, /island, /analytics, /tools, /settings, /onboarding
│   ├── src/components/ # DynamicIsland, AudioWaveform, ApiKeyGuideModal, OfflineModelsPanel
│   ├── src/hooks/      # useVoiceWS, useSettings, shared types
│   └── src-tauri/      # Tauri v2 Rust host, NSIS bundler, resource mapping
├── browser-extension/  # Mama Media Bridge v1.2.0 (MV3)
├── scripts/            # setup-env.ps1, build-sidecar.ps1, comprehensive tests
└── .github/workflows/  # CI test & Windows release build workflow
```

---

## Build From Source (Windows x64)

```powershell
# 1. Backend isolated CPU-only venv
.\scripts\setup-env.ps1 -Profile full

# 2. Frontend dependencies
cd frontend
npm install

# 3. Run backend tests & frontend type-check
cd ..
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q
cd frontend
npx tsc --noEmit

# 4. Run dev mode (API + Next.js + Tauri Dynamic Island)
cd ..
.\scripts\dev-win.ps1

# 5. Build production CPU-only sidecar + NSIS installer
.\scripts\build-sidecar.ps1
cd frontend
npx tauri build
```

Output installer: `frontend/src-tauri/target/release/bundle/nsis/Mama Voice Assistant_0.3.0_x64-setup.exe`.

---

### Hardware Acceleration (How Dedicated GPU / iGPU / CPU Works)
- **LLM (`Ollama`):** Mama **automatically detects** dedicated NVIDIA/AMD GPUs vs integrated GPUs and RAM via `backend/system/hardware.py`:
  - **Dedicated GPU (≥ 4 GB VRAM):** runs `llama3.2:3b` on **100% GPU** for sub-second local responses.
  - **Integrated GPU / ≥ 12 GB RAM:** runs `llama3.2:3b` efficiently on CPU/RAM.
  - **Low-RAM Laptops (< 12 GB):** auto-scales down to `llama3.2:1b` or recommends `auto_hybrid` so your system never slows down.
- **Bundled Voice Sidecar (`voice-agent-backend.exe`):** Speech-to-text (`Faster-Whisper int8`), VAD (`silero-vad`), and offline TTS (`Piper ONNX`) run fast on **CPU without bundling ~1.8 GB of CUDA/PyTorch DLLs**, keeping the installer compact (~90 MB) and compatible with every Windows laptop (NVIDIA, AMD, or Intel).

---

## Automatic Updates & CI/CD

Installed Mama apps automatically check GitHub Releases (`latest.json`) via **Tauri v2's built-in updater plugin** on launch and every 6 hours, displaying a one-click **Update & Restart** banner verified with a free ed25519 signature (`TAURI_SIGNING_PRIVATE_KEY`).

To publish a new update to all users:
1. Bump version in `backend/config.py`, `frontend/package.json`, `frontend/src-tauri/Cargo.toml`, and `frontend/src-tauri/tauri.conf.json`.
2. Push a tag (e.g. `git tag v0.3.2 && git push origin v0.3.2`).
3. GitHub Actions runs all tests, builds the installer + `.sha256` + signed `latest.json`, and publishes the release — every installed app notifies users automatically.

## Code Signing & Security

- **API keys & privacy:** All keys are stored exclusively in **Windows Credential Manager** via `keyring` (`WinVaultKeyring`). Sensitive local data stays on-device.
- **No silent telemetry:** Analytics stay strictly in `%LOCALAPPDATA%\VoiceAgentDesktop\config.sqlite` on your PC.
- **Windows SmartScreen / SignPath Foundation:**
  - Until **SignPath Foundation** approves free OSS code signing (`https://signpath.org/`), Windows may show *"Windows protected your PC"* on first install — click **More info → Run anyway** (and verify the `.sha256` checksum on GitHub Releases).
  - Once approved, enable the SignPath step in `.github/workflows/release.yml` with `SIGNPATH_API_TOKEN` and `SIGNPATH_ORGANIZATION_ID` repository secrets to eliminate SmartScreen warnings automatically.
- **In-app update verification (already free & active):** Separate from SmartScreen, Tauri updater signatures use a free ed25519 keypair stored in GitHub Secret `TAURI_SIGNING_PRIVATE_KEY` (private key stays strictly off-repo).

---

## Creator

Built by **Omkar Sunil Gangurde** — Final-year B.Tech Computer Science & Engineering student (Class of 2027, G H Raisoni University, Amravati) specializing in Full-Stack Engineering & Applied AI/ML.

- **GitHub:** [github.com/OmkarGangurde](https://github.com/OmkarGangurde)
- **LinkedIn:** [linkedin.com/in/omkar-gangurde-654744224](https://linkedin.com/in/omkar-gangurde-654744224)
- **Portfolio:** [data-alchemist-eight-gold.vercel.app](https://data-alchemist-eight-gold.vercel.app)

## License

MIT — free to explore, fork, and build upon.
