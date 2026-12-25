
# Mama v3 — Autonomous Multilingual Agent Architecture Plan

**Date:** 2026-12-23
**Goal:** Upgrade **Mama** from a voice assistant into an autonomous, strictly-concise, multilingual (**English, Hindi, Marathi, Telugu**) Windows desktop agent with live internet grounding, dedicated GPU enforcement, persistent editable memory, and full Windows computer-use tooling.

---

## 1. Research Summary & Engineering Decisions

| Topic | Research Finding | Decision Implemented |
| :--- | :--- | :--- |
| **Multilingual Local LLM (4 GB VRAM)** | `qwen2.5:3b` (~1.9 GB VRAM, 18T tokens, 29+ languages incl. HI/MR/TE) outperforms `llama3.2:3b` on Indic languages & native JSON tool calling, with **zero `<think>` monologue**. | Pull **`qwen2.5:3b`** as preferred local model on 4 GB VRAM (`llama3.2:3b` kept as fallback; Groq/Gemini cloud offer even stronger Indic fluency). |
| **Default Multilingual Voices** | `edge-tts` ships 5 English Multilingual Neural voices (`Ava`, `Andrew`, `Emma`, `Brian`, `William`) + native `hi-IN` (`Swara`, `Madhur`), `mr-IN` (`Aarohi`, `Manohar`), `te-IN` (`Shruti`, `Mohan`). | Default to `en-US-AvaMultilingualNeural` with **auto-matching native voice** per detected language (`EN`/`HI`/`MR`/`TE`) and live Preview + Speed/Pitch controls. |
| **Dedicated GPU Usage** | `nvidia-smi` + `ollama ps` confirm **Ollama runs `100% GPU` (`2.3 GB` VRAM)** on RTX 3050 Ti. Windows `DirectX\UserGpuPreferences` was empty, letting WebView2/GUI default to Intel Iris Xe iGPU. | Add `ensure_dedicated_gpu_preference()` writing `GpuPreference=2;` (High Performance) for Mama executables when an NVIDIA dGPU is detected + expose live `ollama ps` GPU% telemetry in `/settings`. |
| **Live Internet Search** | `ddgs==9.16.1` + `beautifulsoup4==4.15.0` provide fast, key-free web search & clean webpage text extraction. | Add `web_search`, `fetch_webpage`, and `open_url` tools with short timeouts and concise source-grounded snippets. |
| **Autonomous Agent Pattern** | Leading 2026 desktop agents use **Plan → Decide → Execute → Verify** loops, editable persistent memory, ambient screen/clipboard context, and strict HITL gates for destructive actions. | Upgrade `handle_prompt` to a **6-step autonomous agent loop** with live step broadcasting, concise-only system prompt, SQLite editable memory + notes + todos + reminders scheduler. |

---

## 2. Strictly Concise Response Policy
- System prompt enforces: **answer ONLY what was asked, in 1–2 direct sentences or crisp facts. No greetings filler, no "Sure, let me help", no unsolicited extra info.**
- Tool outputs are summarized to only the exact value the user asked for.

---

## 3. New Modules & Tools

### Core Infrastructure
- `backend/tools/web_search.py` — `web_search` (`ddgs`), `fetch_webpage` (`httpx` + `bs4`), `open_url` (safe `http`/`https` browser launch).
- `backend/tools/desktop_agent.py` — `list_open_windows`, `manage_window` (minimize/maximize/restore/close/focus/snap left-right), `set_brightness` (`screen-brightness-control`), `media_control` (`play_pause`/`next`/`previous`/`stop` virtual keys).
- `backend/tools/files_dev.py` — `find_files`, `list_recent_downloads`, `read_text_file` (bounded, privacy-gated), `organize_downloads` (preview/HITL), `open_project`, `git_status`.
- `backend/tools/assistant_state.py` — SQLite-backed `remember_fact` / `recall_facts`, `save_note` / `list_notes`, `set_reminder` / `list_reminders` / `delete_reminder`, `add_todo` / `list_todos` / `complete_todo`, `read_clipboard` (privacy-gated!) / `write_clipboard`.
- `backend/tools/fast_intent.py` — Extended with native **Hindi / Marathi / Telugu / English** `< 10 ms` commands (volume, mute, apps, battery, date/time, media play/pause, brightness).
- `backend/system/hardware.py` — Adds `ollama_gpu_processor` check (`100% GPU`), `dedicated_gpu_preferred`, and `apply_dedicated_gpu_preference()` helper.
- `backend/main.py` — Background async **reminder scheduler** (emits WS alert + speaks reminder aloud!), **6-step autonomous agent loop**, REST endpoints for `/api/memory`, `/api/notes`, `/api/todos`, `/api/reminders`, and `/api/system/gpu-prefer`.

### UI / UX Upgrades (Clean & Uncluttered)
- `/tools` — Shows all agent tool categories + live **Memory / Notes / To-Dos / Reminders** inspector tabs (add/complete/delete).
- `/settings` — Shows live **GPU Status (`RTX 3050 Ti · 100% GPU` + "Force Dedicated GPU" button)**, Language (`Auto` / `EN` / `हिन्दी` / `मराठी` / `తెలుగు`), Multilingual HD Voice Packs, `"Mama"` wake-word toggle, and Noise Rejection.
- `DynamicIsland.tsx` — Live step progress badge during multi-step autonomous tasks.

---

## 4. Safety Guardrails (Unchanged + Extended)
- Destructive tools (`delete_file`, `run_powershell`, `kill_process`, `system_power`, `organize_downloads`) **ALWAYS** require Dynamic Island **Approve (`Enter`) / Cancel (`Esc`)**.
- Sensitive local tools (`read_clipboard`, `read_text_file` on secrets/`.env`) stay strictly gated to local Ollama.
- `open_url` allows only `http://` and `https://` schemes.
- `find_files` / `read_text_file` restrict reads to user-owned directories and cap output length.

---

## 5. Verification Gates
1. `pytest backend/tests` covering web search (mocked), fast intents (EN/HI/MR/TE), memory/notes/todos/reminders CRUD, window/media schemas, wake word, and agent multi-step tool loop.
2. Live test of `qwen2.5:3b` (`100% GPU` check) with Hindi, Marathi, Telugu, and English prompts + live `web_search`.
3. `npx tsc --noEmit` + `npm run build` static export check.
4. Relaunch Ollama + FastAPI + Mama Tauri v2 desktop app.
