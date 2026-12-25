# System Architecture & Distribution Blueprint (v2)

## 1. High-Level Architecture (Portable Multi-Laptop Design)
This desktop app ships as a **single Tauri v2 Windows installer (NSIS `.exe` / WiX `.msi`)** with zero dependency on a browser tab, preinstalled Python, or preinstalled Node.js.

```text
+-----------------------------------------------------------------------+
|  Tauri v2 Rust Shell (WebView2, Single-Instance, Tray, Autostart)     |
|  ┌─────────────────────────────────┐  ┌────────────────────────────┐  |
|  │ Dynamic Island Overlay Window   │  │ Full Settings & Dashboard  │  |
|  │ (Frameless, Always-on-Top Pill) │  │ (Next.js out/ + Glass UI)  │  |
|  └────────────────┬────────────────┘  └─────────────┬──────────────┘  |
+-------------------|---------------------------------|-----------------+
                    └───────────────┬─────────────────┘
                       WebSocket ws://localhost:8000/ws/voice
                       + REST http://localhost:8000/api/*
                                    ▼
+-----------------------------------------------------------------------+
|  Python FastAPI Sidecar (Packaged with PyInstaller --onedir)          |
|  ├── Hardware Detector (psutil / nvidia-smi -> auto-tiers mode)       |
|  ├── Audio Engine (OpenWakeWord + Silero VAD + Faster-Whisper CPU)    |
|  ├── Hybrid LLM Router (Privacy Gate + 429 Circuit Breaker)           |
|  ├── Keyring Vault (Windows Credential Manager for API keys)          |
|  ├── Tool Executor (Pydantic-validated Windows OS + mss vision)       |
|  └── SQLite Store (Preferences, audit logs, short-term memory)        |
+-------------------┬─────────────────────────────────┬-----------------+
                    ▼                                 ▼
      [ Optional Local Ollama ]            [ User-Supplied Free APIs ]
      (Auto-detected on :11434)            (Groq -> Gemini -> OpenRouter)
```

---

## 2. Apple-Inspired UI/UX & Dynamic Island System

### A. Visual Design Language
- **Material:** Translucent OLED obsidian surfaces (`bg-zinc-950/75 backdrop-blur-2xl`), hairline borders (`border-white/10`), soft inner highlights, and subtle spring physics (`stiffness: 380, damping: 30`) via **Framer Motion**.
- **Typography:** Clean geometric sans-serif (`Inter` / SF Pro fallback stack) with tight display tracking and tabular numbers for live latency/VRAM stats.
- **Zero-Clutter Discipline:** Hide technical details inside expandable pills or dedicated Settings tabs; keep the active voice surface calm and glanceable.

### B. Dynamic Island Morphing States (Floating Overlay Window)
The compact pill sits centered near the top edge (or bottom-center, user-configurable) and smoothly morphs width, height, and border radius based on WebSocket state:

| State | Pill Dimensions (Approx.) | Visual & Animation Details |
| :--- | :--- | :--- |
| **`idle`** | Compact pill (`120 × 32 px`) or hidden in tray | Subtle ambient breathing dot; clicks expand Dashboard. |
| **`listening`** | Medium pill (`300 × 44 px`) | Left: glowing pulsing orb; Center: live partial transcript; Right: reactive audio waveform bars synced to mic RMS. |
| **`thinking`** | Medium pill (`280 × 44 px`) | Smooth iridescent gradient shimmer + active provider badge (`Local 4B` / `Groq` / `Gemini`). |
| **`tool_running`** | Expanded pill (`340 × 68 px`) | Displays compact tool badge (*"Opening VS Code…"*, *"Volume → 40%"*) + live elapsed ms counter. |
| **`awaiting_confirmation`** | Card morph (`380 × 124 px`) | Soft amber hairline border; shows exact action/PowerShell command + crisp **Approve (`Enter`)** and **Cancel (`Esc`)** buttons. |
| **`speaking`** | Medium-wide pill (`320 × 52 px`) | Animated harmonic waveform matching TTS playback; tap/speak triggers instant **barge-in**. |
| **`degraded` / `error`** | Compact alert pill (`320 × 48 px`) | Concise inline message (*"Groq 429 — Switched to Gemini"* or *"Ollama offline"*). |

### C. Full Dashboard & Management Routes (`/frontend/src/app/`)
1. **`/` — Live Session & Orb:** Large Apple-style ambient orb canvas, conversation feed, active hardware/model chip, and quick push-to-talk trigger.
2. **`/tools` — Capabilities & Audit Log:** Per-category toggles (Apps, Volume/Media, Files, PowerShell, On-Demand Screen Vision), risk tier selector (`Auto` / `Ask First` / `Disabled`), and searchable execution history.
3. **`/settings` — API Keys, Models & Customization:**
   - **API Key Vault:** Securely add, test-ping, mask, and delete **Groq**, **Gemini**, **OpenRouter**, or custom OpenAI-compatible `BASE_URL` keys (stored in Windows Credential Manager via `keyring`).
   - **Routing & Privacy:** Auto-detected hardware profile, mode switch (`Auto Hybrid`, `Force Local Only`, `Cloud First`), and automatic 429 fallback order.
   - **Personalization:** Dynamic Island position (`Top Center` / `Bottom Center` / `Tray Only`), theme tint, animation intensity (Reduced Motion support), global hotkey (`Ctrl+Space`), wake word toggle, TTS engine/voice/speed selector, and **Launch at Windows Startup** toggle.
