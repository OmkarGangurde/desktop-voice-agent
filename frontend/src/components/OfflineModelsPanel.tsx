"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  Loader2,
  Mic,
  Pause,
  Play,
  RefreshCw,
  Trash2,
  Volume2,
} from "lucide-react";
import { useAppVoice } from "@/components/AppDataProvider";
import { getApiBase } from "@/hooks/types";

interface JobInfo {
  key: string;
  status: "idle" | "running" | "paused" | "done" | "error";
  progress_pct: number;
  message: string;
  error?: string | null;
  bytes_done?: number;
  bytes_total?: number;
  speed_mbps?: number;
}

interface PiperVoice {
  id: string;
  name: string;
  lang: string;
  gender?: string;
  tier?: string;
  size_mb: number;
  installed: boolean;
  partial_bytes?: number;
}

interface SetupStatus {
  ollama_installed: boolean;
  ollama_running: boolean;
  ollama_models: string[];
  has_recommended_llm: boolean;
  winget_available: boolean;
  whisper_base_present: boolean;
  whisper_partial_bytes?: number;
  wakeword_model_present?: boolean;
  wakeword_model_path?: string | null;
  piper_voices: PiperVoice[];
  piper_installed_count: number;
  jobs: Record<string, JobInfo>;
}

function fmtSize(bytes?: number): string {
  if (!bytes || bytes <= 0) return "0 MB";
  if (bytes >= 1073741824) return `${(bytes / 1073741824).toFixed(2)} GB`;
  return `${(bytes / 1048576).toFixed(1)} MB`;
}

