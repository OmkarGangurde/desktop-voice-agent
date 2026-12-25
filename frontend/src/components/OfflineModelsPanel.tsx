"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Cpu, Download, Mic, Trash2, Volume2 } from "lucide-react";
import { getApiBase } from "@/hooks/types";

interface JobInfo {
  key: string;
  status: "idle" | "running" | "done" | "error";
  progress_pct: number;
  message: string;
  error?: string | null;
}

interface PiperVoice {
  id: string;
  name: string;
  lang: string;
  size_mb: number;
  installed: boolean;
}

interface SetupStatus {
  ollama_installed: boolean;
  ollama_running: boolean;
  ollama_models: string[];
  has_recommended_llm: boolean;
  winget_available: boolean;
  whisper_base_present: boolean;
  piper_voices: PiperVoice[];
  piper_installed_count: number;
  jobs: Record<string, JobInfo>;
}

export function OfflineModelsPanel({ compact = false }: { compact?: boolean }) {
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const resp = await fetch(`${getApiBase()}/api/setup/status`);
      if (!resp.ok) return;
      const data = (await resp.json()) as SetupStatus;
      setStatus(data);
    } catch {
      // Sidecar may still be warming up
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const anyRunning = Object.values(status?.jobs ?? {}).some((j) => j.status === "running");

  useEffect(() => {
    if (!anyRunning) return;
    const t = window.setInterval(load, 1000);
    return () => window.clearInterval(t);
  }, [anyRunning, load]);

  const startOllama = async () => {
    setErr(null);
    const resp = await fetch(`${getApiBase()}/api/setup/install-ollama`, { method: "POST" });
    if (!resp.ok) setErr("Could not start Ollama installer.");
    load();
  };

  const startWhisper = async () => {
    setErr(null);
    const resp = await fetch(`${getApiBase()}/api/setup/download-whisper`, { method: "POST" });
    if (!resp.ok) setErr("Could not start Whisper download.");
    load();
  };

  const startPiper = async (id: string) => {
    setErr(null);
    const resp = await fetch(`${getApiBase()}/api/setup/download-piper/${id}`, { method: "POST" });
    if (!resp.ok) setErr("Could not start offline voice download.");
    load();
  };

  const removePiper = async (id: string) => {
    await fetch(`${getApiBase()}/api/setup/piper/${id}`, { method: "DELETE" });
    load();
  };

  const ollamaJob = status?.jobs?.ollama;
  const whisperJob = status?.jobs?.["whisper:base"];

  return (
    <div className={compact ? "space-y-3" : "space-y-4"}>
      <div className="rounded-xl bg-amber-500/8 border border-amber-400/20 px-3 py-2 text-[11px] text-amber-200/95 flex items-start gap-2">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-300" />
        <span>
          <strong>Optional offline downloads:</strong> Internet is required once to download these files. Afterward Mama listens, thinks, and speaks <strong>100% offline</strong>.
        </span>
      </div>

      {err && <p className="text-[11px] text-rose-300">{err}</p>}

      {/* Local AI (Ollama + llama3.2:3b) */}
      <div className="rounded-xl bg-black/35 border border-white/8 p-3.5 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Cpu className="h-4 w-4 text-sky-400 shrink-0" />
            <div>
              <p className="text-[13px] font-medium text-white">
                Local AI — Ollama + llama3.2:3b{" "}
                <span className="text-[11px] font-normal text-zinc-400">(~2.5 GB total)</span>
              </p>
              <p className="text-[11px] text-zinc-400">
                {status?.has_recommended_llm
                  ? `Installed & ready offline (${status.ollama_models.join(", ")})`
                  : status?.ollama_installed
                  ? "Ollama installed — click to pull llama3.2:3b (~2.0 GB)"
                  : "Free private offline AI (auto-installs via winget + pulls model)"}
              </p>
            </div>
          </div>

          {status?.has_recommended_llm ? (
            <span className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-400/25 text-emerald-300">
              <CheckCircle2 className="h-3 w-3" /> Ready
            </span>
          ) : (
            <button
              type="button"
              onClick={startOllama}
              disabled={ollamaJob?.status === "running"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-white text-zinc-950 hover:bg-zinc-200 disabled:opacity-50 cursor-pointer"
            >
              <Download className="h-3 w-3" />
              {ollamaJob?.status === "running"
                ? `${Math.round(ollamaJob.progress_pct)}%`
                : "Install Local AI"}
            </button>
          )}
        </div>
        {ollamaJob && (ollamaJob.status === "running" || ollamaJob.status === "error") && (
          <div className="space-y-1">
            <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-300 ${
                  ollamaJob.status === "error" ? "bg-rose-400" : "bg-sky-400"
                }`}
                style={{ width: `${Math.max(4, ollamaJob.progress_pct)}%` }}
              />
            </div>
            <p className={`text-[10px] ${ollamaJob.status === "error" ? "text-rose-300" : "text-zinc-400"}`}>
              {ollamaJob.status === "error" ? ollamaJob.error || ollamaJob.message : ollamaJob.message}
            </p>
          </div>
        )}
      </div>

      {/* Offline Speech-to-Text (Faster-Whisper base) */}
      <div className="rounded-xl bg-black/35 border border-white/8 p-3.5 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Mic className="h-4 w-4 text-violet-400 shrink-0" />
            <div>
              <p className="text-[13px] font-medium text-white">
                Offline Speech Recognition{" "}
                <span className="text-[11px] font-normal text-zinc-400">(Whisper base · ~145 MB)</span>
              </p>
              <p className="text-[11px] text-zinc-400">
                {status?.whisper_base_present
                  ? "Pre-downloaded & ready offline"
                  : "Pre-download now so first voice command is instant offline"}
              </p>
            </div>
          </div>
          {status?.whisper_base_present ? (
            <span className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-400/25 text-emerald-300">
              <CheckCircle2 className="h-3 w-3" /> Ready
            </span>
          ) : (
            <button
              type="button"
              onClick={startWhisper}
              disabled={whisperJob?.status === "running"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium bg-white/12 hover:bg-white/20 border border-white/12 text-white disabled:opacity-50 cursor-pointer"
            >
              <Download className="h-3 w-3" />
              {whisperJob?.status === "running" ? "Downloading…" : "Download"}
            </button>
          )}
        </div>
        {whisperJob && whisperJob.status === "error" && (
          <p className="text-[10px] text-rose-300">{whisperJob.error || whisperJob.message}</p>
        )}
      </div>

      {/* Offline Voice Packs (Piper .onnx — EN / HI / MR / TE) */}
      <div className="space-y-2">
        <div className="flex items-center gap-2 text-[12px] font-medium text-zinc-200">
          <Volume2 className="h-3.5 w-3.5 text-emerald-400" />
          <span>Offline Voice Packs (Piper ONNX — auto-used when internet is off)</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {(status?.piper_voices ?? []).map((v) => {
            const job = status?.jobs?.[`piper:${v.id}`];
            const running = job?.status === "running";
            return (
              <div key={v.id} className="rounded-xl bg-black/35 border border-white/8 p-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-[12px] font-medium text-white truncate">{v.name}</p>
                    <p className="text-[10px] text-zinc-400 tabular-nums">
                      {v.size_mb} MB · {v.installed ? "Ready offline" : "Not downloaded"}
                    </p>
                  </div>
                  {v.installed ? (
                    <div className="flex items-center gap-1 shrink-0">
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
                  ) : (
                    <button
                      type="button"
                      onClick={() => startPiper(v.id)}
                      disabled={running}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[10px] font-medium bg-white/12 hover:bg-white/20 border border-white/10 text-white disabled:opacity-50 cursor-pointer shrink-0"
                    >
                      <Download className="h-2.5 w-2.5" />
                      {running ? `${Math.round(job.progress_pct)}%` : "Download"}
                    </button>
                  )}
                </div>
                {job && (running || job.status === "error") && (
                  <div className="space-y-1">
                    <div className="h-1 w-full rounded-full bg-white/10 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${job.status === "error" ? "bg-rose-400" : "bg-emerald-400"}`}
                        style={{ width: `${Math.max(4, job.progress_pct)}%` }}
                      />
                    </div>
                    <p className={`text-[9px] truncate ${job.status === "error" ? "text-rose-300" : "text-zinc-400"}`}>
                      {job.status === "error" ? job.error || job.message : job.message}
                    </p>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
