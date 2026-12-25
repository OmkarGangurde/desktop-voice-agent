# Mama v4 — Efficiency, Clean Multi-User UX & Friendly Portfolio Analytics

**Date:** 2026-12-23
**Goals:**
1. Cut idle CPU, search latency, disk footprint, and cloud token usage.
2. Simplify UI/UX to **only active providers** (`Gemini`, `Local Ollama`, `Serper`, `Tavily` + free fallback) so any new Windows user can set up everything cleanly through the UI — zero `.env` editing, zero terminal steps.
3. Upgrade `/analytics` into a human-friendly yet data-science-rich dashboard showcasing **Response Speed Breakdown**, **API Usage & Limits**, **Hardware Usage Across Sessions**, and **Action History Reliability** using plain, clear wording.

## 1. Optimization & Cleanup Changes
| Area | Change | Benefit |
| :--- | :--- | :--- |
| **Idle Wake CPU** | `wake_check=True` uses greedy `beam=1` with zero `beam=3` retry on background noise | Cuts idle Whisper CPU work on room chatter |
| **Cloud Privacy & Tokens** | Relevant-only memory injection (keyword match, max 5) + 6-turn history cap on cloud | Less personal context shared + faster/cheaper Gemini turns |
| **Async Search + Cache** | `search_web_cascade_async()` reuses shared `httpx.AsyncClient` pool + 90s TTL cache | Saves ~300–600 ms TLS handshake & protects Serper/Tavily quota |
| **Dead Weight Removed** | Delete unused `qwen3:4b` (~2.5 GB), drop dead `_ACTION_HINT_RE`, remove uninstalled `kokoro` option | Leaner app, cleaner UX, ~2.5 GB disk freed |
| **DB Hygiene** | Cap `audit_logs` at 2,000 rows, `turn_metrics` at 500 rows | Zero unbounded SQLite growth on user laptops |

## 2. New Telemetry Tables (`config.sqlite`)
- `turn_metrics`: `ts`, `stt_ms`, `search_ms`, `llm_ttft_ms`, `tts_ttfb_ms`, `total_ms`, `provider`, `model`, `language`, `fast_path`, `cpu_pct`, `ram_used_pct`, `gpu_vram_mb`.
- `api_usage`: `provider`, `day_key` (`YYYY-MM-DD`), `month_key` (`YYYY-MM`), `calls`, `errors`, `rate_limited`, `last_status`, `remaining_quota`, `updated_at`.

## 3. Simplified Multi-User UX
- **Active Providers Only:** Settings & Setup (`/onboarding`) display **Google Gemini**, **Local Ollama** (auto-detected), **Serper (Google News/Search)**, and **Tavily AI Search** — removing unused `Groq`, `OpenRouter`, and `Custom OpenAI`.
- **Zero-Config Portability:** Every Windows laptop includes Credential Manager automatically. First-run `/onboarding` walks new users through Hardware Check → Mic Check → Enter Gemini/Search keys (or Skip to stay 100% free & local).

## 4. Plain-Language Analytics (`/analytics`)
- Friendly KPI cards with subtle statistical subtitles (e.g., **Typical Wait** / *median*, **Slowest 5%** / *P95*, **Instant Commands**, **Action Success**, **Unusual Delays**).
- **Charts:**
  1. Response Time Over Recent Turns (with **Average Trend** & **Unusual Delay** markers)
  2. Time Spent Per Step (Stacked **Speech · Web Search · AI Thinking · Voice Start**)
  3. **API Usage & Remaining Limits** (Daily/Monthly progress vs typical free-tier budgets)
  4. **Hardware Usage Across Sessions** (CPU %, RAM %, GPU VRAM GB)
  5. **Assistant Routing Mix** (Instant Commands vs Gemini vs Local Ollama)
  6. **Action Reliability & Execution History** (Success/Cancelled/Failed breakdown + clean timeline table)

## 5. Verification Plan
- `pytest backend/tests -q`
- `npx tsc --noEmit` & `npm run build`
- Live check of `/api/analytics/summary`, `/api/keys`, `/api/search/keys`, and Gemini/Serper pings
- Restart FastAPI + Mama Tauri v2 desktop app
