# Master Plan v2 — Portable Astra-Style Windows Voice & Computer-Use Assistant

**Workspace:** `c:\work\assistant`
**Target Platform:** Windows 10 (1803+) / Windows 11 (x64); future ARM64 (`aarch64-pc-windows-msvc`) build lane
**Distribution:** Single Tauri v2 installer (NSIS `.exe` / WiX `.msi`) + PyInstaller `--onedir` CPU-safe Python sidecar
**Date:** 2026-12-23

---

## 1. Environment Audit Summary (Dev Machine)

| Component | Status | Detail |
| :--- | :--- | :--- |
| **OS** | OK | Windows 11 Home Single Language (`10.0.26300`, 64-bit) |
| **CPU** | OK | 12th Gen Intel Core i7-12700H (14 cores / 20 threads) |
| **RAM** | OK | 15.69 GB |
| **GPU / VRAM** | OK | NVIDIA GeForce RTX 3050 Ti Laptop GPU — `4096 MiB` total / `3962 MiB` free (driver `596.08`) |
| **WebView2 Runtime** | OK | `159.0.4402.72` (installed system-wide) |
| **Git** | OK | `2.51.0.windows.1` |
| **Node.js / npm** | OK | `v24.8.0` / `npm 11.6.0` (`pnpm` also installed) |
| **Python** | **WARN** | `3.14.0` only (`C:\Users\omkar\AppData\Local\Programs\Python\Python314\python.exe`). **Recommend Python `3.12` or `3.13` for `.venv`** (see below). |
| **Rust / Cargo** | **MISSING** | Not installed (required for Slice E Tauri v2 build) |
| **MSVC C++ Build Tools** | **MISSING** | Not detected (required by Rust/Tauri on Windows) |
| **Ollama** | **OFFLINE** | Not installed; `http://localhost:11434` unreachable (expected optional dependency) |
| **Audio Devices** | OK | Intel SST Digital Microphones, USB Audio, Bluetooth Audio, Realtek Audio, Camo, NVIDIA HD Audio |

### Critical Dependency Compatibility Findings

1. **Python Version Sweet Spot (`>=3.12,<3.14`):**
   - `kokoro-onnx==0.6.1` enforces `requires_python: <3.14,>=3.10` (incompatible with Python 3.14).
   - Latest `numpy==2.5.5`, `scipy==1.18.1`, and `scikit-learn==1.10.0` enforce `requires_python: >=3.12`.
   - Therefore, **Python 3.12 (preferred) or 3.13** is the single version where all core and optional packages install from prebuilt `win_amd64` wheels with zero compilation.
2. **PyTorch Avoidance (`silero-vad` trap):**
   - PyPI `silero-vad==6.3` unconditionally pulls `torch>=1.12.0` (~2+ GB), violating our slim portable CPU-only sidecar target.
   - **Decision:** Use **`pysilero-vad==3.4.1`** (zero runtime dependencies, `cp39-abi3-win_amd64` wheel) or load `silero_vad.onnx` directly via CPU `onnxruntime`.
3. **CPU-Only ONNX / Whisper Portability:**
   - `faster-whisper==1.2.1` + `ctranslate2==4.9.4` + `onnxruntime==1.32.0` ship prebuilt `win_amd64` CPU wheels with no CUDA requirement, preventing missing-DLL crashes on Intel/AMD iGPU laptops.
   - `openwakeword==0.6.0` skips `tflite-runtime` on Windows and runs on CPU `onnxruntime` (note: pulls `scipy` and `scikit-learn`; monitor PyInstaller bundle size).
   - `piper-tts==1.9.2` (`cp39-abi3`, zero PyTorch) works across Python 3.9–3.14 as an alternative offline CPU TTS engine alongside `kokoro-onnx` (Python 3.10–3.13) and `edge-tts==7.4.2` (online fallback).
4. **Tauri Plugin Note:**
   - `@tauri-apps/plugin-single-instance` does not exist on npm (`404`); single-instance lock is a **Rust-crate-only** plugin (`tauri-plugin-single-instance` in `src-tauri/Cargo.toml`).

### Verified Windows Package Baseline

