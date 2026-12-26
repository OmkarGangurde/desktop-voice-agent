# Mama — Portable Offline-First Windows Voice & PC-Operator Assistant

<p align="center">
  <strong>An Apple-inspired, offline-first Windows desktop voice assistant featuring a morphing Dynamic Island floating HUD, a custom 405 KB neural wake-word model (<code>mama.onnx</code>), 4-language offline speech (EN / हिन्दी / मराठी / తెలుగు), universal media &amp; notification integration, WhatsApp &amp; Phone Link actions, and a real-time analytics dashboard.</strong>
</p>

<p align="center">
  <a href="https://github.com/OmkarGangurde/desktop-voice-agent/releases/latest">
    <img alt="Download Windows x64" src="https://img.shields.io/badge/Download-Windows%20x64%20(v0.3.8)-0ea5e9?style=for-the-badge&logo=windows" />
  </a>
  <img alt="Version" src="https://img.shields.io/badge/version-0.3.8-10b981?style=for-the-badge" />
  <img alt="Tests" src="https://img.shields.io/badge/tests-84%20passed-22c55e?style=for-the-badge" />
  <img alt="Tools" src="https://img.shields.io/badge/PC%20tools-46%20registered-f59e0b?style=for-the-badge" />
  <img alt="Offline First" src="https://img.shields.io/badge/AI-Offline--First%20(Ollama%20%2B%20Gemini%20Fallback)-8b5cf6?style=for-the-badge" />
  <img alt="Auto Update" src="https://img.shields.io/badge/Auto--Update-Tauri%20v2%20%2B%20GitHub-06b6d4?style=for-the-badge" />
</p>

---

## Install (Windows x64)

