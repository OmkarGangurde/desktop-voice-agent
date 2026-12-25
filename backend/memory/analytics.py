"""Plain-language analytics & telemetry aggregator for Mama's Analytics dashboard.

Every number, chart, and trend is computed strictly from live SQLite records
(zero mock or fake data):
- Response speed stats (typical/median wait, slowest 5%, average trend, unusual delays)
- Step-by-step response time breakdown (Speech → Web Search → AI Thinking → Voice Start)
- API usage & suggested free-tier limits (Gemini, Serper, Tavily, Local Ollama)
- Hardware usage across recent sessions (CPU %, RAM %, GPU Memory GB)
- Action execution reliability & clean history (separating completed, cancelled, blocked, failed)
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

from backend.memory.store import AppStore

# Typical free-tier reference budgets so users immediately see headroom
_API_BUDGETS: dict[str, dict[str, Any]] = {
    "gemini": {"label": "Google Gemini AI", "period": "day", "limit": 1500, "kind": "AI Replies"},
    "serper": {"label": "Google Search (Serper)", "period": "month", "limit": 2500, "kind": "Web & News"},
    "tavily": {"label": "Tavily AI Search", "period": "month", "limit": 1000, "kind": "Web Fallback"},
    "ollama": {"label": "Local AI (Ollama)", "period": "day", "limit": None, "kind": "Offline & Private"},
}

_PROVIDER_LABELS: dict[str, str] = {
    "gemini": "Google Gemini",
    "ollama": "Local Ollama",
    "local_fast": "Instant Command",
    "reminder": "Reminder",
    "groq": "Groq",
    "openrouter": "OpenRouter",
    "custom_openai": "Custom API",
}


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 1)
    rank = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    frac = rank - lo
    return round(sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo]), 1)


def _describe(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {
            "count": 0,
            "mean": 0.0,
            "std": 0.0,
            "min": 0.0,
            "p25": 0.0,
            "p50": 0.0,
            "p75": 0.0,
            "p95": 0.0,
            "p99": 0.0,
            "max": 0.0,
            "iqr": 0.0,
        }
    s = sorted(values)
    n = len(s)
    mean = sum(s) / n
    var = sum((x - mean) ** 2 for x in s) / n if n > 1 else 0.0
    p25 = _percentile(s, 25)
    p75 = _percentile(s, 75)
    return {
        "count": n,
        "mean": round(mean, 1),
        "std": round(math.sqrt(var), 1),
        "min": round(s[0], 1),
        "p25": p25,
        "p50": _percentile(s, 50),
        "p75": p75,
        "p95": _percentile(s, 95),
        "p99": _percentile(s, 99),
        "max": round(s[-1], 1),
        "iqr": round(p75 - p25, 1),
    }


def _histogram_buckets(values: list[float]) -> list[dict[str, Any]]:
    edges = [
        ("Instant (<50ms)", 0, 50),
        ("Very Fast (0.05–0.3s)", 50, 300),
        ("Fast (0.3–0.8s)", 300, 800),
        ("Normal (0.8–1.5s)", 800, 1500),
        ("Slow (1.5–3s)", 1500, 3000),
        ("Very Slow (>3s)", 3000, float("inf")),
    ]
    total = len(values) or 1
    return [
        {
            "bucket": label,
            "count": sum(1 for v in values if lo <= v < hi),
            "pct": round((sum(1 for v in values if lo <= v < hi) / total) * 100, 1),
        }
        for label, lo, hi in edges
    ]


def compute_analytics_summary(store: AppStore) -> dict[str, Any]:
    messages = store.get_recent_messages(limit=200)
    logs = store.list_audit_logs(limit=500)
    turn_metrics = store.list_turn_metrics(limit=40)
    usage_raw = store.get_api_usage_summary()

    assistant_msgs = [m for m in messages if m["role"] == "assistant"]
    user_msgs = [m for m in messages if m["role"] == "user"]

    latencies: list[float] = [
        float(m["latency_ms"])
        for m in assistant_msgs
        if m.get("latency_ms") is not None and float(m["latency_ms"]) >= 0
    ]
    latency_stats = _describe(latencies)
    latency_histogram = _histogram_buckets(latencies)

    series_raw = [
        {
            "ts": m["ts"],
            "latency_ms": float(m["latency_ms"]),
            "provider": str(m.get("provider") or "unknown"),
        }
        for m in assistant_msgs
        if m.get("latency_ms") is not None and float(m["latency_ms"]) >= 0
    ][-30:]

    latency_trend: list[dict[str, Any]] = []
    window_vals: list[float] = []
    mean_ref = float(latency_stats["mean"])
    std_ref = float(latency_stats["std"])
    for idx, pt in enumerate(series_raw):
        v = pt["latency_ms"]
        window_vals.append(v)
        if len(window_vals) > 5:
            window_vals.pop(0)
        z_score = round((v - mean_ref) / std_ref, 2) if std_ref > 0 else 0.0
        latency_trend.append(
            {
                "turn": f"#{idx + 1}",
                "latency_ms": round(v, 1),
                "avg_trend_ms": round(sum(window_vals) / len(window_vals), 1),
                "provider": _PROVIDER_LABELS.get(pt["provider"], pt["provider"]),
                "z_score": z_score,
                "unusual": abs(z_score) >= 2.0,
            }
        )

    # Step-by-step response waterfall & hardware session history (from turn_metrics)
    step_breakdown = [
        {
            "turn": f"#{idx + 1}",
            "speech_ms": m["stt_ms"],
            "search_ms": m["search_ms"],
            "ai_ms": m["llm_ttft_ms"],
            "voice_ms": m["tts_ttfb_ms"],
            "provider": _PROVIDER_LABELS.get(m["provider"], m["provider"]),
        }
        for idx, m in enumerate(turn_metrics[-20:])
    ]

    hardware_history = [
        {
            "turn": f"#{idx + 1}",
            "cpu_pct": m["cpu_pct"],
            "ram_pct": m["ram_used_pct"],
            "gpu_gb": round(m["gpu_vram_mb"] / 1024.0, 2),
        }
        for idx, m in enumerate(turn_metrics[-24:])
    ]

    # Routing share (plain names)
    prov_lat: dict[str, list[float]] = defaultdict(list)
    prov_counts: Counter[str] = Counter()
    for m in assistant_msgs:
        p = str(m.get("provider") or "unknown")
        prov_counts[p] += 1
        if m.get("latency_ms") is not None and float(m["latency_ms"]) >= 0:
            prov_lat[p].append(float(m["latency_ms"]))
    total_assistant = sum(prov_counts.values()) or 1
    providers = [
        {
            "provider": p,
            "label": _PROVIDER_LABELS.get(p, p.replace("_", " ").title()),
            "turns": cnt,
            "share_pct": round((cnt / total_assistant) * 100, 1),
            "mean_ms": _describe(prov_lat[p])["mean"],
            "p95_ms": _describe(prov_lat[p])["p95"],
        }
        for p, cnt in prov_counts.most_common()
    ]

    # Action reliability (cleanly separate succeeded / cancelled / blocked / failed)
    status_counts: Counter[str] = Counter()
    cat_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"ok": 0, "cancelled": 0, "blocked": 0, "failed": 0, "total": 0, "durations": []}
    )
    for log in logs:
        st = str(log.get("status") or "error")
        cat = str(log.get("category") or "general")
        bucket = cat_stats[cat]
        bucket["total"] += 1
        if st == "ok":
            status_counts["Completed"] += 1
            bucket["ok"] += 1
        elif st in ("cancelled", "timeout"):
            status_counts["Cancelled"] += 1
            bucket["cancelled"] += 1
        elif st in ("disabled", "invalid_args"):
            status_counts["Blocked"] += 1
            bucket["blocked"] += 1
        else:
            status_counts["Failed"] += 1
            bucket["failed"] += 1
        if log.get("duration_ms") is not None:
            bucket["durations"].append(float(log["duration_ms"]))

    total_tools = len(logs)
    real_attempts = status_counts["Completed"] + status_counts["Failed"]
    reliability_pct = round((status_counts["Completed"] / real_attempts) * 100, 1) if real_attempts else 100.0

    categories = [
        {
            "category": cat.replace("_", " ").title(),
            "total": st["total"],
            "ok": st["ok"],
            "cancelled": st["cancelled"],
            "blocked": st["blocked"],
            "failed": st["failed"],
            "avg_ms": _describe(st["durations"])["mean"],
        }
        for cat, st in sorted(cat_stats.items(), key=lambda kv: kv[1]["total"], reverse=True)
    ]

    recent_actions = [
        {
            "id": l["id"],
            "ts": l["ts"],
            "date_local": l.get("date_local") or "",
            "time_local": l.get("time_local") or "",
            "tool": l["tool_name"].replace("_", " "),
            "category": l["category"].replace("_", " ").title(),
            "status": l["status"],
            "duration_ms": l["duration_ms"],
            "provider": _PROVIDER_LABELS.get(str(l.get("provider") or ""), l.get("provider") or "—"),
        }
        for l in logs[:12]
    ]

    # Language mix
    lang_counts: Counter[str] = Counter()
    for m in user_msgs:
        txt = str(m.get("content") or "")
        if any(0x0C00 <= ord(c) <= 0x0C7F for c in txt):
            lang_counts["Telugu"] += 1
        elif any(0x0900 <= ord(c) <= 0x097F for c in txt):
            if any(w in txt for w in ("आहे", "आहेत", "उघड", "सांगा", "करा", "किती")):
                lang_counts["Marathi"] += 1
            else:
                lang_counts["Hindi"] += 1
        else:
            lang_counts["English"] += 1
    language_mix = [{"language": k, "count": v} for k, v in lang_counts.most_common()]

    # API Usage & Friendly Quota Headroom
    api_usage: list[dict[str, Any]] = []
    for pid, meta in _API_BUDGETS.items():
        u = usage_raw.get(pid, {})
        used = int(u.get("today_calls", 0) if meta["period"] == "day" else u.get("month_calls", 0))
        limit = meta["limit"]
        pct = round(min(100.0, (used / limit) * 100), 1) if limit else 0.0
        api_usage.append(
            {
                "provider": pid,
                "label": meta["label"],
                "kind": meta["kind"],
                "period": meta["period"],
                "used": used,
                "limit": limit,
                "used_pct": pct,
                "errors": int(u.get("month_errors", 0) if meta["period"] == "month" else u.get("today_errors", 0)),
                "rate_limited": int(u.get("rate_limited", 0)),
                "remaining_quota": u.get("remaining_quota"),
                "last_status": u.get("last_status"),
            }
        )

    memories = store.list_memories()
    notes = store.list_notes(limit=200)
    todos = store.list_todos(include_done=True)
    reminders = store.list_reminders(include_fired=True)
    todos_done = sum(1 for t in todos if t["done"])

    fast_turns = prov_counts.get("local_fast", 0)
    fast_offload_pct = round((fast_turns / total_assistant) * 100, 1) if assistant_msgs else 0.0
    unusual_count = sum(1 for pt in latency_trend if pt["unusual"])

    return {
        "kpis": {
            "total_turns": len(assistant_msgs),
            "total_tool_calls": total_tools,
            "reliability_pct": reliability_pct,
            "cancelled_count": status_counts["Cancelled"],
            "failed_count": status_counts["Failed"],
            "fast_offload_pct": fast_offload_pct,
            "unusual_count": unusual_count,
            "typical_wait_ms": latency_stats["p50"],
            "slowest_5_ms": latency_stats["p95"],
            "mean_wait_ms": latency_stats["mean"],
        },
        "latency_stats": latency_stats,
        "latency_histogram": latency_histogram,
        "latency_trend": latency_trend,
        "step_breakdown": step_breakdown,
        "hardware_history": hardware_history,
        "providers": providers,
        "api_usage": api_usage,
        "action_outcomes": [
            {"name": k, "value": v} for k, v in status_counts.most_common() if v > 0
        ],
        "categories": categories,
        "recent_actions": recent_actions,
        "language_mix": language_mix,
        "workspace": {
            "memories": len(memories),
            "notes": len(notes),
            "todos_total": len(todos),
            "todos_done": todos_done,
            "todos_completion_pct": round((todos_done / len(todos)) * 100, 1) if todos else 0.0,
            "reminders_active": sum(1 for r in reminders if not r["fired"]),
            "reminders_fired": sum(1 for r in reminders if r["fired"]),
        },
        "archive": store.get_archive_stats(),
    }
