"use client";

import React, { useState } from "react";
import { motion } from "framer-motion";
import {
  Cpu,
  Mic,
  MicOff,
  Send,
  Trash2,
  Zap,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ApiKeyReminderModal } from "@/components/ApiKeyReminderModal";
import { GlassCard } from "@/components/GlassCard";
import { useAppSettings, useAppVoice } from "@/components/AppDataProvider";

export default function HomePage() {
  const voice = useAppVoice();
  const { settings, hardware, refreshAll } = useAppSettings();
  const [draft, setDraft] = useState("");

  // Re-check Ollama once shortly after mount to avoid startup race showing "Offline"
  React.useEffect(() => {
    if (hardware && !hardware.ollama.reachable) {
      const t = window.setTimeout(() => {
        refreshAll(true).catch(() => {});
      }, 4000);
      return () => window.clearTimeout(t);
    }
  }, [hardware?.ollama.reachable, refreshAll]);

  const effectiveSettings = voice.liveSettings ?? settings;
  const reduced = Boolean(effectiveSettings?.reduced_motion);
  const orbActive =
    voice.state === "listening" ||
    voice.state === "thinking" ||
    voice.state === "speaking";

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft.trim()) return;
    voice.sendText(draft, true);
    setDraft("");
  };

  return (
    <AppShell
      connected={voice.connected}
      tierLabel={hardware?.effective_tier ?? null}
    >
      <div className="flex flex-col items-center gap-7 pt-2">
        {/* Central Apple-style Ambient Reactive Orb */}
        <div className="relative flex flex-col items-center justify-center py-4">
          <motion.button
            type="button"
            onClick={() =>
              voice.state === "listening"
                ? voice.pttStop()
                : voice.state === "speaking"
                ? voice.bargeIn()
                : voice.pttStart()
            }
            animate={
              reduced
                ? undefined
                : orbActive
                ? { scale: [1, 1.09, 1] }
                : { scale: [1, 1.025, 1] }
            }
            transition={{
              duration: orbActive ? 1.4 : 4.2,
              repeat: Infinity,
              ease: "easeInOut",
            }}
            className="relative h-40 w-40 rounded-full cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400/60"
            aria-label={orbActive ? "Stop or interrupt" : "Start listening"}
          >
            <span
              className={`absolute inset-0 rounded-full blur-2xl transition-opacity duration-500 ${
                voice.state === "speaking"
                  ? "bg-emerald-500/35 opacity-95"
                  : voice.state === "thinking"
                  ? "bg-violet-500/40 opacity-95"
                  : voice.state === "listening"
                  ? "bg-sky-500/45 opacity-100"
                  : "bg-sky-500/20 opacity-70"
              }`}
            />
            <span
              className={`relative flex h-full w-full items-center justify-center rounded-full border border-white/20 shadow-[inset_0_2px_20px_rgba(255,255,255,0.22),0_25px_60px_-15px_rgba(0,0,0,0.85)] ${
                voice.state === "speaking"
                  ? "bg-gradient-to-br from-emerald-400/80 via-teal-500/65 to-zinc-950"
                  : voice.state === "thinking"
                  ? "bg-gradient-to-br from-violet-400/85 via-indigo-500/65 to-zinc-950"
                  : voice.state === "listening"
                  ? "bg-gradient-to-br from-sky-300/90 via-blue-500/70 to-zinc-950"
                  : "bg-gradient-to-br from-zinc-700/80 via-zinc-900 to-black"
              }`}
            >
              {voice.state === "listening" || voice.state === "speaking" ? (
                <MicOff className="h-7 w-7 text-white/90" />
              ) : (
                <Mic className="h-7 w-7 text-white/90" />
              )}
            </span>
          </motion.button>

          <p className="mt-5 text-[13px] text-zinc-400">
            {voice.state === "listening"
              ? voice.statusMessage || "Listening… auto-sends when you pause"
              : voice.state === "speaking"
              ? "Speaking… talk or tap orb to interrupt"
              : voice.state === "thinking"
              ? `Thinking with ${voice.providerLabel || "auto router"}…`
              : voice.state === "error"
              ? "Action needed — see below"
              : effectiveSettings?.wake_word_enabled !== false
              ? 'Say "Mama…" to activate (EN / हिन्दी / मराठी / తెలుగు)'
              : effectiveSettings?.hands_free_enabled !== false
              ? "Hands-free active — just speak (auto-stops on pause)"
              : `Press ${effectiveSettings?.hotkey || "Ctrl+Space"} or tap orb to speak`}
          </p>
          {voice.state === "error" && voice.statusMessage && (
            <div className="mt-2 max-w-md text-center rounded-xl bg-rose-500/10 border border-rose-400/25 px-3 py-2 text-[12px] text-rose-200">
              {voice.statusMessage}
            </div>
          )}
        </div>

        {/* Glanceable Telemetry Chips */}
        <div className="flex flex-wrap items-center justify-center gap-2.5">
          <div className="glass-surface rounded-full px-3.5 py-1.5 flex items-center gap-2 text-[12px] text-zinc-300">
            <Cpu className="h-3.5 w-3.5 text-sky-400" />
            <span className="tabular-nums">
              {hardware?.gpu.detected
                ? `${hardware.gpu.name?.replace("NVIDIA GeForce ", "")}${
                    hardware.ollama.vram_used_mb
                      ? ` · ${(hardware.ollama.vram_used_mb / 1024).toFixed(1)}/${Math.round(
                          hardware.gpu.vram_total_mb / 1024
                        )} GB`
                      : ` · ${Math.round(hardware.gpu.vram_total_mb / 1024)} GB`
                  }${
                    hardware.ollama.gpu_processor
                      ? ` · ${hardware.ollama.gpu_processor}`
                      : ""
                  }`
                : `${hardware?.ram_total_gb ?? "—"} GB RAM · CPU`}
            </span>
          </div>
          <div className="glass-surface rounded-full px-3.5 py-1.5 flex items-center gap-2 text-[12px] text-zinc-300">
            <Zap className="h-3.5 w-3.5 text-emerald-400" />
            <span className="tabular-nums">
              {voice.lastLatencyMs !== null
                ? `${Math.round(voice.lastLatencyMs)} ms TTFT`
                : `${hardware?.recommended_stt_model ?? "base.en"} int8`}
            </span>
          </div>
          <div className="glass-surface rounded-full px-3.5 py-1.5 text-[12px] text-zinc-300">
            Ollama:{" "}
            <span
              className={
                hardware?.ollama.reachable ? "text-emerald-400" : "text-zinc-500"
              }
            >
              {hardware?.ollama.reachable ? "Online" : "Offline"}
            </span>
          </div>
        </div>

        {/* Conversation Feed & Quick Prompt */}
        <GlassCard className="w-full max-w-2xl p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between px-1">
            <span className="text-[12px] font-medium text-zinc-400">
              Live Session
            </span>
            {voice.messages.length > 0 && (
              <button
                type="button"
                onClick={voice.clearMessages}
                className="inline-flex items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-200 transition cursor-pointer"
              >
                <Trash2 className="h-3 w-3" /> Clear
              </button>
            )}
          </div>

          <div className="min-h-[160px] max-h-[300px] overflow-y-auto space-y-2.5 pr-1">
            {voice.messages.length === 0 ? (
              <div className="h-[150px] flex flex-col items-center justify-center text-center text-zinc-500 text-[13px] gap-1">
                <p>Ready when you are.</p>
                <p className="text-[11px] text-zinc-600">
                  Add your Gemini key in Settings, or use free Local Ollama offline.
                </p>
              </div>
            ) : (
              voice.messages.map((m) => (
                <div
                  key={m.id}
                  className={`flex ${
                    m.role === "user" ? "justify-end" : "justify-start"
                  }`}
                >
                  <div
                    className={`max-w-[82%] rounded-2xl px-3.5 py-2 text-[13px] leading-relaxed ${
                      m.role === "user"
                        ? "bg-sky-500/20 border border-sky-400/25 text-sky-50"
                        : "bg-white/6 border border-white/10 text-zinc-100"
                    }`}
                  >
                    <p className="whitespace-pre-wrap">{m.content}</p>
                    {m.role === "assistant" && (m.provider || m.latencyMs) && (
                      <div className="mt-1 flex items-center gap-2 text-[10px] text-zinc-400 tabular-nums">
                        {m.provider && <span className="capitalize">{m.provider}</span>}
                        {m.latencyMs ? <span>{Math.round(m.latencyMs)} ms</span> : null}
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          <form
            onSubmit={handleSubmit}
            className="flex items-center gap-2 rounded-full bg-black/40 border border-white/10 pl-4 pr-1.5 py-1.5 focus-within:border-sky-400/40 transition"
          >
            <input
              type="text"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Type a prompt or press Ctrl+Space to speak…"
              className="flex-1 bg-transparent text-[13px] text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!draft.trim() || !voice.connected}
              className="h-8 w-8 rounded-full bg-white text-zinc-950 flex items-center justify-center disabled:opacity-35 hover:bg-zinc-200 transition cursor-pointer disabled:cursor-not-allowed"
              aria-label="Send prompt"
            >
              <Send className="h-3.5 w-3.5" />
            </button>
          </form>
        </GlassCard>
      </div>
      <ApiKeyReminderModal />
    </AppShell>
  );
}
