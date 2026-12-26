"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Check,
  Cpu,
  Eye,
  EyeOff,
  FolderOpen,
  Globe,
  Info,
  KeyRound,
  Mic,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ApiKeyGuideModal, KEY_GUIDES, KeyGuideSpec } from "@/components/ApiKeyGuideModal";
import { GlassCard } from "@/components/GlassCard";
import { OfflineModelsPanel } from "@/components/OfflineModelsPanel";
import { VoiceMatchCard } from "@/components/VoiceMatchCard";
import { useAppSettings, useAppVoice } from "@/components/AppDataProvider";
import { getApiBase } from "@/hooks/types";

interface SearchKeyStatus {
  provider: string;
  label: string;
  configured: boolean;
  preview: string | null;
}

export default function OnboardingPage() {
  const router = useRouter();
  const voice = useAppVoice();
  const { settings, keys, hardware, refreshAll, saveKey, updateSettings } = useAppSettings();
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [geminiKey, setGeminiKey] = useState("");
  const [serperKey, setSerperKey] = useState("");
  const [tavilyKey, setTavilyKey] = useState("");
  const [revealed, setRevealed] = useState<Record<string, string>>({});
  const [searchKeys, setSearchKeys] = useState<SearchKeyStatus[]>([]);
  const [saving, setSaving] = useState(false);
  const [scanningMics, setScanningMics] = useState(false);
  const [activeGuide, setActiveGuide] = useState<KeyGuideSpec | null>(null);
  const [extConnected, setExtConnected] = useState(false);
  const [copiedPath, setCopiedPath] = useState(false);

  const loadSearchKeys = () => {
    fetch(`${getApiBase()}/api/search/keys`)
      .then((r) => r.json())
      .then((d) => {
        if (Array.isArray(d?.keys)) setSearchKeys(d.keys);
      })
      .catch(() => {});
  };

  const rescanMics = async () => {
    setScanningMics(true);
    try {
      await refreshAll(true);
    } finally {
      setScanningMics(false);
    }
  };

  const checkExt = () => {
    fetch(`${getApiBase()}/api/media/browser/status`)
      .then((r) => r.json())
      .then((d) => setExtConnected(Boolean(d?.connected)))
      .catch(() => {});
  };

  useEffect(() => {
    loadSearchKeys();
  }, []);

  // Auto-refresh live microphones (including newly paired Bluetooth earbuds) on Step 2
  useEffect(() => {
    if (step === 2) {
      rescanMics();
    } else if (step === 3) {
      checkExt();
      const id = window.setInterval(checkExt, 8000);
      return () => window.clearInterval(id);
    } else if (step === 4) {
      refreshAll(false);
      loadSearchKeys();
    }
  }, [step]);

  const geminiInfo = keys.find((k) => k.provider === "gemini");
  const serperInfo = searchKeys.find((k) => k.provider === "serper");
  const tavilyInfo = searchKeys.find((k) => k.provider === "tavily");

  const toggleReveal = async (kind: "gemini" | "serper" | "tavily") => {
    if (revealed[kind] !== undefined) {
      setRevealed((p) => {
        const next = { ...p };
        delete next[kind];
        return next;
      });
      return;
    }
    const url =
      kind === "gemini"
        ? `${getApiBase()}/api/keys/gemini/reveal`
        : `${getApiBase()}/api/search/keys/${kind}/reveal`;
    try {
      const data = await fetch(url).then((r) => r.json());
      if (data?.api_key) {
        setRevealed((p) => ({ ...p, [kind]: String(data.api_key) }));
      }
    } catch {}
  };

  const openExtFolder = async () => {
    const res = await fetch(`${getApiBase()}/api/system/open-extension-folder`, { method: "POST" }).then((r) => r.json());
    if (res?.copied_to_clipboard) {
      setCopiedPath(true);
      window.setTimeout(() => setCopiedPath(false), 2500);
    }
  };

  const selectMic = async (name: string | null) => {
    await updateSettings({ input_device_name: name });
  };

  const [verifyError, setVerifyError] = useState<string | null>(null);

  const finish = async () => {
    setSaving(true);
    setVerifyError(null);
    try {
      if (geminiKey.trim()) await saveKey("gemini", geminiKey.trim());
      if (serperKey.trim()) {
        await fetch(`${getApiBase()}/api/search/keys`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: "serper", api_key: serperKey.trim() }),
        });
      }
      if (tavilyKey.trim()) {
        await fetch(`${getApiBase()}/api/search/keys`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: "tavily", api_key: tavilyKey.trim() }),
        });
      }
      await updateSettings({ onboarding_completed: true });
      // Verify server-side readiness before unlocking the main dashboard
      const gateResp = await fetch(`${getApiBase()}/api/setup/gate`);
      if (gateResp.ok) {
        const gate = await gateResp.json();
        if (!gate?.complete) {
          const miss = Array.isArray(gate?.missing) && gate.missing.length > 0
            ? gate.missing.join(" · ")
            : "Please finish installing an AI model (or add a Gemini key) and an offline voice pack.";
          setVerifyError(miss);
          await updateSettings({ onboarding_completed: false });
          return;
        }
      }
      await refreshAll(true);
      router.push("/");
    } finally {
      setSaving(false);
    }
  };

  const selectedMic = settings?.input_device_name ?? null;
  const hasAnyDraft = Boolean(geminiKey.trim() || serperKey.trim() || tavilyKey.trim());
  const hasAnyConfigured = Boolean(geminiInfo?.configured || serperInfo?.configured || tavilyInfo?.configured);

  return (
    <AppShell connected={voice.connected} tierLabel={hardware?.effective_tier ?? null}>
      <div className="max-w-xl mx-auto space-y-6 py-4">
        <div className="text-center space-y-2">
          <h1 className="text-3xl font-semibold tracking-tight text-white">Welcome to Mama</h1>
          <p className="text-[13px] text-zinc-400">
            Simple 4-step setup — no files, terminals, or manual configuration needed.
          </p>
        </div>

        {/* Stepper */}
        <div className="flex items-center justify-center gap-2">
          {[1, 2, 3, 4].map((n) => (
            <button
              key={n}
              type="button"
              onClick={() => setStep(n as 1 | 2 | 3 | 4)}
              className={`h-7 w-7 rounded-full text-[12px] font-medium flex items-center justify-center transition cursor-pointer ${
                step === n
                  ? "bg-white text-zinc-950"
                  : step > n
                  ? "bg-emerald-500/20 text-emerald-300 border border-emerald-400/30"
                  : "bg-white/6 text-zinc-500 border border-white/10"
              }`}
            >
              {step > n ? <Check className="h-3.5 w-3.5" /> : n}
            </button>
          ))}
        </div>

        <GlassCard className="p-6 space-y-5">
          {step === 1 && (
            <>
              <div className="flex items-center gap-2.5">
                <Cpu className="h-5 w-5 text-sky-400" />
                <h2 className="text-[16px] font-medium text-white">Hardware Ready</h2>
              </div>
              <div className="rounded-xl bg-black/35 border border-white/8 p-4 space-y-1.5 text-[13px] text-zinc-300">
                <p className="text-white font-medium">{hardware?.cpu_name || "Detecting your PC…"}</p>
                <p className="tabular-nums text-zinc-400">
                  {hardware?.ram_total_gb ?? "—"} GB RAM ·{" "}
                  {hardware?.gpu.detected
                    ? `${hardware.gpu.name} (${Math.round(hardware.gpu.vram_total_mb / 1024)} GB VRAM)`
                    : "Integrated graphics (CPU mode)"}
                </p>
                <p className="text-zinc-400 text-[12px]">
                  Recommended mode:{" "}
                  <span className="text-sky-300 font-medium capitalize">
                    {(hardware?.recommended_tier ?? "hybrid").replace("_", " ")}
                  </span>
                  {hardware?.recommended_local_model
                    ? ` · Auto local model: ${hardware.recommended_tier === "cloud_first" ? "llama3.2:1b" : "llama3.2:3b"}`
                    : ""}
                </p>
                <p className="text-zinc-400 text-[12px]">
                  Local Private AI (Ollama):{" "}
                  <span className={hardware?.ollama.reachable ? "text-emerald-300" : "text-zinc-500"}>
                    {hardware?.ollama.reachable
                      ? `Ready (${hardware.ollama.models.length} local model${hardware.ollama.models.length === 1 ? "" : "s"})`
                      : "Optional — install below or add Gemini on Step 4"}
                  </span>
                </p>
              </div>
              <OfflineModelsPanel compact />
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => setStep(2)}
                  className="px-4 py-2 rounded-full bg-white text-zinc-950 text-[13px] font-medium hover:bg-zinc-200 transition cursor-pointer"
                >
                  Continue
                </button>
              </div>
            </>
          )}

          {step === 2 && (
            <>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <Mic className="h-5 w-5 text-sky-400" />
                  <h2 className="text-[16px] font-medium text-white">Microphone Check</h2>
                </div>
                <button
                  type="button"
                  onClick={rescanMics}
                  disabled={scanningMics}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] bg-white/8 hover:bg-white/14 border border-white/10 text-zinc-200 cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className={`h-3 w-3 ${scanningMics ? "animate-spin" : ""}`} />
                  {scanningMics ? "Scanning…" : "Refresh Mics"}
                </button>
              </div>
              <p className="text-[12px] text-zinc-400">
                Leave <strong className="text-zinc-200">System Default</strong> selected to automatically follow Windows &amp; Bluetooth earbuds when you connect/disconnect them, or pick a specific mic below.
              </p>
              <div className="space-y-2">
                {/* System Default Option */}
                <button
                  type="button"
                  onClick={() => selectMic(null)}
                  className={`w-full rounded-xl px-3.5 py-2.5 border flex items-center justify-between text-[12px] text-left transition cursor-pointer ${
                    selectedMic === null
                      ? "bg-sky-500/12 border-sky-400/40 text-white"
                      : "bg-black/35 border-white/8 text-zinc-300 hover:border-white/18"
                  }`}
                >
                  <div>
                    <p className="font-medium">System Default (Recommended)</p>
                    <p className="text-[10px] text-zinc-400">Auto-switches to connected earbuds / headset</p>
                  </div>
                  {selectedMic === null && (
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-200 border border-sky-400/30">
                      Selected
                    </span>
                  )}
                </button>

                {(hardware?.input_devices ?? []).map((d) => {
                  const isSelected = selectedMic === d.name;
                  return (
                    <button
                      key={d.name}
                      type="button"
                      onClick={() => selectMic(d.name)}
                      className={`w-full rounded-xl px-3.5 py-2.5 border flex items-center justify-between text-[12px] text-left transition cursor-pointer ${
                        isSelected
                          ? "bg-sky-500/12 border-sky-400/40 text-white"
                          : "bg-black/35 border-white/8 text-zinc-200 hover:border-white/18"
                      }`}
                    >
                      <span className="truncate pr-2">{d.name}</span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {d.is_default && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-400/25">
                            OS Default
                          </span>
                        )}
                        {isSelected && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-200 border border-sky-400/30">
                            Selected
                          </span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
              <VoiceMatchCard compact />

              <div className="flex justify-between">
                <button type="button" onClick={() => setStep(1)} className="px-4 py-2 rounded-full bg-white/8 text-zinc-200 text-[13px] hover:bg-white/14 transition cursor-pointer">
                  Back
                </button>
                <button type="button" onClick={() => setStep(3)} className="px-4 py-2 rounded-full bg-white text-zinc-950 text-[13px] font-medium hover:bg-zinc-200 transition cursor-pointer">
                  Continue
                </button>
              </div>
            </>
          )}

          {step === 3 && (
            <>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <Globe className="h-5 w-5 text-sky-400" />
                  <h2 className="text-[16px] font-medium text-white">Browser Extension (Optional)</h2>
                </div>
                <span
                  className={`text-[10px] px-2.5 py-0.5 rounded-full border ${
                    extConnected
                      ? "bg-emerald-500/15 border-emerald-400/30 text-emerald-300"
                      : "bg-white/6 border-white/10 text-zinc-400"
                  }`}
                >
                  {extConnected ? "Connected" : "Waiting"}
                </span>
              </div>
              <p className="text-[12px] text-zinc-400 leading-relaxed">
                Install <strong className="text-zinc-200">Mama Media Bridge</strong> to control YouTube, Netflix, Prime Video, Spotify Web &amp; Twitch <strong className="text-zinc-200">even in background tabs</strong> with live progress bars in Dynamic Island.
              </p>
              <ol className="space-y-1.5 text-[12px] text-zinc-300 list-decimal list-inside bg-black/35 border border-white/8 rounded-xl p-3.5">
                <li>Click <strong className="text-white">Open Extension Folder</strong> below (copies path too).</li>
                <li>Open <code className="text-sky-300">chrome://extensions</code> (or <code className="text-sky-300">edge://extensions</code> / <code className="text-sky-300">brave://extensions</code>).</li>
                <li>Turn on <strong className="text-white">Developer mode</strong> → click <strong className="text-white">Load unpacked</strong>.</li>
                <li>Select the opened <code className="text-zinc-200">browser-extension</code> folder.</li>
              </ol>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={openExtFolder}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-white text-zinc-950 text-[12px] font-medium hover:bg-zinc-200 cursor-pointer"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                  {copiedPath ? "Opened & Path Copied!" : "Open Extension Folder"}
                </button>
                <button
                  type="button"
                  onClick={checkExt}
                  className="px-3.5 py-2 rounded-full bg-white/8 hover:bg-white/14 border border-white/10 text-[12px] text-zinc-200 cursor-pointer"
                >
                  Recheck
                </button>
              </div>
              <div className="flex justify-between pt-1">
                <button type="button" onClick={() => setStep(2)} className="px-4 py-2 rounded-full bg-white/8 text-zinc-200 text-[13px] hover:bg-white/14 transition cursor-pointer">
                  Back
                </button>
                <button type="button" onClick={() => setStep(4)} className="px-4 py-2 rounded-full bg-white text-zinc-950 text-[13px] font-medium hover:bg-zinc-200 transition cursor-pointer">
                  {extConnected ? "Continue" : "Skip for now"}
                </button>
              </div>
            </>
          )}

          {step === 4 && (
            <>
              <div className="flex items-center gap-2.5">
                <KeyRound className="h-5 w-5 text-sky-400" />
                <h2 className="text-[16px] font-medium text-white">Connect AI &amp; Live Web (Optional)</h2>
              </div>
              <div className="rounded-xl bg-emerald-500/8 border border-emerald-400/20 px-3 py-2 text-[12px] text-emerald-200 flex items-start gap-2">
                <ShieldCheck className="h-4 w-4 shrink-0 mt-0.5" />
                <span>
                  Keys are encrypted automatically by Windows on this PC. Click the <strong className="font-medium">i</strong> icon next to any key for a quick setup guide, or the eye icon to view saved keys.
                </span>
              </div>

              <div className="space-y-3">
                {/* Gemini */}
                <div className="space-y-1">
                  <div className="flex items-center gap-1.5">
                    <label className="text-[11px] font-medium text-zinc-300">
                      Google Gemini API Key (Optional last-resort fallback — Mama works offline)
                    </label>
                    <button type="button" onClick={() => setActiveGuide(KEY_GUIDES.gemini)} className="p-0.5 text-zinc-400 hover:text-sky-300 cursor-pointer" aria-label="Gemini key guide">
                      <Info className="h-3.5 w-3.5" />
                    </button>
                    {geminiInfo?.configured && (
                      <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" title="Configured" />
                    )}
                  </div>
                  <div className="relative">
                    <input
                      type={revealed.gemini !== undefined || geminiKey ? "text" : "password"}
                      value={geminiKey || revealed.gemini || ""}
                      onChange={(e) => setGeminiKey(e.target.value)}
                      placeholder={
                        geminiInfo?.configured
                          ? `${geminiInfo.preview || "••••••••"}  — click eye to view or edit`
                          : "Paste your Gemini API key…"
                      }
                      className="w-full rounded-xl bg-black/40 border border-white/10 pl-3.5 pr-9 py-2 text-[13px] font-mono text-zinc-100 placeholder:text-zinc-500 placeholder:font-sans focus:outline-none focus:border-sky-400/40"
                    />
                    {geminiInfo?.configured && (
                      <button
                        type="button"
                        onClick={() => toggleReveal("gemini")}
                        className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-white cursor-pointer"
                        aria-label="Toggle Gemini key visibility"
                      >
                        {revealed.gemini !== undefined ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                      </button>
                    )}
                  </div>
                </div>

                {/* Live Search Keys */}
                <div className="pt-2 border-t border-white/8 space-y-2.5">
                  <p className="text-[11px] font-medium text-zinc-400 flex items-center gap-1.5">
                    <Globe className="h-3.5 w-3.5" /> Optional richer live news &amp; search keys
                  </p>

                  {/* Serper */}
                  <div className="flex items-center gap-2">
                    <div className="relative flex-1">
                      <input
                        type={revealed.serper !== undefined || serperKey ? "text" : "password"}
                        value={serperKey || revealed.serper || ""}
                        onChange={(e) => setSerperKey(e.target.value)}
                        placeholder={
                          serperInfo?.configured
                            ? `${serperInfo.preview || "••••••••"}  — Serper key configured`
                            : "Serper (Google News & Search) API key…"
                        }
                        className="w-full rounded-xl bg-black/40 border border-white/10 pl-3.5 pr-9 py-2 text-[12px] font-mono text-zinc-100 placeholder:text-zinc-500 placeholder:font-sans focus:outline-none focus:border-sky-400/40"
                      />
                      {serperInfo?.configured && (
                        <button
                          type="button"
                          onClick={() => toggleReveal("serper")}
                          className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-white cursor-pointer"
                          aria-label="Toggle Serper key visibility"
                        >
                          {revealed.serper !== undefined ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                        </button>
                      )}
                    </div>
                    <button type="button" onClick={() => setActiveGuide(KEY_GUIDES.serper)} className="p-1.5 rounded-full text-zinc-400 hover:text-sky-300 hover:bg-white/8 cursor-pointer" aria-label="Serper key guide">
                      <Info className="h-4 w-4" />
                    </button>
                  </div>

                  {/* Tavily */}
                  <div className="flex items-center gap-2">
                    <div className="relative flex-1">
                      <input
                        type={revealed.tavily !== undefined || tavilyKey ? "text" : "password"}
                        value={tavilyKey || revealed.tavily || ""}
                        onChange={(e) => setTavilyKey(e.target.value)}
                        placeholder={
                          tavilyInfo?.configured
                            ? `${tavilyInfo.preview || "••••••••"}  — Tavily key configured`
                            : "Tavily AI Search API key…"
                        }
                        className="w-full rounded-xl bg-black/40 border border-white/10 pl-3.5 pr-9 py-2 text-[12px] font-mono text-zinc-100 placeholder:text-zinc-500 placeholder:font-sans focus:outline-none focus:border-sky-400/40"
                      />
                      {tavilyInfo?.configured && (
                        <button
                          type="button"
                          onClick={() => toggleReveal("tavily")}
                          className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-white cursor-pointer"
                          aria-label="Toggle Tavily key visibility"
                        >
                          {revealed.tavily !== undefined ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                        </button>
                      )}
                    </div>
                    <button type="button" onClick={() => setActiveGuide(KEY_GUIDES.tavily)} className="p-1.5 rounded-full text-zinc-400 hover:text-sky-300 hover:bg-white/8 cursor-pointer" aria-label="Tavily key guide">
                      <Info className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              </div>

              {verifyError && (
                <div className="rounded-xl bg-amber-500/12 border border-amber-400/35 px-3 py-2 text-[12px] text-amber-200 flex items-start justify-between gap-2">
                  <span>
                    <strong>Almost ready:</strong> {verifyError}
                  </span>
                  <button
                    type="button"
                    onClick={() => setStep(1)}
                    className="shrink-0 underline text-amber-300 hover:text-white cursor-pointer"
                  >
                    Go to Step 1
                  </button>
                </div>
              )}

              <div className="flex justify-between">
                <button type="button" onClick={() => setStep(3)} className="px-4 py-2 rounded-full bg-white/8 text-zinc-200 text-[13px] hover:bg-white/14 transition cursor-pointer">
                  Back
                </button>
                <button
                  type="button"
                  onClick={finish}
                  disabled={saving}
                  className="px-5 py-2 rounded-full bg-white text-zinc-950 text-[13px] font-medium hover:bg-zinc-200 transition cursor-pointer disabled:opacity-50"
                >
                  {saving
                    ? "Verifying…"
                    : hasAnyDraft
                    ? "Save, Verify & Launch Mama"
                    : "Verify & Launch Mama"}
                </button>
              </div>
            </>
          )}
        </GlassCard>
      </div>
      <ApiKeyGuideModal guide={activeGuide} onClose={() => setActiveGuide(null)} />
    </AppShell>
  );
}
