# Project Rules: Astra-Style Windows Voice & Computer-Use Agent (v2 — Portable + Dynamic Island)

## 1. Mission & Product Identity
Build a portable, low-latency Windows desktop voice & computer-use assistant inspired by **Project Astra / GPT Advanced Voice Mode** with **Apple-inspired UI/UX** (clean typography, translucent glassmorphism, fluid spring animations, and a morphing **Dynamic Island** floating HUD).

## 2. Target Hardware & Multi-Laptop Portability
- **Primary Dev Machine:** Dell G15 (12th Gen Intel Core i7, 16 GB RAM, RTX 3050 Ti **4 GB VRAM**).
- **Distribution Target:** Must run cleanly on other Windows 10 (1803+) and Windows 11 (x64) laptops, including non-NVIDIA ultrabooks and 8 GB RAM office laptops.
- **STRICT VRAM & CPU RULE:** Keep Wake Word, VAD, and Faster-Whisper (`int8`) on CPU using **CPU-only `onnxruntime` / `ctranslate2`** so builds never crash with missing CUDA DLLs on non-NVIDIA PCs. Reserve GPU VRAM exclusively for optional local Ollama.
- **Hardware Auto-Detection:** On startup, inspect RAM and GPU VRAM (`psutil` / `nvidia-smi`) to auto-select mode (`cloud_first`, `hybrid`, or `local_heavy`). Never hardcode user-specific paths (`C:\Users\<name>\...`) or fixed microphone indices.

## 3. Locked Tech Stack
- **Desktop Shell:** Tauri v2 (Rust) — frameless always-on-top **Dynamic Island** overlay window, full Dashboard window, system tray, global hotkey (`Ctrl+Space`), single-instance lock, and `tauri-plugin-autostart` (hidden on boot).
- **Frontend UI:** Next.js (Static Export: `output: 'export'`, `images: { unoptimized: true }`) + TypeScript + Tailwind CSS + **Framer Motion** (Apple-style spring physics) + Lucide Icons.
  - Strictly client-side (`'use client'`). NO Server Actions, Middleware, dynamic API routes, or `NEXT_PUBLIC_` secrets.
- **Backend & Orchestrator:** Python 3.11+ with **FastAPI** + **WebSockets** (`localhost:8000/ws/voice`), packaged for distribution via **PyInstaller `--onedir`** (never `--onefile`).
- **Audio Pipeline:** `OpenWakeWord` + `Silero VAD` + `Faster-Whisper` (`base.en`, `int8`) + `Kokoro-82M` / `Piper` (offline CPU TTS) & `Edge-TTS` (online fallback).
- **Hybrid LLM Router:**
  - Local (Optional/Private): **Ollama** (`phi4-mini` / `qwen3:4b` on 4 GB VRAM; 1B–3B on CPU-only).
  - Cloud APIs (User-supplied keys): **Groq** -> **Gemini 3.8 Flash Free** -> **OpenRouter `:free`** (HTTP `429` circuit breaker).
- **Secure Key Storage:** Python **`keyring`** (Windows Credential Manager). NEVER store API keys in frontend `localStorage` or bundled `.env` files.
- **Windows Automation:** `subprocess`, `pycaw`, `psutil`, `pyautogui`, `pygetwindow`, `mss` (on-demand screen vision).

## 4. Mandatory Agent Workflow (Research -> Plan -> Build -> Verify)
1. **Research & Audit:** Check installed tools, Windows compatibility, and exact package versions.
2. **Plan in `/docs/plans/`:** Write a concise spec for each vertical slice before editing code.
3. **Incremental Build:** Keep `/backend` and `/frontend` strictly decoupled. Build and verify one slice at a time.
4. **Verify:** Run backend CLI/pytest checks and `npm run build` for Next.js static export before completing a phase.

## 5. Security & Safety Guardrails
- **Secret Isolation:** All API keys enter through `/settings` -> FastAPI `POST /api/keys` -> Windows Credential Manager (`keyring`). Return only masked previews (e.g., `gsk_...4f9a`) to the UI.
- **Privacy Gate:** Commands touching local files, clipboard, passwords, or private window titles route strictly to local Ollama (or ask the user if Ollama is absent and Force Local is on).
- **Human-in-the-Loop:** Destructive tools (`delete_file`, `run_powershell`, `kill_process`, `system_power`) MUST emit `confirm_request` and morph the Dynamic Island into an **Approve / Cancel** card before execution.