export function OfflineModelsPanel({ compact = false }: { compact?: boolean }) {
  const voice = useAppVoice();
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const resp = await fetch(`${getApiBase()}/api/setup/status`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = (await resp.json()) as SetupStatus;
      setStatus(data);
      setConnecting(false);
    } catch {
      setConnecting(true);
    }
  }, []);

  // Load on mount AND immediately re-fetch when sidecar finishes booting (Offline -> Live)!
  useEffect(() => {
    load();
  }, [load, voice.connected]);

  // Retry every 2s while sidecar is still warming up so Voice Packs never stay blank
  useEffect(() => {
    if (status) return;
    const t = window.setInterval(load, 2000);
    return () => window.clearInterval(t);
  }, [status, load]);

  // Auto-recheck every 2.5s when Ollama is installed locally but still waking up
  useEffect(() => {
    if (!status || !status.ollama_installed || status.ollama_running) return;
    const t = window.setInterval(load, 2500);
    return () => window.clearInterval(t);
  }, [status, load]);

  const anyRunning = Object.values(status?.jobs ?? {}).some((j) => j.status === "running");

  useEffect(() => {
    if (!anyRunning) return;
    const t = window.setInterval(load, 600);
    return () => window.clearInterval(t);
  }, [anyRunning, load]);

  const runAction = async (key: string, fn: () => Promise<Response>, failMsg: string) => {
    setErr(null);
    setBusyKey(key);
    try {
      const resp = await fn();
      if (!resp.ok) {
        let detail = failMsg;
        try {
          const b = await resp.json();
          if (b?.detail) detail = String(b.detail);
        } catch {}
        setErr(detail);
      }
    } catch {
      setErr("Local assistant service is starting or unreachable. Please retry in a few seconds.");
    } finally {
      setBusyKey(null);
      load();
    }
  };

  const startOllama = () =>
    runAction("ollama", () => fetch(`${getApiBase()}/api/setup/install-ollama`, { method: "POST" }), "Could not start Ollama installer.");

  const wakeOllamaOnly = () =>
    runAction("ollama-start", () => fetch(`${getApiBase()}/api/setup/start-ollama`, { method: "POST" }), "Could not start Ollama service.");

  const startWhisper = () =>
    runAction("whisper:base", () => fetch(`${getApiBase()}/api/setup/download-whisper`, { method: "POST" }), "Could not start Whisper download.");

  const startPiper = (id: string) =>
    runAction(`piper:${id}`, () => fetch(`${getApiBase()}/api/setup/download-piper/${id}`, { method: "POST" }), "Could not start offline voice download.");

  const pauseJob = (key: string) =>
    runAction(
      key,
      () =>
        fetch(`${getApiBase()}/api/setup/jobs/pause`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ key }),
        }),
      "Could not pause download."
    );

  const removePiper = (id: string) =>
    runAction(`piper:${id}`, () => fetch(`${getApiBase()}/api/setup/piper/${id}`, { method: "DELETE" }), "Could not remove voice pack.");

  const useOfflineVoice = (id: string) =>
    runAction(
      `use:${id}`,
      () =>
        fetch(`${getApiBase()}/api/settings`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tts_engine: "piper", tts_voice: id }),
        }),
      "Could not activate offline voice."
    );

  const ollamaJob = status?.jobs?.ollama;
  const whisperJob = status?.jobs?.["whisper:base"];
  const installedLangs = new Set(
    (status?.piper_voices ?? []).filter((v) => v.installed).map((v) => v.lang)
  );

  const renderProgress = (job: JobInfo | undefined, accentClass: string) => {
    if (!job || (job.status !== "running" && job.status !== "paused" && job.status !== "error")) return null;
    const isErr = job.status === "error";
    const isPaused = job.status === "paused";
    const pct = Math.max(isErr || isPaused ? 0 : 3, Math.min(100, job.progress_pct || 0));
    return (
      <div className="space-y-1.5 pt-1">
        <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-300 ${
              isErr ? "bg-rose-400" : isPaused ? "bg-amber-400" : accentClass
            }`}
            style={{ width: `${pct}%` }}
          />
        </div>
        <div className="flex items-center justify-between gap-2 text-[10px]">
          <span className={isErr ? "text-rose-300 truncate" : isPaused ? "text-amber-200 truncate" : "text-zinc-300 truncate"}>
            {isErr ? job.error || job.message : job.message}
          </span>
          <span className="tabular-nums text-zinc-400 shrink-0">
            {job.bytes_total ? `${fmtSize(job.bytes_done)} / ${fmtSize(job.bytes_total)} · ` : ""}
            {Math.round(job.progress_pct || 0)}%
          </span>
        </div>
      </div>
    );
  };

  return (
    <div className={compact ? "space-y-3" : "space-y-4"}>
      <div className="rounded-xl bg-amber-500/8 border border-amber-400/20 px-3 py-2 text-[11px] text-amber-200/95 flex items-start gap-2">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-300" />
        <span>
          <strong>Resumable offline downloads:</strong> Internet is required once. You can <strong>Pause</strong> and <strong>Resume</strong> anytime — partial files are kept safely.
        </span>
      </div>

      {connecting && !status && (
        <div className="rounded-xl bg-sky-500/10 border border-sky-400/25 px-3 py-2 text-[11px] text-sky-200 flex items-center justify-between gap-2">
          <span className="flex items-center gap-2">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Connecting to local assistant service…
          </span>
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-white/10 hover:bg-white/20 text-[10px] cursor-pointer"
          >
            <RefreshCw className="h-2.5 w-2.5" /> Retry
          </button>
        </div>
      )}

      {err && (
        <div className="rounded-xl bg-rose-500/10 border border-rose-400/25 px-3 py-2 text-[11px] text-rose-200">
          {err}
        </div>
      )}

      {/* Local AI (Ollama + llama3.2:3b) */}
      <div className="rounded-xl bg-black/35 border border-white/8 p-3.5 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Cpu className="h-4 w-4 text-sky-400 shrink-0" />
            <div>
              <p className="text-[13px] font-medium text-white">
                Local AI — Ollama + llama3.2:3b{" "}
                <span className="text-[11px] font-normal text-zinc-400">(~4.0 GB total · 1b on &lt;12 GB RAM)</span>
              </p>
              <p className="text-[11px] text-zinc-400">
                {status?.has_recommended_llm
                  ? `Installed & ready offline (${status.ollama_models.join(", ")})`
                  : status?.ollama_installed && !status?.ollama_running
                  ? "Ollama is installed — starting service automatically (takes ~3s)…"
                  : status?.ollama_installed
                  ? "Ollama is running — click to download model (~2.0 GB, resumable)"
                  : "Free private offline AI — direct resumable download (~2.0 GB runtime + ~2.0 GB model)"}
              </p>
            </div>
          </div>

          {status?.has_recommended_llm ? (
            <span className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-400/25 text-emerald-300">
              <CheckCircle2 className="h-3 w-3" /> Ready
            </span>
          ) : status?.ollama_installed && !status?.ollama_running && ollamaJob?.status !== "running" ? (
            <button
              type="button"
              onClick={wakeOllamaOnly}
              disabled={busyKey === "ollama-start"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-sky-500/20 hover:bg-sky-500/30 border border-sky-400/30 text-sky-200 disabled:opacity-50 cursor-pointer"
            >
              {busyKey === "ollama-start" ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <Play className="h-3 w-3" />
              )}
              Start Ollama
            </button>
          ) : ollamaJob?.status === "running" ? (
            <button
              type="button"
              onClick={() => pauseJob("ollama")}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/30 text-amber-200 cursor-pointer"
            >
              <Pause className="h-3 w-3" /> Pause ({Math.round(ollamaJob.progress_pct)}%)
            </button>
          ) : (
            <button
              type="button"
              onClick={startOllama}
              disabled={busyKey === "ollama"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-white text-zinc-950 hover:bg-zinc-200 disabled:opacity-50 cursor-pointer"
            >
              {busyKey === "ollama" ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : ollamaJob?.status === "paused" || ollamaJob?.status === "error" ? (
                <Play className="h-3 w-3" />
              ) : (
                <Download className="h-3 w-3" />
              )}
              {ollamaJob?.status === "paused" ? "Resume" : ollamaJob?.status === "error" ? "Retry" : "Install Local AI"}
            </button>
          )}
        </div>
        {renderProgress(ollamaJob, "bg-sky-400")}
      </div>

      {/* Offline Speech-to-Text (Faster-Whisper base) */}
      <div className="rounded-xl bg-black/35 border border-white/8 p-3.5 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Mic className="h-4 w-4 text-violet-400 shrink-0" />
            <div>
              <p className="text-[13px] font-medium text-white">
                Offline Speech Recognition{" "}
                <span className="text-[11px] font-normal text-zinc-400">(Whisper base · ~141 MB)</span>
              </p>
              <p className="text-[11px] text-zinc-400">
                {status?.whisper_base_present
                  ? "Pre-downloaded & ready offline"
                  : whisperJob?.status === "paused"
                  ? "Paused — resume anytime from exact byte"
                  : "Resumable direct download for instant offline speech-to-text"}
              </p>
            </div>
          </div>
          {status?.whisper_base_present ? (
            <span className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-400/25 text-emerald-300">
              <CheckCircle2 className="h-3 w-3" /> Ready
            </span>
          ) : whisperJob?.status === "running" ? (
            <button
              type="button"
              onClick={() => pauseJob("whisper:base")}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/30 text-amber-200 cursor-pointer"
            >
              <Pause className="h-3 w-3" /> Pause ({Math.round(whisperJob.progress_pct)}%)
            </button>
          ) : (
            <button
              type="button"
              onClick={startWhisper}
              disabled={busyKey === "whisper:base"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-white/12 hover:bg-white/20 border border-white/12 text-white disabled:opacity-50 cursor-pointer"
            >
              {busyKey === "whisper:base" ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : whisperJob?.status === "paused" || whisperJob?.status === "error" ? (
                <Play className="h-3 w-3" />
              ) : (
                <Download className="h-3 w-3" />
              )}
              {whisperJob?.status === "paused" ? "Resume" : whisperJob?.status === "error" ? "Retry" : "Download"}
            </button>
          )}
        </div>
        {renderProgress(whisperJob, "bg-violet-400")}
      </div>

      {/* Offline Voice Packs (Piper .onnx — EN / HI / MR / TE) */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-[12px] font-medium text-zinc-200">
            <Volume2 className="h-3.5 w-3.5 text-emerald-400" />
            <span>Offline Voice Packs (Piper ONNX · Default Instant TTS, ~88 ms)</span>
          </div>
          {status && (
            <div className="flex items-center gap-1 text-[10px]">
              {(
                [
                  ["en", "EN"],
                  ["hi", "हिन्दी"],
                  ["mr", "मराठी"],
                  ["te", "తెలుగు"],
                ] as const
              ).map(([code, lbl]) => (
                <span
                  key={code}
                  className={`px-1.5 py-0.5 rounded-full border ${
                    installedLangs.has(code)
                      ? "bg-emerald-500/15 border-emerald-400/25 text-emerald-300"
                      : "bg-white/5 border-white/10 text-zinc-500"
                  }`}
                  title={
                    installedLangs.has(code)
                      ? `${lbl} ready 100% offline`
                      : `${lbl} uses Edge-TTS fallback until downloaded`
                  }
                >
                  {lbl} {installedLangs.has(code) ? "✓" : "↓"}
                </span>
              ))}
            </div>
          )}
        </div>
        {status && (
          <p className="text-[10px] text-zinc-500">
            Wake Word Engine:{" "}
            <strong className={status.wakeword_model_present ? "text-emerald-300" : "text-zinc-300"}>
              {status.wakeword_model_present
                ? "Custom mama.onnx Neural KWS (< 120 ms, < 0.5% CPU)"
                : "VAD + Whisper base fallback (add mama.onnx for < 120 ms KWS)"}
            </strong>
          </p>
        )}
        {!status ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="h-14 rounded-xl bg-white/5 border border-white/8 animate-pulse" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {status.piper_voices.map((v) => {
              const key = `piper:${v.id}`;
              const job = status.jobs?.[key];
              const running = job?.status === "running";
              const paused = job?.status === "paused";
              const isErr = job?.status === "error";
              return (
                <div key={v.id} className="rounded-xl bg-black/35 border border-white/8 p-3 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-[12px] font-medium text-white truncate">{v.name}</p>
                      <p className="text-[10px] text-zinc-400 tabular-nums">
                        {v.size_mb} MB{v.tier ? ` · ${v.tier}` : ""} ·{" "}
                        {v.installed ? "Ready offline" : paused ? "Paused (resumable)" : "Not downloaded"}
                      </p>
                    </div>
                    {v.installed ? (
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => useOfflineVoice(v.id)}
                          disabled={busyKey === `use:${v.id}`}
                          className="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/15 hover:bg-sky-500/25 border border-sky-400/25 text-sky-200 cursor-pointer"
                          title="Set as active offline voice"
                        >
                          Use
                        </button>
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-400/25 text-emerald-300">
                          Offline OK
                        </span>
                        <button
                          type="button"
                          onClick={() => removePiper(v.id)}
                          className="p-1 rounded-full text-rose-300 hover:bg-rose-500/15 cursor-pointer"
                          aria-label={`Remove ${v.name}`}
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    ) : running ? (
                      <button
                        type="button"
                        onClick={() => pauseJob(key)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[10px] font-medium bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/30 text-amber-200 cursor-pointer shrink-0"
                      >
                        <Pause className="h-2.5 w-2.5" />
                        Pause {Math.round(job.progress_pct)}%
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => startPiper(v.id)}
                        disabled={busyKey === key}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[10px] font-medium bg-white/12 hover:bg-white/20 border border-white/10 text-white disabled:opacity-50 cursor-pointer shrink-0"
                      >
                        {busyKey === key ? (
                          <Loader2 className="h-2.5 w-2.5 animate-spin" />
                        ) : paused || isErr ? (
                          <Play className="h-2.5 w-2.5" />
                        ) : (
                          <Download className="h-2.5 w-2.5" />
                        )}
                        {paused ? "Resume" : isErr ? "Retry" : "Download"}
                      </button>
                    )}
                  </div>
                  {renderProgress(job, "bg-emerald-400")}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