| Layer | Package | Verified Version | Wheel / Compatibility Notes |
| :--- | :--- | :--- | :--- |
| Backend API | `fastapi` | `0.168.4` | `py3-none-any`, Python >=3.11 |
| Backend API | `uvicorn` | `0.58.0` | `py3-none-any`, Python >=3.11 |
| Backend API | `websockets` | `17.4` | `win_amd64`, Python >=3.11 |
| Backend Core | `pydantic` / `pydantic-settings` | `2.14.4` / `2.16.4` | Python >=3.11 |
| Backend Core | `httpx` | `0.29.0` | Async provider calls & `/test` ping |
| Security | `keyring` | `25.7.0` | Windows Credential Manager backend |
| System / OS | `psutil` | `7.2.2` | `win_amd64` |
| System / OS | `pycaw` / `comtypes` | `20260927` / `1.5.0` | Windows Core Audio volume/mute |
| System / OS | `mss` | `10.2.0` | On-demand screen capture |
| System / OS | `pyautogui` / `pygetwindow` | `0.9.54` / `0.0.9` | Optional UI automation (risk-gated) |
| Audio | `sounddevice` / `soundfile` | `0.5.6` / `0.14.0` | Dynamic default mic selection (no fixed index) |
| Audio | `faster-whisper` / `ctranslate2` | `1.2.1` / `4.9.4` | CPU `int8` (`base.en`), no CUDA required |
| Audio | `onnxruntime` | `1.32.0` | CPU-only build (never `onnxruntime-gpu`) |
| Audio | `pysilero-vad` | `3.4.1` | Zero-dep `cp39-abi3-win_amd64` (replaces `torch`-heavy `silero-vad`) |
| Audio | `openwakeword` | `0.6.0` | Windows uses `onnxruntime` (no `tflite-runtime`) |
| TTS | `edge-tts` | `7.4.2` | Online neural TTS fallback |
| TTS (Offline) | `piper-tts` / `kokoro-onnx` | `1.9.2` / `0.6.1` | `piper-tts` works on 3.9–3.14; `kokoro-onnx` requires `<3.14` |
| Packaging / Test | `pyinstaller` / `pytest` | `6.22.3` / `9.2.0` | `--onedir` sidecar bundling & unit tests |
| Frontend | `next` / `react` / `react-dom` | `16.5.3` / `19.3.1` | Static export (`output: 'export'`) |
| Frontend | `framer-motion` / `lucide-react` | `15.0.3` / `1.96.0` | Dynamic Island spring physics & icons |
| Frontend | `tailwindcss` | `4.3.5` | Glassmorphism styling |
| Desktop Shell | `@tauri-apps/cli` / `@tauri-apps/api` | `2.13.1` / `2.13.0` | Tauri v2 CLI & JS API |
| Desktop Shell | `@tauri-apps/plugin-autostart` | `2.7.0` | Boot launch (`--hidden`) |
| Desktop Shell | `@tauri-apps/plugin-global-shortcut` | `2.4.1` | `Ctrl+Space` push-to-talk |
| Desktop Shell | `@tauri-apps/plugin-shell` | `2.6.0` | Optional shell/sidecar bridge |

---

## 2. Architectural Principles, Low-Latency Budget & Guardrails

### End-to-End Voice Latency Budget (Target: `< 1.2s` TTFA Cloud / `< 1.8s` Local)
| Pipeline Stage | Target | Modern Practice Applied |
| :--- | :--- | :--- |
| **Speech Endpointing (VAD)** | `300–550 ms` | `pysilero-vad` ONNX CPU + `250 ms` ring-buffer pre-roll (never clips first consonant) + adaptive hangover |
| **STT (CPU `int8`)** | `150–350 ms` | `faster-whisper` (`base.en`, `beam_size=1` fast path, `avg_logprob` retry to `beam_size=3`), P-core-friendly `cpu_threads` cap (avoids E-core stragglers on hybrid Intel CPUs), `vad_filter=False` (already VAD-trimmed), domain `initial_prompt` for app/tool accuracy |
| **LLM First Token (TTFT)** | `150–450 ms` (Groq/cloud) / `300–700 ms` (local GPU) | Persistent `httpx.AsyncClient` HTTP/2 keep-alive pool (eliminates cold TLS handshakes), pre-warmed connections, streaming SSE, minimal system prompt + compact tool schemas |
| **TTS First Audio Chunk** | `150–300 ms` | Clause/sentence-boundary streaming (`. ? ! ; :`) so chunk 1 plays while LLM streams chunk 2 |
| **Barge-In Interrupt** | `< 80 ms` | Shared `asyncio.Event` / abort flag clears playback buffer immediately |
| **Hot-Path Overhead** | `< 2 ms` | In-memory TTL cache for hardware probe, invalidated read cache for `keyring` secrets & SQLite preferences (`WAL` + `synchronous=NORMAL` + `mmap_size`) |

