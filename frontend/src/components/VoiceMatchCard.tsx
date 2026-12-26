"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Check, CheckCircle2, Fingerprint, Loader2, Mic, RotateCcw, ShieldCheck, Trash2, X, XCircle } from "lucide-react";
import { useAppVoice } from "@/components/AppDataProvider";
import { GlassCard } from "@/components/GlassCard";
import { getApiBase } from "@/hooks/types";

interface VoiceMatchStatus {
  enabled: boolean;
  sensitivity: "relaxed" | "balanced" | "strict";
  threshold_pct: number;
  enrolled: boolean;
  sample_count: number;
  target_samples: number;
  consistency_pct: number;
}

// Natural, wake-word-free calibration phrases (never accidentally wake Mama!)
const PHRASES = [
  "Today is a great day to get work done",
  "Please check the weather for this evening",
  "Open my calendar and play calm music",
];

type WizardPhase = "idle" | "listening" | "captured" | "done" | "error";

export function VoiceMatchCard({ compact = false }: { compact?: boolean }) {
  const voice = useAppVoice();
  const [status, setStatus] = useState<VoiceMatchStatus | null>(null);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [stepIdx, setStepIdx] = useState(0); // 0..2
  const [phase, setPhase] = useState<WizardPhase>("idle");
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{
    matched: boolean;
    similarity_pct: number;
    threshold_pct: number;
  } | null>(null);
  const abortRef = useRef(false);

  const load = useCallback(async () => {
    try {
      const r = await fetch(`${getApiBase()}/api/voice-match/status`);
      if (r.ok) setStatus((await r.json()) as VoiceMatchStatus);
    } catch {}
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const stopWizard = () => {
    abortRef.current = true;
    setWizardOpen(false);
    setPhase("idle");
    setError(null);
  };

  // OK-Google-style continuous 3-step guided enrollment (auto-listens & auto-advances!)
  const runGuidedEnrollment = async () => {
    abortRef.current = false;
    setWizardOpen(true);
    setError(null);
    setTestResult(null);

    for (let i = 0; i < PHRASES.length; i++) {
      if (abortRef.current) return;
      setStepIdx(i);
      setPhase("listening");

      let attemptOk = false;
      for (let retry = 0; retry < 2 && !attemptOk; retry++) {
        if (abortRef.current) return;
        try {
          const url = `${getApiBase()}/api/voice-match/enroll${i === 0 ? "?reset=true" : ""}`;
          const r = await fetch(url, { method: "POST" });
          const data = await r.json();
          if (abortRef.current) return;
          if (!r.ok) {
            if (retry === 1) {
              setError(String(data?.detail || "Didn't catch clear speech — try speaking a bit louder."));
              setPhase("error");
              return;
            }
            // Brief retry on first soft/missed attempt
            setError("Didn't catch that — try saying the phrase again.");
            await new Promise((res) => setTimeout(res, 700));
            setError(null);
          } else {
            attemptOk = true;
            setError(null);
            setPhase("captured");
            await load();
            await new Promise((res) => setTimeout(res, 650));
          }
        } catch {
          setError("Could not reach local assistant service.");
          setPhase("error");
          return;
        }
      }
    }

    if (!abortRef.current) {
      setPhase("done");
      await load();
      window.setTimeout(() => {
        setWizardOpen(false);
        setPhase("idle");
      }, 1500);
    }
  };

  const runTest = async () => {
    setError(null);
    setTestResult(null);
    setTesting(true);
    try {
      const r = await fetch(`${getApiBase()}/api/voice-match/test`, { method: "POST" });
      const data = await r.json();
      if (!r.ok) {
        setError(String(data?.detail || "Could not test voice."));
      } else {
        setTestResult({
          matched: Boolean(data.matched),
          similarity_pct: Number(data.similarity_pct || 0),
          threshold_pct: Number(data.threshold_pct || 80),
        });
      }
    } catch {
      setError("Could not reach local assistant service.");
    } finally {
      setTesting(false);
    }
  };

  const updatePref = async (patch: Record<string, unknown>) => {
    setError(null);
    try {
      const r = await fetch(`${getApiBase()}/api/settings`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      if (r.ok) await load();
    } catch {
      setError("Could not save setting.");
    }
  };

  const resetProfile = async () => {
    setError(null);
    setTestResult(null);
    try {
      await fetch(`${getApiBase()}/api/voice-match`, { method: "DELETE" });
      await load();
    } catch {}
  };

  const ringScale = 1 + Math.min(0.45, voice.audioLevel * 1.6);

  const inner = (
    <div className={compact ? "space-y-3" : "space-y-4"}>
      {/* Clean Header Row */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5 min-w-0 flex-1">
          <div className="h-8 w-8 rounded-full bg-violet-500/15 border border-violet-400/25 flex items-center justify-center shrink-0">
            <Fingerprint className="h-4 w-4 text-violet-300" />
          </div>
          <div className="min-w-0">
            <h3 className={compact ? "text-[13px] font-semibold text-white" : "text-[15px] font-semibold text-white"}>
              Voice Match
              <span className="ml-2 text-[10px] font-normal px-2 py-0.5 rounded-full bg-white/6 border border-white/10 text-zinc-400 align-middle">
                Optional · Offline
              </span>
            </h3>
            <p className="text-[11.5px] text-zinc-400 mt-0.5">
              {status?.enrolled
                ? `Active on your voice (${status.consistency_pct}% match quality) — ignores TV & other speakers.`
                : "Teach Mama your voice in 10 seconds — just like \"Hey Google\" Voice Match."}
            </p>
          </div>
        </div>

        <button
          type="button"
          role="switch"
          disabled={!status?.enrolled}
          aria-checked={Boolean(status?.enabled && status?.enrolled)}
          onClick={() => updatePref({ voice_match_enabled: !status?.enabled })}
          className={`h-5 w-9 rounded-full p-0.5 transition cursor-pointer shrink-0 mt-1 disabled:opacity-30 ${
            status?.enabled && status?.enrolled ? "bg-violet-500" : "bg-white/15"
          }`}
        >
          <span
            className={`block h-4 w-4 rounded-full bg-white transition-transform ${
              status?.enabled && status?.enrolled ? "translate-x-4" : "translate-x-0"
            }`}
          />
        </button>
      </div>

      {/* Guided OK-Google-Style Flow OR Clean Summary Bar */}
      {wizardOpen ? (
        <div className="relative rounded-2xl bg-black/50 border border-violet-400/25 p-5 text-center space-y-4 overflow-hidden">
          <button
            type="button"
            onClick={stopWizard}
            className="absolute top-3 right-3 p-1 rounded-full text-zinc-400 hover:text-white hover:bg-white/10 cursor-pointer"
            aria-label="Cancel Voice Match setup"
          >
            <X className="h-4 w-4" />
          </button>

          {/* Step Dots */}
          <div className="flex items-center justify-center gap-2">
            {PHRASES.map((_, idx) => {
              const done = phase === "done" || idx < stepIdx || (idx === stepIdx && phase === "captured");
              const cur = idx === stepIdx && phase === "listening";
              return (
                <span
                  key={idx}
                  className={`h-2 rounded-full transition-all duration-300 ${
                    done
                      ? "w-6 bg-emerald-400"
                      : cur
                      ? "w-8 bg-violet-400 animate-pulse"
                      : "w-2 bg-white/15"
                  }`}
                />
              );
            })}
          </div>

          {/* Pulsing Google-style Mic Orb */}
          <div className="relative mx-auto h-20 w-20 flex items-center justify-center">
            {phase === "listening" && (
              <span
                className="absolute inset-0 rounded-full bg-violet-500/25 transition-transform duration-75"
                style={{ transform: `scale(${ringScale})` }}
              />
            )}
            <div
              className={`relative h-14 w-14 rounded-full flex items-center justify-center border transition ${
                phase === "done" || phase === "captured"
                  ? "bg-emerald-500/25 border-emerald-400/50 text-emerald-300"
                  : phase === "error"
                  ? "bg-rose-500/20 border-rose-400/40 text-rose-300"
                  : "bg-violet-500/25 border-violet-400/50 text-white"
              }`}
            >
              {phase === "done" || phase === "captured" ? (
                <Check className="h-6 w-6" />
              ) : phase === "error" ? (
                <XCircle className="h-6 w-6" />
              ) : (
                <Mic className="h-6 w-6" />
              )}
            </div>
          </div>

          {/* Big Clear Prompt */}
          {phase === "done" ? (
            <div className="space-y-1">
              <p className="text-[15px] font-semibold text-emerald-300">Voice Match is ready!</p>
              <p className="text-[11.5px] text-zinc-400">Stored privately on this PC (~1 KB).</p>
            </div>
          ) : phase === "error" ? (
            <div className="space-y-3">
              <p className="text-[12px] text-rose-300">{error}</p>
              <button
                type="button"
                onClick={runGuidedEnrollment}
                className="px-4 py-1.5 rounded-full text-[12px] font-medium bg-white text-zinc-950 hover:bg-zinc-200 cursor-pointer"
              >
                Try Again
              </button>
            </div>
          ) : (
            <div className="space-y-1.5">
              <p className="text-[10.5px] uppercase tracking-wider text-zinc-400 font-medium">
                Phrase {stepIdx + 1} of {PHRASES.length} ·{" "}
                {phase === "captured" ? "Got it!" : "Speak naturally"}
              </p>
              <p className="text-[15px] sm:text-[16px] font-medium text-white">
                &ldquo;{PHRASES[stepIdx]}&rdquo;
              </p>
              {error && <p className="text-[11px] text-amber-300 pt-1">{error}</p>}
            </div>
          )}
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl bg-black/35 border border-white/8 px-3.5 py-2.5">
          <div className="flex items-center gap-2">
            {status?.enrolled ? (
              <span className="inline-flex items-center gap-1.5 text-[11.5px] text-emerald-300 font-medium">
                <CheckCircle2 className="h-3.5 w-3.5" /> Trained &amp; ready
              </span>
            ) : (
              <span className="text-[11.5px] text-zinc-400">
                Not set up yet — works for everyone&rsquo;s voice
              </span>
            )}
          </div>

          <div className="flex items-center gap-1.5 flex-wrap">
            {status?.enrolled ? (
              <>
                <div className="inline-flex rounded-full bg-black/40 border border-white/8 p-0.5 gap-0.5 mr-1">
                  {(
                    [
                      ["relaxed", "Relaxed"],
                      ["balanced", "Balanced"],
                      ["strict", "Strict"],
                    ] as const
                  ).map(([val, lbl]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => updatePref({ voice_match_sensitivity: val })}
                      className={`px-2 py-0.5 rounded-full text-[10px] font-medium transition cursor-pointer ${
                        (status?.sensitivity ?? "balanced") === val
                          ? "bg-white/15 text-white"
                          : "text-zinc-400 hover:text-zinc-200"
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  onClick={runTest}
                  disabled={testing}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] bg-violet-500/15 hover:bg-violet-500/25 border border-violet-400/30 text-violet-200 cursor-pointer disabled:opacity-50"
                >
                  {testing ? <Loader2 className="h-3 w-3 animate-spin" /> : <ShieldCheck className="h-3 w-3" />}
                  {testing ? "Listening…" : "Test"}
                </button>
                <button
                  type="button"
                  onClick={runGuidedEnrollment}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] bg-white/8 hover:bg-white/14 border border-white/10 text-zinc-200 cursor-pointer"
                >
                  <RotateCcw className="h-3 w-3" /> Retrain
                </button>
                <button
                  type="button"
                  onClick={resetProfile}
                  className="p-1.5 rounded-full text-rose-300 hover:bg-rose-500/15 cursor-pointer"
                  title="Remove Voice Match profile"
                  aria-label="Remove Voice Match profile"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={runGuidedEnrollment}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[11.5px] font-medium bg-white text-zinc-950 hover:bg-zinc-200 cursor-pointer"
              >
                <Mic className="h-3.5 w-3.5" /> Set up Voice Match
              </button>
            )}
          </div>
        </div>
      )}

      {!wizardOpen && testing && (
        <div className="rounded-xl bg-violet-500/10 border border-violet-400/25 px-3.5 py-2.5 space-y-1.5">
          <div className="flex items-center justify-between text-[11.5px] text-violet-200">
            <span className="inline-flex items-center gap-2 font-medium">
              <span className="h-2 w-2 rounded-full bg-violet-400 animate-pulse" />
              Listening… say: &ldquo;Testing my voice now&rdquo;
            </span>
          </div>
          <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
            <div
              className="h-full bg-emerald-400 transition-all duration-75"
              style={{ width: `${Math.min(100, Math.max(3, Math.round(voice.audioLevel * 220)))}%` }}
            />
          </div>
        </div>
      )}

      {!wizardOpen && testResult && (
        <div
          className={`flex items-center gap-1.5 text-[11.5px] tabular-nums ${
            testResult.matched ? "text-emerald-300" : "text-rose-300"
          }`}
        >
          {testResult.matched ? <CheckCircle2 className="h-3.5 w-3.5" /> : <XCircle className="h-3.5 w-3.5" />}
          <span>
            {testResult.matched
              ? `Recognized your voice (${testResult.similarity_pct}% match)`
              : `Didn't match (${testResult.similarity_pct}% · needs ≥ ${testResult.threshold_pct}%)`}
          </span>
        </div>
      )}

      {!wizardOpen && error && <p className="text-[11px] text-rose-300">{error}</p>}
    </div>
  );

  if (compact) {
    return <div className="rounded-2xl bg-white/[0.03] border border-white/8 p-4">{inner}</div>;
  }
  return <GlassCard className="p-5">{inner}</GlassCard>;
}
