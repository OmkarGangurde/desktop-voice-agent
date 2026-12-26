"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Cpu,
  Database,
  Download,
  Gauge,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "@/components/AppShell";
import { GlassCard } from "@/components/GlassCard";
import { useAppSettings, useAppVoice } from "@/components/AppDataProvider";
import { getApiBase } from "@/hooks/types";

interface AnalyticsSummary {
  kpis: {
    total_turns: number;
    total_tool_calls: number;
    reliability_pct: number;
    cancelled_count: number;
    failed_count: number;
    fast_offload_pct: number;
    unusual_count: number;
    typical_wait_ms: number;
    slowest_5_ms: number;
    mean_wait_ms: number;
  };
  latency_stats: Record<string, number>;
  latency_histogram: Array<{ bucket: string; count: number; pct: number }>;
  latency_trend: Array<{
    turn: string;
    latency_ms: number;
    avg_trend_ms: number;
    provider: string;
    z_score: number;
    unusual: boolean;
  }>;
  step_breakdown: Array<{
    turn: string;
    speech_ms: number;
    search_ms: number;
    ai_ms: number;
    voice_ms: number;
    provider: string;
  }>;
  hardware_history: Array<{
    turn: string;
    cpu_pct: number;
    ram_pct: number;
    gpu_gb: number;
  }>;
  providers: Array<{
    provider: string;
    label: string;
    turns: number;
    share_pct: number;
    mean_ms: number;
    p95_ms: number;
  }>;
  api_usage: Array<{
    provider: string;
    label: string;
    kind: string;
    period: string;
    used: number;
    limit: number | null;
    used_pct: number;
    errors: number;
    rate_limited: number;
    remaining_quota: string | null;
    last_status: number | null;
  }>;
  action_outcomes: Array<{ name: string; value: number }>;
  categories: Array<{
    category: string;
    total: number;
    ok: number;
    cancelled: number;
    blocked: number;
    failed: number;
    avg_ms: number;
  }>;
  recent_actions: Array<{
    id: number;
    ts: number;
    date_local?: string;
    time_local?: string;
    tool: string;
    category: string;
    status: string;
    duration_ms: number;
    provider: string;
  }>;
  language_mix: Array<{ language: string; count: number }>;
  workspace: {
    memories: number;
    notes: number;
    todos_total: number;
    todos_done: number;
    todos_completion_pct: number;
    reminders_active: number;
    reminders_fired: number;
  };
  archive?: {
    db_path: string;
    db_size_kb: number;
    total_rows: number;
    counts: Record<string, number>;
  };
  hardware: {
    gpu_name: string | null;
    gpu_detected: boolean;
    vram_total_mb: number;
    vram_used_mb: number;
    vram_free_mb: number;
    gpu_processor: string | null;
    running_model: string | null;
    cpu_cores_physical: number;
    cpu_cores_logical: number;
    stt_threads: number;
    ram_total_gb: number;
    ram_available_gb: number;
    ollama_latency_ms: number | null;
  };
}

const PALETTE = ["#38bdf8", "#34d399", "#a78bfa", "#fbbf24", "#fb7185", "#94a3b8"];
const OUTCOME_COLORS: Record<string, string> = {
  Completed: "#34d399",
  Cancelled: "#fbbf24",
  Blocked: "#94a3b8",
  Failed: "#fb7185",
};

const TOOLTIP_STYLE = {
  backgroundColor: "rgba(12, 12, 16, 0.94)",
  border: "1px solid rgba(255,255,255,0.12)",
  borderRadius: "12px",
  fontSize: "12px",
  color: "#f4f4f5",
};