> **Latest Release:** [Download `Mama Voice Assistant_0.3.8_x64-setup.exe`](https://github.com/OmkarGangurde/desktop-voice-agent/releases/latest)
>
> Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/) *(pending open-source onboarding; unsigned builds verify via SHA-256 checksum in the meantime)*.
>
> *(Repository: `https://github.com/OmkarGangurde/desktop-voice-agent` — see [All Releases](https://github.com/OmkarGangurde/desktop-voice-agent/releases))*

1. Download **`Mama Voice Assistant_0.3.8_x64-setup.exe`** from the link above.
2. Run the installer. *(If Windows SmartScreen shows "Windows protected your PC" on an unsigned build, click **More info → Run anyway** — see [Code Signing & Security](#code-signing--security).)*
3. Mama launches directly into the **top-center Dynamic Island pill** and displays **`Setup required`** until the first-run verification gate passes. Click it to complete the 4-step **Setup** wizard:
   - **Step 1 — Offline Models (Resumable):** Install **Ollama + `llama3.2:3b` / `1b`** (auto-sized to your RAM/GPU), **Whisper `base`** STT, and **Piper ONNX** offline voice packs (EN / हिन्दी / मराठी / తెలుగు).
   - **Step 2 — Microphone & Voice Match:** Pick your microphone (or `System Default`) and optionally enroll the guided **"Hey Google"-style offline Voice Match**.
   - **Step 3 — Browser Extension *(Optional)*:** Load the bundled **Mama Media Bridge v1.2.0** extension for background tabs and embedded streaming players.
   - **Step 4 — Optional Fallback API Keys:** Optionally add **Gemini**, **Serper**, or **Tavily** keys (encrypted by Windows Credential Manager — each has an inline **`i`** setup guide).
4. Once verified, voice, Dynamic Island, and all 46 tools unlock automatically.

---

## Offline-First Architecture & Dataflow

Everything runs locally by default. Cloud services (**Edge-TTS**, **Gemini**) are strictly **last-resort fallbacks** or **opt-in switches** so API quotas never exhaust silently and network hiccups never freeze replies.

```mermaid
flowchart TD
    Mic["Microphone (16 kHz WASAPI)"] --> KWS["openWakeWord mama.onnx (1.77 ms / 80 ms frame, ~0.11% CPU)"]
    KWS --> VM{"Voice Match Enabled?"}
    VM -->|"Optional (<2 ms NumPy MFCC)"| STT["Faster-Whisper int8 (P-core tuned, local)"]
    VM -->|"Off (universal multi-user)"| STT
    STT --> Gate{"Setup Verified?"}
    Gate -->|"No"| Setup["Dynamic Island 'Setup required' -> /onboarding/"]
    Gate -->|"Yes"| Fast{"Fast Intent (<5 ms, EN/HI/MR/TE)?"}
    Fast -->|"Yes"| Tools["46 Windows Tools (pycaw / Win32 / WhatsApp / YouTube)"]
    Fast -->|"No"| Web{"Needs Live Web?"}
    Web -->|"Optional"| Search["Serper -> Tavily -> DDGS Fallback"]
    Search --> Router["Local-First Router (auto_hybrid)"]
    Web -->|"No"| Router
    Router -->|"Primary (0 API cost)"| Ollama["Local Ollama (dGPU VRAM auto-detected)"]
    Ollama -->|"Offline / explicit 'ask Gemini' / opt-in"| Gemini["Gemini Cloud Fallback"]
    Ollama --> Tools
    Gemini --> Tools
    Tools --> TTS{"Matching Language .onnx Installed?"}
    TTS -->|"Yes (~88 ms warm, 0 network)"| Piper["Local Piper ONNX (EN / HI / MR / TE)"]
    TTS -->|"Missing pack only"| Edge["Edge-TTS (2.8 s timeout + 5 min circuit breaker)"]
    WPN["Windows wpndatabase.db (read-only)"] --> Island["Dynamic Island (Win32 SetWindowPos, top-center)"]
    EXT["Mama Media Bridge v1.2.0 (MV3)"] -->|"ws://127.0.0.1:8000/ws/browser-media"| Island
    Piper --> Island
    Edge --> Island
```

### Measured Efficiency & Latency Matrix

| Component | Footprint | Measured Latency (i7-12700H / RTX 3050 Ti) | Notes |
| --- | --- | --- | --- |
| **Wake Word (`mama.onnx`)** | `405.5 KB` (+ `2.36 MB` base ONNX) | **`1.77 ms` / 80 ms frame** (`~0.11%` total CPU) | Speaker-independent neural KWS bundled offline in installer |
| **Personal Voice Match** | `~1 KB` in SQLite | **`< 2 ms` CPU** | Pure NumPy 41-dim MFCC + spectral embedding, zero PyTorch |
| **Fast OS / Media Intents** | Built-in | **`< 5 ms`** | Bypasses LLM completely (EN / HI / MR / TE) |
| **Speech-to-Text (`Whisper base`)** | `~141 MB` (optional download) | **`~984 ms` CPU `int8`** | P-core thread cap (6 threads on 6P+8E CPUs) |
| **Local Offline TTS (`Piper ONNX`)** | `60–121 MB` / voice | **`~88 ms` warm** | Zero network lag, gapless 24 kHz ring-buffer playback |
| **Optional Cloud TTS (`Edge-TTS`)** | Network | `1.3–13.3 s` | Hard `2.8 s` timeout + `5 min` circuit breaker |
| **Local LLM (`Ollama llama3.2:3b`)** | `2.0 GB` (GPU VRAM) | `keep_alive: 30m` | Auto-scales to `1b` on `< 12 GB` RAM laptops |
| **Desktop Host (`voice-agent-desktop.exe`)** | `~43 MB` RAM | Instant launch | Tauri v2 + native Win32 atomic `SetWindowPos` island bloom |
| **API & Test Surface** | `57` REST/WS routes | **`84 passed` (`pytest`)** | `9/9` Next.js static routes, `0` CUDA/PyTorch DLLs in sidecar |

---

## Offline Multilingual Voice Matrix (`rhasspy/piper-voices`)

All 9 packs support **resumable HTTP `Range` downloads** (`.part` files + pause/resume + live MB/s speed) in **Settings → Offline Mode Downloads**:

| Language | Voice Pack ID | Gender / Tier | Size |
| --- | --- | --- | --- |
| **English** | `en_US-ryan-medium` | Male · Fast (Default) | `60.3 MB` |
| **English** | `en_US-ryan-high` | Male · HD Natural | `120.8 MB` |
| **English** | `en_US-lessac-high` | Female · HD Natural | `113.9 MB` |
| **Hindi (हिन्दी)** | `hi_IN-rohan-medium` | Male · Fast | `63.2 MB` |
| **Hindi (हिन्दी)** | `hi_IN-priyamvada-medium` | Female · Fast | `63.5 MB` |
| **Marathi (मराठी)** | `mr_IN-google-medium` | Multi-speaker · HD | `76.8 MB` |
| **Telugu (తెలుగు)** | `te_IN-venkatesh-medium` | Male · Fast | `63.5 MB` |
| **Telugu (తెలుగు)** | `te_IN-padmavathi-medium` | Female · Fast | `60.6 MB` |
| **Telugu (తెలుగు)** | `te_IN-google-medium` | Multi-speaker · HD | `76.8 MB` |

---

## Registered Tools Matrix (46 Tools · 11 Categories)

Every tool runs through `ToolRegistry` with per-category risk tiers (`auto`, `ask`, `disabled`) and SQLite audit logging (sensitive arguments automatically redacted):

| Category | Default Policy | Tools |
| --- | --- | --- |
| **Apps & Comms** (`apps`) | `auto` | `open_app`, `get_system_status`, `phone_call`, `phone_sms`, `open_phone_link`, `whatsapp_message`, `whatsapp_call` |
| **Volume & Media** (`volume_media`) | `auto` | `set_volume`, `adjust_volume`, `get_volume`, `set_mute`, `set_app_volume`, `media_control`, `list_media_sessions` |
| **Web & YouTube** (`web`) | `auto` | `play_youtube` *(direct top-video autoplay)*, `open_url`, `web_search`, `fetch_webpage` |
| **Windows & Display** (`windows`) | `auto` | `list_open_windows`, `manage_window`, `set_brightness`, `adjust_brightness`, `virtual_desktop`, `open_system_setting` |
| **Memory, Notes, Todos & Reminders** (`assistant`) | `auto` | `remember_fact`, `recall_facts`, `save_note`, `list_notes`, `set_reminder`, `list_reminders`, `delete_reminder`, `add_todo`, `list_todos`, `complete_todo` |
| **Clipboard** (`clipboard`) | `auto` *(local privacy gate)* | `read_clipboard`, `write_clipboard` |
| **Developer Workflows** (`dev`) | `auto` | `open_project`, `git_status` |
| **Files & Downloads** (`files`) | `ask` | `find_files`, `list_recent_downloads`, `read_text_file`, `organize_downloads` |
| **PowerShell & Processes** (`powershell`) | `ask` | `run_powershell`, `kill_process` |
| **Screen Vision** (`screen_vision`) | `ask` | `capture_screen` *(on-demand only → Clipboard)* |
| **System Power** (`system_power`) | `ask` | `system_power` *(lock, sleep, restart, shutdown)* |

---

## Key Features

- **Dynamic Island Floating HUD:**
  - Native Win32 atomic `SetWindowPos` resize/reposition blooms symmetrically from **top-center** with zero top-left jump and a crisp 60 fps spring.
  - Strict single-view layering guarantees zero overlap across **media**, **voice states**, **setup lock**, and **notifications**.
  - **All Notifications (Zero Setup):** Reads new Windows, Android/iPhone Phone Link, WhatsApp, and app toasts locally via read-only `wpndatabase.db` (resolving `{Name}` / `{CallLabel}` template bindings) in a sleek button-free Apple capsule (`15 s` calls · `6 s` messages · `4.5 s` alerts; click to dismiss).
  - **Universal Now Playing (`1/N` switcher):** Simultaneous control across VLC, Spotify, YouTube, Netflix, Prime Video, Twitch, and embedded HTML5 iframes via **Mama Media Bridge v1.2.0** + `pycaw` per-app volume slider and mute toggle.
  - **Clean 5-Button Quick Tab:** `Talk`, `Shot`, `Vol −`, `Vol +`, `Desk` synced with Windows master volume + `Ctrl+Shift+Drag` repositioning.
- **First-Run Setup Verification Gate:** Dynamic Island displays an amber **`Setup required`** lock and blocks voice/command execution until AI + voice readiness are verified in `/onboarding/`.
- **Guided Offline Voice Match:** Optional **"Hey Google"-style** 3-phrase enrollment with auto-listen VAD capture, live mic-reactive orb ring, neutral wake-word-free prompts, hard wake suppression during recording, and `Relaxed / Balanced / Strict` sensitivity.
- **Direct YouTube Playback & WhatsApp Desktop:** *"play `<song>` on YouTube on Chrome"* jumps straight into `watch?v=<id>&autoplay=1`; *"send hi to `<contact>` on WhatsApp"* and *"call `<contact>` on WhatsApp"* drive WhatsApp Desktop safely after foreground window verification.
- **Tools & Analytics Dashboard:** Collapsible, searchable, status-filterable, sortable Execution History; permanent SQLite analytics archive with latency waterfalls, routing split, hardware load, API usage, and clear-database confirmation modal.

---

## Tech Stack & Platform Matrix

| Layer | Stack |
| --- | --- |
| **Desktop Shell** | Tauri v2 (Rust), dual window (`main` + frameless always-on-top `island`), single-instance lock, system tray, autostart `--hidden`, Win32 `SetWindowPos` |
| **Frontend UI** | Next.js 15 static export, TypeScript, Tailwind CSS, Framer Motion, Lucide Icons, Recharts |
| **Backend Sidecar** | Python 3.12, FastAPI, Uvicorn, WebSockets, SQLite (WAL), PyInstaller `--onedir` (CPU-only, `403 MB` unpacked / `~95 MB` installer) |
| **Speech & ML** | `openwakeword` (`mama.onnx`), `faster-whisper` (`ctranslate2` int8), `pysilero-vad`, `piper-tts` (ONNX), optional `edge-tts`, pure-NumPy Voice Match |
| **Windows Integration** | `pycaw`, `comtypes`, `winrt-Windows.Media.Control`, `pywin32`, `screen-brightness-control`, `mss`, `pyperclip`, `keyring` (`WinVaultKeyring`), read-only `wpndatabase.db` |
| **Browser Bridge** | Chrome/Edge/Brave Manifest V3 extension (`<all_urls>`, `all_frames: true`, `scripting`) |

| Platform / Arch | Status | Notes |
| --- | --- | --- |
| **Windows 10/11 `x64`** | **Production Ready (`v0.3.8`)** | Signed auto-updating NSIS installer + bundled `mama.onnx` + MV3 extension |
| **Windows 11 `ARM64`** | **Planned** | Requires native `windows-11-arm` CI runner for Python C/ONNX wheels |
| **Linux (`x64`)** | **Roadmap** | Core API/UI portable; OS layer needs `playerctl`, `pactl`, `libsecret`, `xdotool` |

---

## Project Layout

```text
desktop-voice-agent/
├── backend/
│   ├── audio/          # WASAPI listener, Whisper STT, Piper/Edge speaker, mama.onnx wakeword, voice_match, chime
│   ├── memory/         # SQLite WAL store, analytics, lightweight offline RAG
│   ├── models/         # Bundled universal ONNX wake-word files (~2.8 MB: mama, melspectrogram, embedding_model)
│   ├── router/         # Local-first Ollama/Gemini router + 429 circuit breakers
│   ├── system/         # Hardware/GPU detector, WinVault secrets, media_session, browser_bridge, phone_link, phone_watcher, whatsapp, bootstrap
│   ├── tools/          # 46 registered tools + multilingual fast intents
│   ├── tests/          # 84 pytest unit & integration tests
│   ├── main.py         # FastAPI REST + /ws/voice + /ws/browser-media hub
│   └── sidecar_entry.py
├── frontend/
│   ├── src/app/        # /, /island, /analytics, /tools, /settings, /onboarding
│   ├── src/components/ # DynamicIsland, VoiceMatchCard, OfflineModelsPanel, UpdateBanner, UpdateProvider, AppShell
│   ├── src/hooks/      # useVoiceWS, useSettings, types
│   └── src-tauri/      # Tauri v2 Rust host, NSIS hooks.nsh, updater config
├── browser-extension/  # Mama Media Bridge v1.2.0 (MV3)
├── scripts/            # setup-env.ps1, build-sidecar.ps1, dev-win.ps1, train_mama_wakeword.ipynb
└── .github/workflows/  # CI test, PyInstaller build, NSIS installer & auto-update release pipeline
```

---

## Build From Source (Windows x64)

```powershell
# 1. Backend isolated CPU-only venv
.\scripts\setup-env.ps1 -Profile full

# 2. Frontend dependencies
cd frontend
npm install

# 3. Run tests & type-check
cd ..
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q
cd frontend
npx tsc --noEmit

# 4. Run dev mode (FastAPI + Next.js + Tauri Dynamic Island)
cd ..
.\scripts\dev-win.ps1

# 5. Build CPU-only PyInstaller sidecar + NSIS installer
.\scripts\build-sidecar.ps1
cd frontend
npx tauri build
```

Output installer: `frontend/src-tauri/target/release/bundle/nsis/Mama Voice Assistant_0.3.8_x64-setup.exe`.

### Retraining `mama.onnx` (Optional)
Open [scripts/train_mama_wakeword.ipynb](scripts/train_mama_wakeword.ipynb) in Google Colab (**T4 GPU → Run all**), download `mama.onnx`, and drop it into `backend/models/mama.onnx`. It is speaker-independent (works for all voices across every install).

---

## Automatic Updates, Code Signing & Security

- **Auto-updates (Tauri v2):** Installed apps check GitHub Releases `latest.json` on launch and every 6 hours, showing a pulsing navbar badge + one-click **Update & Restart** verified with a free ed25519 key (`TAURI_SIGNING_PRIVATE_KEY` in GitHub Secrets).
- **NSIS update & uninstall safety:** `hooks.nsh` terminates `voice-agent-backend.exe` and `voice-agent-desktop.exe` before upgrading (preventing locked DLL errors) and wipes `config.sqlite*` on uninstall so clean installs start fresh.
- **Privacy:** API keys live strictly in **Windows Credential Manager (`WinVaultKeyring`)**. Notifications, voice-match embeddings, and analytics stay 100% on your PC. See [PRIVACY.md](PRIVACY.md).
- **Windows SmartScreen / SignPath Foundation:** Until [SignPath Foundation](https://signpath.org/) onboarding completes, Windows may show *"Windows protected your PC"* — click **More info → Run anyway** and verify the `.sha256` checksum on GitHub Releases.

---

## Creator

Built by **Omkar Sunil Gangurde** — Final-year B.Tech Computer Science & Engineering student (Class of 2027, G H Raisoni University, Amravati).

- **GitHub:** [github.com/OmkarGangurde](https://github.com/OmkarGangurde)
- **LinkedIn:** [linkedin.com/in/omkar-gangurde-654744224](https://linkedin.com/in/omkar-gangurde-654744224)
- **Portfolio:** [data-alchemist-eight-gold.vercel.app](https://data-alchemist-eight-gold.vercel.app)

## License

MIT — free to explore, fork, and build upon.