4. **`/onboarding` — First-Run Setup Wizard:** Runs once on a new laptop—detects RAM/GPU/Ollama, tests the default microphone, and lets the user paste their free API keys or continue offline.

---

## 3. Windows Distribution & Multi-Laptop Matrix

| Laptop Tier | RAM / GPU | Auto-Selected Default Mode | Audio Pipeline |
| :--- | :--- | :--- | :--- |
| **Budget / Office (x64)** | 8 GB RAM, iGPU | **Cloud-First** (tiny 1B–3B local fallback) | CPU `int8` (`base.en`) |
| **Modern Ultrabook (x64)** | 16 GB RAM, Intel/AMD iGPU | **Hybrid** (Cloud preferred, 3B–4B local optional) | CPU `int8` (`base.en`) |
| **Gaming / Creator (x64)** | 16+ GB RAM, NVIDIA 4 GB+ VRAM | **Full Hybrid** (`phi4-mini` / `qwen3:4b` on GPU) | CPU `int8` (`base.en`) |
| **Snapdragon (ARM64)** | Win 11 ARM64 | Separate `aarch64-pc-windows-msvc` build | CPU (verify wheels) |

### Packaging Strategy
- **Frontend + Shell:** `tauri build` -> NSIS (`-setup.exe`) with WebView2 `downloadBootstrapper` (or `offlineInstaller` for offline sharing).
- **Backend Sidecar:** **PyInstaller `--onedir`** with CPU-only `onnxruntime` and `ctranslate2` (avoids `--onefile` startup lag and missing CUDA DLL crashes).
- **Ollama Handling:** Treated as **optional**. If `localhost:11434` is unreachable, the app starts cleanly in Cloud-First mode and shows a one-click install link in `/onboarding` and `/settings`.
- **Startup Flow:** Tauri registers `tauri-plugin-autostart` (`--hidden`), waits cleanly for audio devices to settle on login, spawns the windowless Python sidecar, and cleans up the child PID on *"Exit Completely"*.

---

## 4. Updated Repository Structure

```text
voice-agent-desktop/
├── AGENTS.md
├── ARCHITECTURE.md
├── docs/plans/
├── scripts/
│   ├── dev-win.ps1              # Starts FastAPI + Tauri dev cleanly
│   └── build-sidecar.ps1        # Builds PyInstaller --onedir bundle
├── backend/
│   ├── main.py                  # FastAPI + /ws/voice + /api/* REST routes
│   ├── config.py                # Pydantic settings + SQLite paths (%LOCALAPPDATA%)
│   ├── system/
│   │   ├── hardware.py          # Detects RAM, CPU AVX2, GPU VRAM, Ollama status
│   │   └── secrets.py           # Windows Credential Manager (keyring) wrapper
│   ├── audio/
│   │   ├── listener.py          # OpenWakeWord + Silero VAD + Faster-Whisper CPU
│   │   └── speaker.py           # Kokoro-82M / Piper / Edge-TTS with barge-in
│   ├── router/
│   │   └── llm_router.py        # Privacy gate + 429 circuit breaker
│   ├── tools/
│   │   ├── registry.py          # Pydantic schemas & risk-tier dispatcher
│   │   ├── windows_os.py        # pycaw, psutil, subprocess, window mgmt
│   │   └── screen_vision.py     # On-demand mss screenshot capture
│   └── memory/store.py          # SQLite preferences & audit logs
└── frontend/
    ├── next.config.mjs          # output: 'export', images: { unoptimized: true }
    ├── src/
    │   ├── app/
    │   │   ├── layout.tsx       # Glassmorphic Apple-style dark theme
    │   │   ├── page.tsx         # Live session & reactive orb
    │   │   ├── island/page.tsx  # Dedicated frameless Dynamic Island overlay
    │   │   ├── tools/page.tsx   # Capabilities, risk tiers & audit log
    │   │   ├── settings/page.tsx# API Key Vault, models & customizations
    │   │   └── onboarding/page.tsx # First-run hardware & mic wizard
    │   ├── components/
    │   │   ├── DynamicIsland.tsx # Framer Motion morphing pill component
    │   │   ├── GlassCard.tsx    # Reusable translucent Apple-style card
    │   │   └── AudioWaveform.tsx# Live RMS waveform bars
    │   └── hooks/
    │       ├── useVoiceWS.ts    # WebSocket state machine + auto-reconnect
    │       └── useSettings.ts   # Syncs preferences & masked API keys
    └── src-tauri/
        ├── tauri.conf.json      # Dual window (main + island), tray, NSIS bundle
        └── src/main.rs          # Autostart, single-instance, sidecar lifecycle
```

---

## 5. REST & WebSocket Contract Extensions
- **REST Endpoints (`/api/*`):**
  - `GET /api/system/hardware` — Returns detected RAM, GPU VRAM, recommended tier, and Ollama reachability.
  - `GET /api/keys` — Returns configured providers with **masked** key previews only (e.g., `configured: true, preview: "gsk_...9a1f"`).
  - `POST /api/keys` / `DELETE /api/keys/{provider}` — Writes/removes keys inside Windows Credential Manager (`keyring`).
  - `POST /api/keys/{provider}/test` — Sends a minimal ping to verify key validity and returns latency + rate-limit headers.
  - `GET /api/settings` / `PATCH /api/settings` — Persists Dynamic Island position, voice/speed, privacy mode, wake word, hotkey, and startup preference.