- **Offline TTS Recommendation (for Latency vs Quality):**
  - Default online fallback: **`edge-tts`** (zero local CPU load, natural neural voices, streaming chunks).
  - Recommended ultra-fast offline CPU default: **`piper-tts`** (ONNX CPU, ~50–120 ms TTFB on laptops, works on Python 3.9–3.14).
  - Optional studio-quality offline CPU voice: **`kokoro-onnx`** (requires Python `<3.14`, slightly higher CPU latency than Piper).

- **Portable Multi-Laptop First:** No hardcoded user paths (`%LOCALAPPDATA%\VoiceAgentDesktop\` for SQLite, logs, and cached models) and no hardcoded microphone indices (resolve default input device dynamically and allow user override in `/settings`).
- **Strict CPU Audio Rule:** OpenWakeWord, Silero VAD, and Faster-Whisper (`base.en`, `int8`) run strictly on CPU (`onnxruntime` / `ctranslate2`). All GPU VRAM is reserved exclusively for optional local Ollama.
- **Secret Isolation:** API keys never touch frontend `localStorage`, `.env` bundles, or SQLite. They pass through `POST /api/keys` into Windows Credential Manager (`keyring`). API responses return masked previews only (`gsk_...9a1f`).
- **Privacy Gate & HITL:** Sensitive commands (local files, clipboard, credentials, private window titles) route to local Ollama when configured/available (or prompt the user if `Force Local Only` is active and Ollama is offline). Destructive tools (`delete_file`, `run_powershell`, `kill_process`, `system_power`) emit `confirm_request` and morph the Dynamic Island into an **Approve / Cancel** card before execution.
- **Graceful Degradation:** Missing Ollama, missing API keys, missing mic, or HTTP `429` rate limits never crash the app—surface compact inline status in the Dynamic Island and Dashboard.

---

## 3. Vertical-Slice Roadmap

### Phase 0 — Environment Audit & Repository Scaffold *(Current)*
- [x] Audit local toolchain, hardware tier, and Windows wheel compatibility.
- [x] Author `docs/plans/master_plan_v2.md`.
- [x] Create clean repository skeleton (`backend/`, `frontend/`, `docs/plans/`, `scripts/`), `.gitignore`, `backend/requirements.txt`, and working initial `backend/system/hardware.py`.
- [ ] **Pause for user approval** before installing Python 3.12/3.13 venv packages or Rust/Build Tools.

---

### Slice A — Hardware Auto-Detector, API Key Vault & SQLite Preferences
**Goal:** Establish portable configuration, OS-level secret storage, and hardware-aware tiering with full unit tests before adding audio or UI.

- **Files:**
  - `backend/config.py` — `pydantic-settings` config resolving `%LOCALAPPDATA%\VoiceAgentDesktop\` (`config.sqlite`, `logs/`, `models/`, `tmp_audio/`).
  - `backend/system/hardware.py` — Finalize `psutil` + `nvidia-smi` + CPU AVX2 detection + async/sync Ollama probe (`GET http://localhost:11434/api/tags`, 1.5 s timeout). Auto-tier matrix:
    - `< 10 GB RAM`, iGPU -> `cloud_first` (1B–3B local fallback)
    - `>= 10 GB RAM`, iGPU -> `hybrid` (cloud preferred, 3B–4B local optional)
    - `>= 14 GB RAM` & NVIDIA `>= 4 GB VRAM` -> `local_heavy` / `hybrid` (`phi4-mini` / `qwen3:4b` when Ollama is live; effective mode degrades cleanly to `cloud_first` if Ollama is offline).
  - `backend/system/secrets.py` — `keyring` wrapper under service name `VoiceAgentDesktop`:
    - Supported providers: `groq`, `gemini`, `openrouter`, `custom_openai` (key + optional `base_url` + model override).
    - Methods: `set_key`, `get_key`, `delete_key`, `list_masked_keys`, `mask_key(raw)`.
    - Never log raw key values; guarantee `list_masked_keys` returns `{provider, configured, preview, base_url?}`.
  - `backend/memory/store.py` — SQLite schema (WAL mode, parameterized queries, schema version table):
    - `preferences` (key-value JSON: `routing_mode`, `fallback_order`, `island_position`, `theme_tint`, `reduced_motion`, `hotkey`, `wake_word_enabled`, `tts_engine`, `tts_voice`, `tts_speed`, `launch_at_startup`, `input_device_name`, `onboarding_completed`).
    - `tool_policies` (`category`, `risk_tier`: `auto` | `ask` | `disabled`).
    - `audit_logs` (`id`, `ts`, `tool_name`, `risk_tier`, `args_redacted`, `status`, `duration_ms`, `provider`).
    - `session_messages` (bounded short-term conversation memory).
- **Verification Gate:**
  - `pytest backend/tests/test_hardware.py test_secrets.py test_store.py` passes (using mocked `keyring` & temp SQLite path; plus one live Windows Credential Manager smoke test that cleans up after itself).

---

### Slice B — CPU-Safe Voice Loop & Hybrid LLM Router (429 Circuit Breaker)
**Goal:** Achieve a responsive, interruptible, CPU-safe audio pipeline paired with a resilient multi-provider LLM router and risk-gated tool contract stubs.

- **Files:**
  - `backend/audio/listener.py` — Modular capture & STT pipeline on CPU:
    - Dynamic mic capture (`sounddevice`, 16 kHz mono float32) with live RMS level emitter (for waveform bars) and automatic device re-enumeration on unplug/sleep-wake.
    - Wake word stage (`openwakeword`, optional/toggleable; bypassed in push-to-talk mode).
    - Speech endpointing (`pysilero-vad` ONNX CPU, zero PyTorch) with configurable silence hangover & pre-roll buffer.
    - Transcription (`faster-whisper` `base.en`, `compute_type="int8"`, `device="cpu"`). Lazy-loads model on first use and caches inside `%LOCALAPPDATA%\VoiceAgentDesktop\models\`.
    - Push-to-talk start/stop API and barge-in signal callback when user speech energy exceeds threshold during TTS playback.
  - `backend/audio/speaker.py` — Interruptible TTS playback:
    - Engine abstraction: `edge-tts` (default online fallback), `piper-tts` (offline CPU, Python 3.9–3.14), `kokoro-onnx` (optional offline CPU, Python `<3.14`).
    - Sentence-chunked streaming playback with instant `cancel()` (< 100 ms stop) for barge-in.
    - Writes any temp audio strictly inside `%LOCALAPPDATA%\VoiceAgentDesktop\tmp_audio\` with guaranteed cleanup.
  - `backend/router/llm_router.py` — Hybrid router & resilience layer:
    - Privacy gate classifier: inspects intent/tool tags (files, clipboard, passwords, private window titles) -> routes strictly to local Ollama or refuses with explicit user prompt if `Force Local Only` is active and Ollama is absent.
    - Ordered provider chain: user-configured `fallback_order` (default: `ollama` when local-preferred -> `groq` -> `gemini` -> `openrouter` -> `custom_openai`).
    - **HTTP 429 Circuit Breaker:** per-provider state (`closed` / `open` / `half_open`), honors `Retry-After` header (fallback exponential cooldown 30 s -> 120 s -> 300 s), emits `degraded` state events (e.g., `"Groq 429 — Switched to Gemini"`).
    - Streaming token output + structured tool-call extraction (Pydantic-validated).
  - `backend/tools/registry.py` — Core tool definitions, risk tiers (`auto` / `ask` / `disabled`), confirmation token handshake (`confirm_request` -> `confirm_response`), and initial safe stubs (`windows_os.py` & `screen_vision.py` wired cleanly for Slice B/C integration).
- **Verification Gate:**
  - CLI loop smoke test (text mode & mic-to-STT-to-TTS mode).
  - Unit tests simulating HTTP `429` + `Retry-After`, provider fallback order, privacy gate enforcement when Ollama is offline, and TTS barge-in cancellation.

---

### Slice C — FastAPI REST API & `/ws/voice` Realtime Protocol
**Goal:** Expose clean, typed HTTP + WebSocket contracts connecting the Python sidecar to both Tauri windows (`main` and `island`).

- **Files:**
  - `backend/main.py` — FastAPI app bound to `127.0.0.1:8000` (configurable port via env/CLI arg `--port`), strict CORS allowlist (`http://localhost:3000`, `tauri://localhost`, `http://tauri.localhost`), clean lifespan startup/shutdown hooks.
  - **REST Endpoints (`/api/*`):**
    - `GET /api/health` — Sidecar liveness, version, active hardware tier, uptime.
    - `GET /api/system/hardware` — RAM, CPU/AVX2, GPU VRAM, recommended & effective tier, Ollama status/models, audio input devices.
    - `GET /api/keys` — Masked provider statuses (`configured`, `preview`, optional `base_url`).
    - `POST /api/keys` — Store/update key in `keyring`.
    - `DELETE /api/keys/{provider}` — Delete key from `keyring`.
    - `POST /api/keys/{provider}/test` — Minimal ping returning `{ok, latency_ms, rate_limit_remaining?, error?}`.
    - `GET /api/settings` / `PATCH /api/settings` — Read/update validated preferences in SQLite; broadcasts `settings_updated` to WS clients.
    - `GET /api/tools` / `PATCH /api/tools/{category}` — Tool policies & risk tiers.
    - `GET /api/audit` — Paginated, filterable execution history.
  - **WebSocket Endpoint (`ws://127.0.0.1:8000/ws/voice`):**
    - Supports **multiple simultaneous clients** (Dashboard window + Dynamic Island window stay strictly in sync via broadcaster hub).
    - Server -> Client events: `state_change` (`idle` | `listening` | `thinking` | `tool_running` | `awaiting_confirmation` | `speaking` | `degraded` | `error`), `audio_level` (`rms`, throttled ~20 Hz), `transcript_partial`, `transcript_final`, `assistant_delta`, `tool_status` (`name`, `label`, `elapsed_ms`), `confirm_request` (`id`, `tool`, `summary`, `command`), `provider_status`, `error`.
    - Client -> Server commands: `ptt_start`, `ptt_stop`, `barge_in`, `text_prompt`, `confirm_response` (`id`, `approved`), `set_mode`.
- **Verification Gate:**
  - `pytest backend/tests/test_api.py` covering all REST routes, masked-key guarantees, WS state transitions, multi-client broadcast sync, and confirmation approval/rejection flow.
  - Manual check against `http://127.0.0.1:8000/docs` and WS client script.

---

### Slice D — Next.js Static Export UI & Dynamic Island Overlay
**Goal:** Deliver an Apple-inspired translucent obsidian UI exported purely as static assets (`out/`), with zero SSR/Server Actions/secret leakage.

- **Configuration:**
  - `frontend/next.config.mjs`: `output: 'export'`, `images: { unoptimized: true }`, `trailingSlash: true` (clean static file resolution under Tauri custom protocol).
  - Strictly `'use client'` pages and hooks; runtime API base defaults to `http://127.0.0.1:8000` (overridable via URL query or Tauri runtime injection, never secrets).
- **Shared Design System & Hooks:**
  - `GlassCard.tsx` — `bg-zinc-950/75 backdrop-blur-2xl border border-white/10`, soft inner highlight, hairline borders.
  - `AudioWaveform.tsx` — Live RMS reactive bars (respects `prefers-reduced-motion` and app animation setting).
  - `DynamicIsland.tsx` — Framer Motion morphing pill (`stiffness: 380, damping: 30`) covering all 7 states from `ARCHITECTURE.md`: `idle`, `listening`, `thinking`, `tool_running`, `awaiting_confirmation` (`Enter` Approve / `Esc` Cancel), `speaking` (tap triggers barge-in), `degraded`/`error`.
  - `useVoiceWS.ts` — Resilient WebSocket client with exponential backoff auto-reconnect and state reducer.
  - `useSettings.ts` — Syncs `/api/settings`, `/api/keys` (masked), and `/api/system/hardware`.
- **Routes (`frontend/src/app/`):**
  - `/` — Live Session & Reactive Ambient Orb, conversation feed, active hardware/provider chip, push-to-talk trigger.
  - `/island` — Dedicated transparent, frameless overlay page hosting `DynamicIsland.tsx` (syncs click-through/resize events cleanly with Tauri window API).
  - `/tools` — Category toggles (Apps, Volume/Media, Files, PowerShell, On-Demand Screen Vision), risk tier selector (`Auto` / `Ask First` / `Disabled`), searchable audit log.
  - `/settings` — API Key Vault (add, test-ping with latency, mask, delete for Groq/Gemini/OpenRouter/Custom OpenAI-compatible), routing & privacy mode + fallback order, Dynamic Island placement (`Top Center` / `Bottom Center` / `Tray Only`), theme tint, reduced motion, global hotkey, wake word, TTS engine/voice/speed, input mic selector, launch-at-startup toggle, Ollama install guidance link.
  - `/onboarding` — First-run wizard: hardware/GPU/Ollama scan, default mic RMS test, optional API key entry or offline continuation.
- **Verification Gate:**
  - `npm run build` produces clean static `frontend/out/` with zero warnings/errors.
  - TypeScript (`npx tsc --noEmit`) passes cleanly.
  - Manual visual inspection of all 5 routes + all 7 Dynamic Island morph states against live FastAPI backend.

---

### Slice E — Tauri v2 Dual-Window Shell, Lifecycle & Windows Packaging
**Goal:** Ship a single portable Windows installer with zero user-installed Python/Node requirements.

- **Prerequisites (Install before Slice E):**
  - Rust toolchain (`rustup` MSVC stable target) + VS C++ Build Tools.
- **Files:**
  - `frontend/src-tauri/tauri.conf.json`:
    - Dual windows: `main` (dashboard, standard decorated/titlebar-overlay window) and `island` (frameless, transparent, `alwaysOnTop: true`, `skipTaskbar: true`, positioned dynamically Top/Bottom Center based on primary monitor work area).
    - NSIS bundler config (`webviewInstallMode: downloadBootstrapper`, optional offline variant).
    - `externalBin` / bundled resource pointing to PyInstaller `--onedir` sidecar directory.
  - `frontend/src-tauri/src/main.rs`:
    - `tauri-plugin-single-instance` — focuses existing dashboard if launched twice.
    - `tauri-plugin-autostart` — launches with `--hidden` flag on Windows login (waits cleanly for audio device readiness).
    - `tauri-plugin-global-shortcut` — registers `Ctrl+Space` (configurable) to trigger push-to-talk over WS / event bridge.
    - System tray menu (`Open Dashboard`, `Toggle Island`, `Mute / Pause Mic`, `Exit Completely`).
    - **Sidecar lifecycle manager:** spawns windowless Python sidecar (`CREATE_NO_WINDOW`), polls `GET /api/health` before showing ready state, restarts on unexpected crash (bounded retries), and terminates child process tree cleanly on *"Exit Completely"*.
  - `scripts/build-sidecar.ps1` — Builds PyInstaller `--onedir` bundle (explicitly verifying NO `torch` / CUDA DLLs crept in, bundling `pysilero-vad` and `openwakeword` data files).
  - `scripts/dev-win.ps1` — One-command dev launcher for FastAPI sidecar + Next.js dev server / Tauri dev window.
- **Verification Gate:**
  - Verify `dist/voice-agent-backend/` boots standalone on a clean shell with `CREATE_NO_WINDOW` and responds to `/api/health`.
  - Verify `tauri build` outputs working NSIS `-setup.exe`.
  - Test install/uninstall, single-instance lock, autostart `--hidden`, dynamic island overlay on secondary monitor/DPI scaling, and clean child-PID teardown on exit.
  - Smoke-test on at least one non-NVIDIA Windows laptop (CPU-only iGPU path).

---

## 4. Key Risks & Mitigations

| Risk | Mitigation |
| :--- | :--- |
| Python 3.14 blocks `kokoro-onnx` & risks wheel lag | Pin backend `.venv` to **Python 3.12** (or 3.13); keep `piper-tts` as 3.9–3.14 offline TTS option. |
| `silero-vad` drags in ~2 GB PyTorch | Use `pysilero-vad` (zero-dep ONNX `cp39-abi3`) or raw `onnxruntime` CPU session. |
| PyInstaller `--onedir` size bloat from `scipy`/`sklearn` | Audit `dist/` size after Slice B; use `--exclude-module` for unused packages (`torch`, `matplotlib`, `tkinter`, `tests`). |
| Multi-DPI / taskbar overlap on Dynamic Island | Compute overlay position from Tauri `current_monitor().work_area()` in logical coordinates. |
| Orphaned Python sidecar holding port `8000` | Windows Job Object / explicit `taskkill /T /F` on Tauri exit + dynamic port fallback check. |
| Rate limits (429) on free cloud APIs | Per-provider circuit breaker with `Retry-After`, ordered fallback chain, and clear inline Dynamic Island badge. |
| Missing Rust / VS Build Tools blocks Slice E | Decouple Slices A–D completely so backend + Next.js UI can be built and verified before installing Rust/C++ tools. |

---

## 5. Immediate Next Step (After Approval)
1. Install Python `3.12` (e.g., via `winget` or `uv`) and create `c:\work\assistant\backend\.venv`.
2. Install lean Slice A dependencies first (`fastapi`, `uvicorn`, `pydantic-settings`, `keyring`, `psutil`, `httpx`, `pytest`) — defer heavy audio deps until Slice B.
3. Implement and test **Slice A** (`config.py`, finalized `hardware.py`, `secrets.py`, `store.py`).