function fmtMs(ms: number): string {
  if (!Number.isFinite(ms)) return "—";
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)} s`;
  return `${Math.round(ms)} ms`;
}

export default function AnalyticsPage() {
  const voice = useAppVoice();
  const { hardware } = useAppSettings();
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [narrative, setNarrative] = useState<string>("");
  const [narrativeLoading, setNarrativeLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [showClearModal, setShowClearModal] = useState(false);
  const [clearConfirmText, setClearConfirmText] = useState("");
  const [includeWorkspace, setIncludeWorkspace] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearNotice, setClearNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const resp = await fetch(`${getApiBase()}/api/analytics/summary`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      setData((await resp.json()) as AnalyticsSummary);
      setLoading(false);
      // Generate fresh non-repeating local-LLM summary asynchronously with loading skeleton
      setNarrativeLoading(true);
      fetch(`${getApiBase()}/api/analytics/narrative`)
        .then((r) => (r.ok ? r.json() : null))
        .then((n) => {
          if (n && typeof n.text === "string" && n.text.trim()) setNarrative(n.text);
        })
        .catch(() => {})
        .finally(() => setNarrativeLoading(false));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Unable to load insights");
    } finally {
      setLoading(false);
    }
  }, []);

  const handleClearDb = async () => {
    if (clearConfirmText.trim().toUpperCase() !== "CLEAR") return;
    setClearing(true);
    setErr(null);
    try {
      const resp = await fetch(`${getApiBase()}/api/analytics/clear-db`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          confirm: clearConfirmText.trim(),
          include_workspace: includeWorkspace,
        }),
      });
      const body = await resp.json();
      if (!resp.ok) throw new Error(body?.detail || `HTTP ${resp.status}`);
      voice.clearMessages();
      setShowClearModal(false);
      setClearConfirmText("");
      setIncludeWorkspace(false);
      setClearNotice(`Cleared ${body.total_deleted} row(s). Settings and API keys were kept safely.`);
      window.setTimeout(() => setClearNotice(null), 4000);
      await load();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to clear database");
    } finally {
      setClearing(false);
    }
  };

  useEffect(() => {
    load();
  }, [load, voice.connected]);

  const vramTotal = data?.hardware.vram_total_mb || 4096;
  const vramUsed = data?.hardware.vram_used_mb || 0;
  const vramPct = Math.min(100, Math.round((vramUsed / vramTotal) * 100));
  const ramTotal = data?.hardware.ram_total_gb || 16;
  const ramUsed = Math.max(0, Number((ramTotal - (data?.hardware.ram_available_gb || 0)).toFixed(2)));
  const ramPct = Math.min(100, Math.round((ramUsed / ramTotal) * 100));

  const insight =
    narrative ||
    (data && data.kpis.total_turns > 0
      ? `Mama usually answers in ${fmtMs(data.kpis.typical_wait_ms)} (typical wait). ${data.kpis.fast_offload_pct}% of requests were handled instantly on your PC without calling AI, and ${data.kpis.reliability_pct}% of completed actions succeeded smoothly.`
      : "Talk or type to Mama to see live response speed, API quota usage, PC hardware load, and action history charts appear here.");

  return (
    <AppShell
      connected={voice.connected}
      tierLabel={hardware?.effective_tier ?? null}
    >
      <div className="space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">
              Insights &amp; Usage Analytics
            </h1>
            <p className="mt-1 text-[13px] text-zinc-400">
              Live speed tracking, API usage limits, PC hardware load, and action history — all computed directly on your laptop from real sessions.
            </p>
          </div>
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[12px] bg-white/8 hover:bg-white/14 border border-white/10 text-zinc-200 transition cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>

        {err && !voice.connected && err.toLowerCase().includes("fetch") ? (
          <GlassCard className="p-3.5 text-[12px] text-sky-200 border-sky-400/25 flex items-center gap-2">
            <RefreshCw className="h-3.5 w-3.5 animate-spin text-sky-300" />
            <span>Starting local assistant service… analytics will load automatically in a moment.</span>
          </GlassCard>
        ) : err ? (
          <GlassCard className="p-4 text-[12px] text-rose-300 border-rose-400/25">
            {err}
          </GlassCard>
        ) : null}

        {clearNotice && (
          <GlassCard className="p-3.5 text-[12px] text-emerald-300 border-emerald-400/25">
            {clearNotice}
          </GlassCard>
        )}

        {/* Empty state for clean installs with zero logged turns */}
        {data && data.kpis.total_turns === 0 && !loading && (
          <GlassCard className="p-8 text-center space-y-2 border-white/10">
            <Activity className="h-7 w-7 text-sky-400/80 mx-auto" />
            <h2 className="text-[16px] font-semibold text-white">No data yet</h2>
            <p className="text-[12px] text-zinc-400 max-w-md mx-auto">
              Clean install ready! Say <strong className="text-zinc-200">&ldquo;Mama&rdquo;</strong> or type a command in Session to start tracking live response speeds, AI routing, hardware load, and action history.
            </p>
          </GlassCard>
        )}

        {/* Friendly Summary Banner with non-blocking Loading Skeleton */}
        <GlassCard className="p-4 flex items-start gap-3 border-sky-400/20">
          <Sparkles className={`h-4 w-4 text-sky-400 shrink-0 mt-0.5 ${narrativeLoading ? "animate-pulse" : ""}`} />
          {narrativeLoading ? (
            <div className="flex-1 space-y-2 py-0.5" aria-label="Generating insight summary">
              <div className="h-3 w-11/12 rounded-full bg-white/10 animate-pulse" />
              <div className="h-3 w-7/12 rounded-full bg-white/8 animate-pulse" />
            </div>
          ) : (
            <p className="text-[12.5px] leading-relaxed text-zinc-200">{insight}</p>
          )}
        </GlassCard>

        {/* Plain-Language KPI Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {[
            { label: "Total Replies", sub: "Logged turns", val: data ? `${data.kpis.total_turns}` : "—", icon: Activity, tone: "text-sky-300" },
            { label: "Typical Wait", sub: "Median speed", val: data ? fmtMs(data.kpis.typical_wait_ms) : "—", icon: Gauge, tone: "text-emerald-300" },
            { label: "Slowest 5%", sub: "95th percentile", val: data ? fmtMs(data.kpis.slowest_5_ms) : "—", icon: Zap, tone: "text-violet-300" },
            { label: "Instant Commands", sub: "No AI needed", val: data ? `${data.kpis.fast_offload_pct}%` : "—", icon: Zap, tone: "text-amber-300" },
            { label: "Action Success", sub: "Completed vs failed", val: data ? `${data.kpis.reliability_pct}%` : "—", icon: ShieldCheck, tone: "text-emerald-300" },
            { label: "Unusual Delays", sub: "Outliers detected", val: data ? `${data.kpis.unusual_count}` : "—", icon: AlertTriangle, tone: data && data.kpis.unusual_count > 0 ? "text-rose-300" : "text-zinc-300" },
          ].map((k) => {
            const Icon = k.icon;
            return (
              <GlassCard key={k.label} className="p-3.5 space-y-1">
                <div className="flex items-center justify-between text-[11px] text-zinc-300 font-medium">
                  <span>{k.label}</span>
                  <Icon className={`h-3.5 w-3.5 ${k.tone}`} />
                </div>
                <p className={`text-[18px] font-semibold tabular-nums ${k.tone}`}>
                  {k.val}
                </p>
                <p className="text-[10px] text-zinc-500">{k.sub}</p>
              </GlassCard>
            );
          })}
        </div>

        {/* API Usage & Remaining Limits */}
        <GlassCard className="p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-sky-400" />
              <h2 className="text-[14px] font-medium text-white">
                API Usage &amp; Free-Tier Limits
              </h2>
            </div>
            <span className="text-[11px] text-zinc-500">
              Tracked locally on your PC · Estimated against typical free budgets
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {(data?.api_usage ?? []).map((u) => {
              const barColor =
                u.limit === null
                  ? "from-emerald-400 to-teal-400"
                  : u.used_pct >= 85
                  ? "from-rose-400 to-amber-400"
                  : u.used_pct >= 50
                  ? "from-amber-400 to-sky-400"
                  : "from-sky-400 to-emerald-400";
              return (
                <div
                  key={u.provider}
                  className="rounded-xl bg-black/35 border border-white/8 p-3.5 space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-[12.5px] font-medium text-white">{u.label}</p>
                      <p className="text-[10px] text-zinc-500">{u.kind}</p>
                    </div>
                    {u.rate_limited > 0 && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-400/25">
                        {u.rate_limited} limit hit
                      </span>
                    )}
                  </div>
                  <div className="flex items-baseline justify-between tabular-nums">
                    <span className="text-[16px] font-semibold text-zinc-100">
                      {u.used}
                    </span>
                    <span className="text-[11px] text-zinc-400">
                      {u.limit ? `/ ${u.limit} per ${u.period}` : "Unlimited (Local)"}
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full bg-white/10 overflow-hidden">
                    <div
                      className={`h-full rounded-full bg-gradient-to-r ${barColor} transition-all`}
                      style={{ width: u.limit ? `${Math.max(u.used > 0 ? 3 : 0, u.used_pct)}%` : "100%" }}
                    />
                  </div>
                  <div className="flex justify-between text-[10px] text-zinc-500 tabular-nums">
                    <span>{u.remaining_quota ? `Remaining: ${u.remaining_quota}` : u.errors > 0 ? `${u.errors} errors` : "Healthy"}</span>
                    <span>{u.last_status ? `Last HTTP ${u.last_status}` : "Ready"}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </GlassCard>

        {/* Response Time Trend + Step-by-Step Breakdown */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <GlassCard className="p-5 space-y-3">
            <div>
              <h2 className="text-[14px] font-medium text-white">
                Response Time Over Recent Replies
              </h2>
              <p className="text-[11px] text-zinc-400">
                Blue area shows each reply wait. Green line shows the smooth average trend. Red dots flag unusual slowdowns.
              </p>
            </div>
            <div className="h-[230px] w-full">
              {data && data.latency_trend.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={data.latency_trend} margin={{ top: 10, right: 12, left: -10, bottom: 0 }}>
                    <defs>
                      <linearGradient id="latGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.35} />
                        <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="rgba(255,255,255,0.06)" strokeDasharray="3 3" />
                    <XAxis dataKey="turn" tick={{ fill: "#71717a", fontSize: 11 }} stroke="rgba(255,255,255,0.1)" />
                    <YAxis tick={{ fill: "#71717a", fontSize: 11 }} stroke="rgba(255,255,255,0.1)" unit="ms" />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    {data.kpis.slowest_5_ms > 0 && (
                      <ReferenceLine
                        y={data.kpis.slowest_5_ms}
                        stroke="#fb7185"
                        strokeDasharray="4 4"
                        label={{ value: "Slowest 5%", fill: "#fda4af", fontSize: 10, position: "insideTopRight" }}
                      />
                    )}
                    <Area
                      type="monotone"
                      dataKey="latency_ms"
                      name="Reply Wait"
                      stroke="#38bdf8"
                      strokeWidth={2}
                      fill="url(#latGrad)"
                      isAnimationActive={false}
                      dot={(props: { cx?: number; cy?: number; payload?: { unusual?: boolean }; index?: number }) => {
                        const cx = props.cx ?? 0;
                        const cy = props.cy ?? 0;
                        if (!props.payload?.unusual) return <circle key={`d-${props.index}`} cx={cx} cy={cy} r={2.5} fill="#38bdf8" />;
                        return <circle key={`a-${props.index}`} cx={cx} cy={cy} r={5} fill="#fb7185" stroke="#fff" strokeWidth={1.5} />;
                      }}
                    />
                    <Line type="monotone" dataKey="avg_trend_ms" name="Average Trend" stroke="#34d399" strokeWidth={2} dot={false} isAnimationActive={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-[12px] text-zinc-500">
                  Send a few messages to chart your response speed.
                </div>
              )}
            </div>
          </GlassCard>

          <GlassCard className="p-5 space-y-3">
            <div>
              <h2 className="text-[14px] font-medium text-white">
                Where Time Is Spent Per Reply
              </h2>
              <p className="text-[11px] text-zinc-400">
                Stacked breakdown across listening (Speech), live Web Search, and AI Thinking (ms).
              </p>
            </div>
            <div className="h-[230px] w-full">
              {data && data.step_breakdown.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.step_breakdown} margin={{ top: 10, right: 12, left: -10, bottom: 0 }}>
                    <CartesianGrid stroke="rgba(255,255,255,0.06)" strokeDasharray="3 3" />
                    <XAxis dataKey="turn" tick={{ fill: "#71717a", fontSize: 11 }} stroke="rgba(255,255,255,0.1)" />
                    <YAxis tick={{ fill: "#71717a", fontSize: 11 }} stroke="rgba(255,255,255,0.1)" unit="ms" />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Bar dataKey="speech_ms" stackId="w" name="Speech-to-Text" fill="#38bdf8" isAnimationActive={false} />
                    <Bar dataKey="search_ms" stackId="w" name="Web Search" fill="#fbbf24" isAnimationActive={false} />
                    <Bar dataKey="ai_ms" stackId="w" name="AI Thinking" fill="#a78bfa" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-[12px] text-zinc-500">
                  New replies will appear here with exact step-by-step timing.
                </div>
              )}
            </div>
          </GlassCard>
        </div>

        {/* Speed Distribution + Where Replies Came From */}
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
          <GlassCard className="lg:col-span-3 p-5 space-y-3">
            <h2 className="text-[14px] font-medium text-white">
              How Fast Mama Usually Feels
            </h2>
            <div className="h-[200px] w-full">
              {data ? (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.latency_histogram} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <CartesianGrid stroke="rgba(255,255,255,0.06)" strokeDasharray="3 3" />
                    <XAxis dataKey="bucket" tick={{ fill: "#a1a1aa", fontSize: 10 }} stroke="rgba(255,255,255,0.1)" />
                    <YAxis allowDecimals={false} tick={{ fill: "#71717a", fontSize: 11 }} stroke="rgba(255,255,255,0.1)" />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Bar dataKey="count" name="Replies" radius={[6, 6, 0, 0]} isAnimationActive={false}>
                      {data.latency_histogram.map((_, idx) => (
                        <Cell key={idx} fill={PALETTE[idx % PALETTE.length]} fillOpacity={0.85} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              ) : null}
            </div>
            {data && (
              <div className="grid grid-cols-4 sm:grid-cols-6 gap-2 pt-2 border-t border-white/8 text-center">
                {[
                  ["Fastest", fmtMs(data.latency_stats.min)],
                  ["Typical (50%)", fmtMs(data.latency_stats.p50)],
                  ["Average", fmtMs(data.latency_stats.mean)],
                  ["75th %", fmtMs(data.latency_stats.p75)],
                  ["Slowest 5%", fmtMs(data.latency_stats.p95)],
                  ["Slowest", fmtMs(data.latency_stats.max)],
                ].map(([lbl, val]) => (
                  <div key={String(lbl)} className="rounded-lg bg-black/35 border border-white/6 py-1.5 px-1">
                    <p className="text-[10px] text-zinc-500">{lbl}</p>
                    <p className="text-[11px] font-semibold text-zinc-200 tabular-nums">{val}</p>
                  </div>
                ))}
              </div>
            )}
          </GlassCard>

          <GlassCard className="lg:col-span-2 p-5 space-y-3">
            <h2 className="text-[14px] font-medium text-white">
              Where Replies Came From
            </h2>
            <div className="h-[180px] w-full">
              {data && data.providers.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data.providers}
                      dataKey="turns"
                      nameKey="label"
                      innerRadius={46}
                      outerRadius={74}
                      paddingAngle={3}
                      isAnimationActive={false}
                    >
                      {data.providers.map((_, idx) => (
                        <Cell key={idx} fill={PALETTE[idx % PALETTE.length]} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                  </PieChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-[12px] text-zinc-500">
                  No replies yet
                </div>
              )}
            </div>
            <div className="space-y-1.5">
              {(data?.providers ?? []).map((p, idx) => (
                <div key={p.provider} className="flex items-center justify-between text-[11px] tabular-nums">
                  <div className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: PALETTE[idx % PALETTE.length] }} />
                    <span className="text-zinc-200">{p.label}</span>
                  </div>
                  <span className="text-zinc-400">
                    {p.share_pct}% · avg {fmtMs(p.mean_ms)}
                  </span>
                </div>
              ))}
            </div>
          </GlassCard>
        </div>

        {/* Hardware Usage Over Sessions + Live Snapshot */}
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
          <GlassCard className="lg:col-span-3 p-5 space-y-3">
            <div>
              <h2 className="text-[14px] font-medium text-white">
                PC Hardware Usage Across Sessions
              </h2>
              <p className="text-[11px] text-zinc-400">
                Tracks CPU % and Memory (RAM) % captured automatically on each reply.
              </p>
            </div>
            <div className="h-[200px] w-full">
              {data && data.hardware_history.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={data.hardware_history} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                    <CartesianGrid stroke="rgba(255,255,255,0.06)" strokeDasharray="3 3" />
                    <XAxis dataKey="turn" tick={{ fill: "#71717a", fontSize: 11 }} stroke="rgba(255,255,255,0.1)" />
                    <YAxis domain={[0, 100]} unit="%" tick={{ fill: "#71717a", fontSize: 11 }} stroke="rgba(255,255,255,0.1)" />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Line type="monotone" dataKey="cpu_pct" name="CPU %" stroke="#38bdf8" strokeWidth={2} dot={{ r: 2.5 }} isAnimationActive={false} />
                    <Line type="monotone" dataKey="ram_pct" name="Memory (RAM) %" stroke="#34d399" strokeWidth={2} dot={{ r: 2.5 }} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-[12px] text-zinc-500">
                  Hardware snapshots will plot automatically as you chat with Mama.
                </div>
              )}
            </div>
          </GlassCard>

          <GlassCard className="lg:col-span-2 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-sky-400" />
                <h2 className="text-[14px] font-medium text-white">Live PC Health</h2>
              </div>
              {data?.hardware.gpu_processor && (
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-400/25 text-emerald-300 tabular-nums">
                  {data.hardware.gpu_processor}
                </span>
              )}
            </div>

            <div className="space-y-3 text-[12px]">
              <div className="space-y-1">
                <div className="flex justify-between text-zinc-300 tabular-nums">
                  <span>{data?.hardware.gpu_name?.replace("NVIDIA GeForce ", "") || "Graphics Memory"}</span>
                  <span>{(vramUsed / 1024).toFixed(1)} / {(vramTotal / 1024).toFixed(1)} GB</span>
                </div>
                <div className="h-2 rounded-full bg-white/10 overflow-hidden">
                  <div className="h-full rounded-full bg-gradient-to-r from-sky-400 to-violet-400 transition-all" style={{ width: `${vramPct}%` }} />
                </div>
                <p className="text-[10px] text-zinc-500">
                  Local Model: {data?.hardware.running_model || "Standby"}
                </p>
              </div>
              <div className="space-y-1">
                <div className="flex justify-between text-zinc-300 tabular-nums">
                  <span>System Memory (RAM)</span>
                  <span>{ramUsed} / {ramTotal} GB ({ramPct}%)</span>
                </div>
                <div className="h-2 rounded-full bg-white/10 overflow-hidden">
                  <div className="h-full rounded-full bg-gradient-to-r from-emerald-400 to-teal-400 transition-all" style={{ width: `${ramPct}%` }} />
                </div>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 pt-2 border-t border-white/8 text-[11px]">
              <div>
                <p className="text-zinc-500 mb-1">Languages Used</p>
                {(data?.language_mix ?? []).length > 0 ? (
                  data?.language_mix.map((l) => (
                    <div key={l.language} className="flex justify-between text-zinc-300 tabular-nums">
                      <span>{l.language}</span>
                      <span>{l.count}</span>
                    </div>
                  ))
                ) : (
                  <span className="text-zinc-600">None yet</span>
                )}
              </div>
              <div>
                <p className="text-zinc-500 mb-1">Saved Items</p>
                <div className="space-y-0.5 text-zinc-300 tabular-nums">
                  <div className="flex justify-between"><span>Memories</span><span>{data?.workspace.memories ?? 0}</span></div>
                  <div className="flex justify-between"><span>Notes</span><span>{data?.workspace.notes ?? 0}</span></div>
                  <div className="flex justify-between"><span>To-Dos Done</span><span>{data?.workspace.todos_completion_pct ?? 0}%</span></div>
                  <div className="flex justify-between"><span>Reminders</span><span>{data?.workspace.reminders_active ?? 0}</span></div>
                </div>
              </div>
            </div>
          </GlassCard>
        </div>

        {/* Action Outcomes + Execution History */}
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
          <GlassCard className="lg:col-span-2 p-5 space-y-3">
            <h2 className="text-[14px] font-medium text-white">
              Action Outcomes
            </h2>
            <p className="text-[11px] text-zinc-400">
              Separates user-cancelled and safety-blocked actions from actual errors.
            </p>
            <div className="h-[190px] w-full">
              {data && data.action_outcomes.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data.action_outcomes}
                      dataKey="value"
                      nameKey="name"
                      innerRadius={44}
                      outerRadius={72}
                      paddingAngle={3}
                      isAnimationActive={false}
                    >
                      {data.action_outcomes.map((o) => (
                        <Cell key={o.name} fill={OUTCOME_COLORS[o.name] || "#94a3b8"} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                  </PieChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-[12px] text-zinc-500">
                  No actions recorded yet
                </div>
              )}
            </div>
          </GlassCard>

          <GlassCard className="lg:col-span-3 p-5 space-y-3">
            <h2 className="text-[14px] font-medium text-white">
              Recent Execution History
            </h2>
            {data && data.recent_actions.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[12px]">
                  <thead>
                    <tr className="border-b border-white/8 text-zinc-500">
                      <th className="py-1.5 pr-3 font-medium">When</th>
                      <th className="py-1.5 pr-3 font-medium">Action</th>
                      <th className="py-1.5 pr-3 font-medium">Group</th>
                      <th className="py-1.5 pr-3 font-medium">Result</th>
                      <th className="py-1.5 pr-3 font-medium">Time</th>
                      <th className="py-1.5 font-medium">Source</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/5">
                    {data.recent_actions.map((a) => (
                      <tr key={a.id} className="text-zinc-300">
                        <td className="py-1.5 pr-3 text-[10px] text-zinc-500 whitespace-nowrap tabular-nums">
                          {a.date_local && a.time_local
                            ? `${a.date_local} ${a.time_local}`
                            : new Date(a.ts * 1000).toLocaleString()}
                        </td>
                        <td className="py-1.5 pr-3 capitalize text-white">{a.tool}</td>
                        <td className="py-1.5 pr-3 text-zinc-400">{a.category}</td>
                        <td className="py-1.5 pr-3">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                              a.status === "ok"
                                ? "bg-emerald-500/15 text-emerald-300"
                                : a.status === "cancelled" || a.status === "timeout"
                                ? "bg-amber-500/15 text-amber-300"
                                : a.status === "disabled" || a.status === "invalid_args"
                                ? "bg-zinc-500/15 text-zinc-300"
                                : "bg-rose-500/15 text-rose-300"
                            }`}
                          >
                            {a.status === "ok" ? "Done" : a.status.replace("_", " ")}
                          </span>
                        </td>
                        <td className="py-1.5 pr-3 tabular-nums text-zinc-400">{fmtMs(a.duration_ms)}</td>
                        <td className="py-1.5 text-zinc-400">{a.provider}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="py-8 text-center text-[12px] text-zinc-500">
                No actions run yet.
              </p>
            )}
          </GlassCard>
        </div>

        {/* Actions by Group */}
        {data && data.categories.length > 0 && (
          <GlassCard className="p-5 space-y-3">
            <h2 className="text-[14px] font-medium text-white">
              Actions by Category
            </h2>
            <div className="h-[200px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.categories} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid stroke="rgba(255,255,255,0.06)" strokeDasharray="3 3" />
                  <XAxis dataKey="category" tick={{ fill: "#a1a1aa", fontSize: 10 }} stroke="rgba(255,255,255,0.1)" />
                  <YAxis allowDecimals={false} tick={{ fill: "#71717a", fontSize: 11 }} stroke="rgba(255,255,255,0.1)" />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: "11px" }} />
                  <Bar dataKey="ok" stackId="a" name="Completed" fill="#34d399" isAnimationActive={false} />
                  <Bar dataKey="cancelled" stackId="a" name="Cancelled" fill="#fbbf24" isAnimationActive={false} />
                  <Bar dataKey="blocked" stackId="a" name="Blocked" fill="#94a3b8" isAnimationActive={false} />
                  <Bar dataKey="failed" stackId="a" name="Failed" fill="#fb7185" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </GlassCard>
        )}
        {/* Permanent Database Archive & CSV Export */}
        {data?.archive && (
          <GlassCard className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 text-[14px] font-medium text-white">
                <Database className="h-4 w-4 text-emerald-400" />
                Permanent Local Database Archive
              </div>
              <p className="text-[12px] text-zinc-400 tabular-nums">
                All historical rows are kept permanently for later analysis ({data.archive.total_rows.toLocaleString()} total rows · {data.archive.db_size_kb} KB). Charts show the latest window for speed while nothing is auto-deleted.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {(
                [
                  ["turn_metrics", "Step Timings"],
                  ["audit_logs", "Actions"],
                  ["session_messages", "Replies"],
                  ["api_usage", "API Usage"],
                ] as const
              ).map(([tbl, label]) => (
                <a
                  key={tbl}
                  href={`${getApiBase()}/api/analytics/export?table=${tbl}`}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-white/8 hover:bg-white/15 border border-white/10 text-zinc-200 transition"
                >
                  <Download className="h-3 w-3" /> {label} CSV
                </a>
              ))}
              <button
                type="button"
                onClick={() => setShowClearModal(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-rose-500/15 hover:bg-rose-500/25 border border-rose-400/30 text-rose-200 transition cursor-pointer"
              >
                <Trash2 className="h-3 w-3" /> Clear Database
              </button>
            </div>
          </GlassCard>
        )}

        {/* Safe Clear Database Warning Modal */}
        {showClearModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
            <div className="w-full max-w-md rounded-2xl bg-zinc-950 border border-rose-400/30 shadow-2xl p-5 space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2.5 text-rose-300">
                  <AlertTriangle className="h-5 w-5 shrink-0" />
                  <h3 className="text-[15px] font-semibold">
                    Clear Local Database?
                  </h3>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setShowClearModal(false);
                    setClearConfirmText("");
                  }}
                  className="text-zinc-500 hover:text-zinc-200 cursor-pointer"
                  aria-label="Close modal"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="rounded-xl bg-rose-500/10 border border-rose-400/20 p-3 text-[12px] text-rose-100 space-y-1.5">
                <p>
                  This permanently deletes your saved{" "}
                  <strong>chat replies, step timings, action history, and API usage logs</strong>{" "}
                  ({data?.archive?.total_rows.toLocaleString() ?? 0} total row(s)).
                </p>
                <p className="text-rose-200/80">
                  Export CSV backups first if you want to keep them. Your{" "}
                  <strong>Settings, Tool Permissions, and API keys stay completely safe</strong>.
                </p>
              </div>

              <label className="flex items-center gap-2 text-[12px] text-zinc-300 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={includeWorkspace}
                  onChange={(e) => setIncludeWorkspace(e.target.checked)}
                  className="accent-rose-400"
                />
                <span>Also delete saved memories, notes, to-dos &amp; reminders</span>
              </label>

              <div className="space-y-1.5">
                <label className="text-[11px] text-zinc-400">
                  Type <code className="text-rose-300 font-semibold">CLEAR</code> to confirm:
                </label>
                <input
                  type="text"
                  value={clearConfirmText}
                  onChange={(e) => setClearConfirmText(e.target.value)}
                  placeholder="CLEAR"
                  autoFocus
                  className="w-full rounded-lg bg-black/50 border border-white/15 px-3 py-2 text-[13px] text-white placeholder:text-zinc-600 focus:outline-none focus:border-rose-400/50"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => {
                    setShowClearModal(false);
                    setClearConfirmText("");
                  }}
                  className="px-4 py-1.5 rounded-full text-[12px] bg-white/8 hover:bg-white/14 text-zinc-200 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleClearDb}
                  disabled={clearConfirmText.trim().toUpperCase() !== "CLEAR" || clearing}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-[12px] font-semibold bg-rose-500 hover:bg-rose-400 text-white transition disabled:opacity-35 disabled:cursor-not-allowed cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  {clearing ? "Clearing…" : "Delete Permanently"}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
