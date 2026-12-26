"use client";

import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  ExternalLink,
  Eye,
  EyeOff,
  FolderOpen,
  Globe,
  Info,
  KeyRound,
  RefreshCw,
  Trash2,
  Volume2,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ApiKeyGuideModal, KEY_GUIDES, KeyGuideSpec } from "@/components/ApiKeyGuideModal";
import { GlassCard } from "@/components/GlassCard";
import { OfflineModelsPanel } from "@/components/OfflineModelsPanel";
import { VoiceMatchCard } from "@/components/VoiceMatchCard";
import { useAppSettings, useAppVoice } from "@/components/AppDataProvider";
import {
  IslandPosition,
  KeyTestResult,
  LanguageMode,
  MicSensitivity,
  ProviderId,
  RoutingMode,
  TtsEngine,
  VoicePack,
  getApiBase,
} from "@/hooks/types";

export default function SettingsPage() {
  const voice = useAppVoice();
  const {
    settings,
    keys,
    hardware,
    refreshAll,
    updateSettings,
    saveKey,
    deleteKey,
    testKey,
  } = useAppSettings();

  const [draftKeys, setDraftKeys] = useState<Record<string, string>>({});
  const [revealedKeys, setRevealedKeys] = useState<Record<string, string>>({});
  const [revealedSearchKeys, setRevealedSearchKeys] = useState<Record<string, string>>({});
  const [activeGuide, setActiveGuide] = useState<KeyGuideSpec | null>(null);
  const [extStatus, setExtStatus] = useState<{
    connected: boolean;
    tabs_count: number;
    extension_dir: string;
  } | null>(null);
  const [customBaseUrl, setCustomBaseUrl] = useState("");
  const [customModel, setCustomModel] = useState("");
  const [testing, setTesting] = useState<Record<string, boolean>>({});
  const [testResults, setTestResults] = useState<Record<string, KeyTestResult>>({});
  const [saving, setSaving] = useState<Record<string, boolean>>({});
  const [vaultError, setVaultError] = useState<string | null>(null);
  const [saveToast, setSaveToast] = useState<string | null>(null);
  const [voicePacks, setVoicePacks] = useState<VoicePack[]>([]);
  const [previewing, setPreviewing] = useState<string | null>(null);
  const [draftSpeed, setDraftSpeed] = useState<number | null>(null);
  const [draftPitch, setDraftPitch] = useState<number | null>(null);
  const [gpuBusy, setGpuBusy] = useState(false);
  const [rescanning, setRescanning] = useState(false);
  const [searchKeys, setSearchKeys] = useState<
    Array<{ provider: string; label: string; configured: boolean; preview: string | null }>
  >([]);
  const [draftSearchKeys, setDraftSearchKeys] = useState<Record<string, string>>({});
  const [testingSearch, setTestingSearch] = useState<Record<string, boolean>>({});
  const [searchTestResults, setSearchTestResults] = useState<
    Record<string, { ok: boolean; latency_ms?: number; count?: number; error?: string }>
  >({});

  const refreshSearchKeys = () => {
    return fetch(`${getApiBase()}/api/search/keys`)
      .then((r) => r.json())
      .then((d) => {
        if (Array.isArray(d?.keys)) setSearchKeys(d.keys);
      })
      .catch(() => {});
  };

  const refreshExtStatus = () => {
    return fetch(`${getApiBase()}/api/media/browser/status`)
      .then((r) => r.json())
      .then((d) => setExtStatus(d))
      .catch(() => {});
  };

  useEffect(() => {
    refreshSearchKeys();
    refreshExtStatus();
  }, []);

  const openExtFolder = async () => {
    const res = await fetch(`${getApiBase()}/api/system/open-extension-folder`, { method: "POST" }).then((r) => r.json());
    flashSaved(res?.copied_to_clipboard ? "Folder opened & path copied" : "Extension folder opened");
  };

  const toggleRevealKey = async (provider: ProviderId) => {
    if (revealedKeys[provider] !== undefined) {
      setRevealedKeys((p) => {
        const next = { ...p };
        delete next[provider];
        return next;
      });
      return;
    }
    try {
      const resp = await fetch(`${getApiBase()}/api/keys/${provider}/reveal`);
      const data = await resp.json();
      if (data?.api_key) {
        setRevealedKeys((p) => ({ ...p, [provider]: String(data.api_key) }));
      }
    } catch {
      setVaultError("Could not reveal key from Windows Credential Manager");
    }
  };

  const toggleRevealSearchKey = async (provider: string) => {
    if (revealedSearchKeys[provider] !== undefined) {
      setRevealedSearchKeys((p) => {
        const next = { ...p };
        delete next[provider];
        return next;
      });
      return;
    }
    try {
      const resp = await fetch(`${getApiBase()}/api/search/keys/${provider}/reveal`);
      const data = await resp.json();
      if (data?.api_key) {
        setRevealedSearchKeys((p) => ({ ...p, [provider]: String(data.api_key) }));
      }
    } catch {
      setVaultError("Could not reveal search key");
    }
  };

  const saveSearchKey = async (provider: string) => {
    const val = (draftSearchKeys[provider] ?? revealedSearchKeys[provider] ?? "").trim();
    if (!val) return;
    await fetch(`${getApiBase()}/api/search/keys`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider, api_key: val }),
    });
    setDraftSearchKeys((p) => ({ ...p, [provider]: "" }));
    setRevealedSearchKeys((p) => {
      const next = { ...p };
      delete next[provider];
      return next;
    });
    refreshSearchKeys();
    flashSaved(`${provider} search key saved`);
  };

  const testSearchKey = async (provider: string) => {
    setTestingSearch((p) => ({ ...p, [provider]: true }));
    try {
      const res = await fetch(`${getApiBase()}/api/search/keys/${provider}/test`, {
        method: "POST",
      }).then((r) => r.json());
      setSearchTestResults((p) => ({ ...p, [provider]: res }));
    } finally {
      setTestingSearch((p) => ({ ...p, [provider]: false }));
    }
  };

  const deleteSearchKey = async (provider: string) => {
    await fetch(`${getApiBase()}/api/search/keys/${provider}`, { method: "DELETE" });
    setSearchTestResults((p) => {
      const next = { ...p };
      delete next[provider];
      return next;
    });
    refreshSearchKeys();
    flashSaved(`${provider} search key removed`);
  };

  const forceDedicatedGpu = async () => {
    setGpuBusy(true);
    try {
      const resp = await fetch(`${getApiBase()}/api/system/gpu-prefer`, {
        method: "POST",
      });
      const data = await resp.json();
      if (data?.ok) {
        flashSaved("Dedicated GPU enabled (restart app to apply)");
        await refreshAll(true);
      } else {
        setVaultError(data?.error || "Could not set GPU preference");
      }
    } catch (err) {
      setVaultError(err instanceof Error ? err.message : "Failed to set GPU preference");
    } finally {
      setGpuBusy(false);
    }
  };

  const refreshVoicePacks = () => {
    return fetch(`${getApiBase()}/api/voice/packs`)
      .then((r) => r.json())
      .then((d) => {
        if (Array.isArray(d?.packs)) setVoicePacks(d.packs);
      })
      .catch(() => {});
  };

  useEffect(() => {
    refreshVoicePacks();
  }, []);

  const handleRescan = async () => {
    if (rescanning) return;
    setRescanning(true);
    setVaultError(null);
    try {
      await Promise.all([
        refreshAll(true),
        Promise.resolve(refreshSearchKeys()),
        Promise.resolve(refreshExtStatus()),
        refreshVoicePacks(),
      ]);
      flashSaved("Rescanned hardware, models, keys & extension");
    } catch (err) {
      setVaultError(err instanceof Error ? err.message : "Rescan failed");
    } finally {
      setRescanning(false);
    }
  };

  const previewVoice = async (voiceId: string) => {
    setPreviewing(voiceId);
    try {
      await fetch(`${getApiBase()}/api/voice/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          voice: voiceId,
          speed: settings?.tts_speed ?? 1.05,
          pitch_hz: settings?.tts_pitch ?? 0,
        }),
      });
    } finally {
      setPreviewing(null);
    }
  };

  const flashSaved = (label: string) => {
    setSaveToast(label);
    window.setTimeout(() => {
      setSaveToast((cur) => (cur === label ? null : cur));
    }, 1800);
  };

  const applySetting = async (patch: Parameters<typeof updateSettings>[0], label = "Saved") => {
    try {
      await updateSettings(patch);
      if (typeof patch.launch_at_startup === "boolean" && typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        try {
          const { enable, disable } = await import("@tauri-apps/plugin-autostart");
          if (patch.launch_at_startup) await enable();
          else await disable();
        } catch (err) {
          console.warn("[Autostart] sync warning:", err);
        }
      }
      flashSaved(label);
    } catch (err) {
      setVaultError(err instanceof Error ? err.message : "Failed to save setting");
    }
  };

  const handleSaveKey = async (provider: ProviderId) => {
    const val = (draftKeys[provider] ?? revealedKeys[provider] ?? "").trim();
    if (!val) return;
    setVaultError(null);
    setSaving((p) => ({ ...p, [provider]: true }));
    try {
      await saveKey(
        provider,
        val,
        provider === "custom_openai"
          ? { base_url: customBaseUrl, model: customModel }
          : undefined
      );
      setDraftKeys((p) => ({ ...p, [provider]: "" }));
      setRevealedKeys((p) => {
        const next = { ...p };
        delete next[provider];
        return next;
      });
      flashSaved("Key updated in Windows Credential Manager");
    } catch (err) {
      setVaultError(err instanceof Error ? err.message : "Failed to save key");
    } finally {
      setSaving((p) => ({ ...p, [provider]: false }));
    }
  };

  const handleTest = async (provider: ProviderId) => {
    setTesting((p) => ({ ...p, [provider]: true }));
    try {
      const res = await testKey(provider);
      setTestResults((p) => ({ ...p, [provider]: res }));
    } finally {
      setTesting((p) => ({ ...p, [provider]: false }));
    }
  };

  return (
    <AppShell
      connected={voice.connected}
      tierLabel={hardware?.effective_tier ?? null}
    >
      <div className="space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">
              Settings &amp; Connections
            </h1>
            <p className="mt-1 text-[13px] text-zinc-400">
              Add your own keys right here — Windows encrypts them automatically on this PC. No files or terminal setup needed for new users.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {saveToast && (
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium bg-emerald-500/15 border border-emerald-400/25 text-emerald-300">
                <CheckCircle2 className="h-3 w-3" /> {saveToast}
              </span>
            )}
            <button
              type="button"
              onClick={handleRescan}
              disabled={rescanning}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[12px] bg-white/8 hover:bg-white/14 border border-white/10 text-zinc-200 transition cursor-pointer disabled:opacity-60 disabled:cursor-wait"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${rescanning ? "animate-spin" : ""}`} />
              {rescanning ? "Scanning…" : "Rescan"}
            </button>
          </div>
        </div>

        {/* API Key Vault */}
        <GlassCard className="p-5 space-y-4">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-sky-400" />
            <h2 className="text-[15px] font-medium text-white">API Key Vault</h2>
          </div>

          {vaultError && (
            <p className="text-[12px] text-rose-300 bg-rose-500/10 border border-rose-400/20 rounded-xl px-3 py-2">
              {vaultError}
            </p>
          )}

          <div className="space-y-3">
            {keys
              .filter((item) => item.provider === "gemini")
              .map((item) => {
              const result = testResults[item.provider];
              const isRevealed = revealedKeys[item.provider] !== undefined;
              const inputValue =
                draftKeys[item.provider] !== undefined
                  ? draftKeys[item.provider]
                  : revealedKeys[item.provider] ?? "";
              return (
                <div
                  key={item.provider}
                  className="rounded-xl bg-black/35 border border-white/8 p-3.5 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-[13px] font-medium text-white">
                        {item.label}
                      </span>
                      {KEY_GUIDES[item.provider] && (
                        <button
                          type="button"
                          onClick={() => setActiveGuide(KEY_GUIDES[item.provider])}
                          className="p-0.5 rounded-full text-zinc-400 hover:text-sky-300 hover:bg-sky-500/10 transition cursor-pointer"
                          title={`How to get ${item.label} key`}
                          aria-label={`How to get ${item.label} key`}
                        >
                          <Info className="h-3.5 w-3.5" />
                        </button>
                      )}
                      {item.configured && (
                        <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" title="Configured in Windows Credential Manager" />
                      )}
                    </div>

                    <div className="flex items-center gap-1.5">
                      {item.configured && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleTest(item.provider)}
                            disabled={testing[item.provider]}
                            className="px-2.5 py-1 rounded-full text-[11px] bg-white/8 hover:bg-white/15 border border-white/10 text-zinc-200 transition cursor-pointer disabled:opacity-50"
                          >
                            {testing[item.provider] ? "Pinging…" : "Test"}
                          </button>
                          <button
                            type="button"
                            onClick={() => deleteKey(item.provider)}
                            className="p-1.5 rounded-full bg-rose-500/10 hover:bg-rose-500/20 border border-rose-400/20 text-rose-300 transition cursor-pointer"
                            aria-label={`Delete ${item.label} key`}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-col sm:flex-row gap-2">
                    <div className="relative flex-1">
                      <input
                        type={isRevealed || draftKeys[item.provider] ? "text" : "password"}
                        value={inputValue}
                        onChange={(e) =>
                          setDraftKeys((p) => ({
                            ...p,
                            [item.provider]: e.target.value,
                          }))
                        }
                        placeholder={
                          item.configured
                            ? `${item.preview || "••••••••"}  — click eye to view or edit`
                            : `Paste ${item.label} API key…`
                        }
                        className="w-full rounded-lg bg-zinc-950/80 border border-white/10 pl-3 pr-9 py-1.5 text-[12px] font-mono text-zinc-100 placeholder:text-zinc-500 placeholder:font-sans focus:outline-none focus:border-sky-400/40"
                      />
                      {item.configured && (
                        <button
                          type="button"
                          onClick={() => toggleRevealKey(item.provider)}
                          className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-white cursor-pointer"
                          title={isRevealed ? "Hide key" : "Show saved key"}
                          aria-label={isRevealed ? "Hide key" : "Show saved key"}
                        >
                          {isRevealed ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                        </button>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => handleSaveKey(item.provider)}
                      disabled={
                        !draftKeys[item.provider]?.trim() || saving[item.provider]
                      }
                      className="px-3.5 py-1.5 rounded-lg bg-white text-zinc-950 text-[12px] font-medium hover:bg-zinc-200 transition disabled:opacity-35 cursor-pointer disabled:cursor-not-allowed"
                    >
                      {item.configured ? "Update" : "Save"}
                    </button>
                  </div>

                  {item.provider === "custom_openai" && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <input
                        type="url"
                        value={customBaseUrl}
                        onChange={(e) => setCustomBaseUrl(e.target.value)}
                        placeholder={
                          item.base_url || "Base URL (e.g., https://api.example.com/v1)"
                        }
                        className="rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                      />
                      <input
                        type="text"
                        value={customModel}
                        onChange={(e) => setCustomModel(e.target.value)}
                        placeholder={item.model || "Model ID"}
                        className="rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                      />
                    </div>
                  )}

                  {result && (
                    <div
                      className={`flex items-center gap-2 text-[11px] tabular-nums ${
                        result.ok ? "text-emerald-300" : "text-rose-300"
                      }`}
                    >
                      {result.ok ? (
                        <CheckCircle2 className="h-3.5 w-3.5" />
                      ) : (
                        <XCircle className="h-3.5 w-3.5" />
                      )}
                      <span>
                        {result.ok
                          ? `Connected · ${result.latency_ms} ms${
                              result.rate_limit_remaining
                                ? ` · ${result.rate_limit_remaining} req left`
                                : ""
                            }`
                          : result.error || "Verification failed"}
                      </span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {searchKeys.length > 0 && (
            <div className="pt-4 border-t border-white/8 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-[13px] font-medium text-white">
                    Live Web Search Keys
                  </p>
                  <p className="text-[11px] text-zinc-400">
                    Serper (Google News &amp; Search) → Tavily AI → free DDGS News / Bing / DuckDuckGo fallback.
                  </p>
                </div>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-white/6 border border-white/10 text-zinc-400">
                  Stored in WinVault keyring
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {searchKeys.map((sk) => {
                  const sRes = searchTestResults[sk.provider];
                  const sRevealed = revealedSearchKeys[sk.provider] !== undefined;
                  const sInput =
                    draftSearchKeys[sk.provider] !== undefined
                      ? draftSearchKeys[sk.provider]
                      : revealedSearchKeys[sk.provider] ?? "";
                  return (
                    <div
                      key={sk.provider}
                      className="rounded-xl bg-black/35 border border-white/8 p-3.5 space-y-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className="text-[13px] font-medium text-white truncate">
                            {sk.label}
                          </span>
                          {KEY_GUIDES[sk.provider] && (
                            <button
                              type="button"
                              onClick={() => setActiveGuide(KEY_GUIDES[sk.provider])}
                              className="p-0.5 rounded-full text-zinc-400 hover:text-sky-300 hover:bg-sky-500/10 transition cursor-pointer shrink-0"
                              title={`How to get ${sk.label} key`}
                              aria-label={`How to get ${sk.label} key`}
                            >
                              <Info className="h-3.5 w-3.5" />
                            </button>
                          )}
                          {sk.configured && (
                            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 shrink-0" title="Configured" />
                          )}
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          {sk.configured && (
                            <>
                              <button
                                type="button"
                                onClick={() => testSearchKey(sk.provider)}
                                disabled={testingSearch[sk.provider]}
                                className="px-2 py-0.5 rounded-full text-[10px] bg-white/8 hover:bg-white/15 border border-white/10 text-zinc-200 cursor-pointer disabled:opacity-50"
                              >
                                {testingSearch[sk.provider] ? "Pinging…" : "Test"}
                              </button>
                              <button
                                type="button"
                                onClick={() => deleteSearchKey(sk.provider)}
                                className="p-1 rounded-full text-rose-300 hover:bg-rose-500/15 cursor-pointer"
                                aria-label={`Delete ${sk.label}`}
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            </>
                          )}
                        </div>
                      </div>
                      <div className="flex gap-2">
                        <div className="relative flex-1">
                          <input
                            type={sRevealed || draftSearchKeys[sk.provider] ? "text" : "password"}
                            value={sInput}
                            onChange={(e) =>
                              setDraftSearchKeys((p) => ({
                                ...p,
                                [sk.provider]: e.target.value,
                              }))
                            }
                            placeholder={
                              sk.configured
                                ? `${sk.preview || "••••••••"}  — click eye to view`
                                : `Paste ${sk.provider} API key…`
                            }
                            className="w-full rounded-lg bg-zinc-950/80 border border-white/10 pl-2.5 pr-8 py-1.5 text-[12px] font-mono text-zinc-100 placeholder:text-zinc-500 placeholder:font-sans focus:outline-none focus:border-sky-400/40"
                          />
                          {sk.configured && (
                            <button
                              type="button"
                              onClick={() => toggleRevealSearchKey(sk.provider)}
                              className="absolute right-1.5 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-white cursor-pointer"
                              title={sRevealed ? "Hide key" : "Show saved key"}
                              aria-label={sRevealed ? "Hide key" : "Show saved key"}
                            >
                              {sRevealed ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                            </button>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => saveSearchKey(sk.provider)}
                          disabled={!draftSearchKeys[sk.provider]?.trim()}
                          className="px-3 py-1.5 rounded-lg bg-white text-zinc-950 text-[12px] font-medium disabled:opacity-35 cursor-pointer"
                        >
                          {sk.configured ? "Update" : "Save"}
                        </button>
                      </div>
                      {sRes && (
                        <div
                          className={`flex items-center gap-1.5 text-[11px] tabular-nums ${
                            sRes.ok ? "text-emerald-300" : "text-rose-300"
                          }`}
                        >
                          {sRes.ok ? (
                            <CheckCircle2 className="h-3.5 w-3.5" />
                          ) : (
                            <XCircle className="h-3.5 w-3.5" />
                          )}
                          <span>
                            {sRes.ok
                              ? `Verified · ${sRes.latency_ms} ms (${sRes.count} results)`
                              : sRes.error || "Check failed"}
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </GlassCard>

        {/* Routing, Privacy & Hardware */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <GlassCard className="p-5 space-y-4">
            <h2 className="text-[15px] font-medium text-white">
              Routing & Privacy
            </h2>
            <div className="space-y-2">
              <label className="text-[12px] text-zinc-400">Mode</label>
              <div className="grid grid-cols-3 gap-1 rounded-full bg-black/40 border border-white/8 p-1">
                {(
                  [
                    ["auto_hybrid", "Local-First"],
                    ["force_local", "Offline Only"],
                    ["cloud_first", "Cloud First"],
                  ] as Array<[RoutingMode, string]>
                ).map(([val, label]) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => applySetting({ routing_mode: val }, `Mode: ${label}`)}
                    className={`py-1.5 rounded-full text-[11px] font-medium transition cursor-pointer ${
                      settings?.routing_mode === val
                        ? "bg-white/14 text-white"
                        : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <p className="text-[11px] text-zinc-500">
                <strong className="text-zinc-300">Local-First</strong> handles every task on local Ollama (0 API cost). Gemini is strictly a last-resort fallback if Ollama is offline or you say &ldquo;ask Gemini&rdquo;.
              </p>
              <label className="flex items-center justify-between pt-1 text-[11px] text-zinc-300 cursor-pointer">
                <span>Allow auto-escalation to Gemini for complex prompts</span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={Boolean(settings?.auto_cloud_escalate)}
                  onClick={() =>
                    applySetting(
                      { auto_cloud_escalate: !settings?.auto_cloud_escalate },
                      "Cloud escalation updated"
                    )
                  }
                  className={`h-5 w-9 rounded-full p-0.5 transition cursor-pointer shrink-0 ml-2 ${
                    settings?.auto_cloud_escalate ? "bg-sky-500" : "bg-white/15"
                  }`}
                >
                  <span
                    className={`block h-4 w-4 rounded-full bg-white transition-transform ${
                      settings?.auto_cloud_escalate ? "translate-x-4" : "translate-x-0"
                    }`}
                  />
                </button>
              </label>
            </div>

            <div className="rounded-xl bg-black/35 border border-white/8 p-3 text-[12px] space-y-1.5 text-zinc-300">
              <div className="flex items-center gap-2 text-white font-medium">
                <Cpu className="h-3.5 w-3.5 text-sky-400" />
                Detected Hardware
              </div>
              <p>{hardware?.cpu_name || "Scanning…"}</p>
              <p className="tabular-nums text-zinc-400">
                {hardware?.ram_total_gb ?? "—"} GB RAM ·{" "}
                {hardware?.gpu.detected
                  ? `${hardware.gpu.name} (${hardware.gpu.vram_total_mb} MB VRAM)`
                  : "Integrated GPU (CPU-only STT)"}
              </p>
              <p className="tabular-nums text-zinc-400">
                STT: {hardware?.recommended_stt_model ?? "base.en"} int8 ·{" "}
                {hardware?.recommended_stt_threads ?? 4} P-core threads
              </p>
              {hardware?.ollama.reachable && (
                <p className="tabular-nums text-emerald-300/90">
                  Ollama:{" "}
                  {hardware.ollama.running_model ||
                    hardware.ollama.models[0] ||
                    "Ready"}
                  {hardware.ollama.gpu_processor
                    ? ` · ${hardware.ollama.gpu_processor}`
                    : ""}
                  {hardware.ollama.vram_used_mb
                    ? ` (${hardware.ollama.vram_used_mb} MB VRAM)`
                    : ""}
                </p>
              )}
              {hardware?.gpu.detected && (
                <div className="pt-1.5 flex items-center justify-between gap-2">
                  <span className="text-[11px] text-zinc-400">
                    {hardware.gpu.dedicated_gpu_preferred
                      ? "GUI set to Dedicated GPU"
                      : "GUI using default Windows GPU"}
                  </span>
                  <button
                    type="button"
                    onClick={forceDedicatedGpu}
                    disabled={gpuBusy}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-medium border transition cursor-pointer disabled:opacity-50 ${
                      hardware.gpu.dedicated_gpu_preferred
                        ? "bg-emerald-500/15 border-emerald-400/30 text-emerald-200"
                        : "bg-sky-500/15 hover:bg-sky-500/25 border-sky-400/30 text-sky-200"
                    }`}
                  >
                    {gpuBusy
                      ? "Applying…"
                      : hardware.gpu.dedicated_gpu_preferred
                      ? "dGPU Active"
                      : "Force Dedicated GPU"}
                  </button>
                </div>
              )}
              {!hardware?.ollama.reachable && (
                <a
                  href="https://ollama.com/download/windows"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 pt-1 text-sky-300 hover:text-sky-200 transition"
                >
                  Install optional local Ollama <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
          </GlassCard>

          {/* Dynamic Island, Voice & Startup */}
          <GlassCard className="p-5 space-y-4">
            <h2 className="text-[15px] font-medium text-white">
              Dynamic Island & Voice
            </h2>

            <div className="space-y-1.5">
              <label className="text-[12px] text-zinc-400">
                Island Placement
              </label>
              <div className="grid grid-cols-3 gap-1 rounded-full bg-black/40 border border-white/8 p-1">
                {(
                  [
                    ["top_center", "Top Center"],
                    ["bottom_center", "Bottom"],
                    ["tray_only", "Tray Only"],
                  ] as Array<[IslandPosition, string]>
                ).map(([val, label]) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => applySetting({ island_position: val }, `Island: ${label}`)}
                    className={`py-1.5 rounded-full text-[11px] font-medium transition cursor-pointer ${
                      settings?.island_position === val
                        ? "bg-white/14 text-white"
                        : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-[12px] text-zinc-400">
                Language (Wake word: &ldquo;Mama&rdquo;)
              </label>
              <div className="grid grid-cols-5 gap-1 rounded-full bg-black/40 border border-white/8 p-1">
                {(
                  [
                    ["auto", "Auto"],
                    ["en", "EN"],
                    ["hi", "हिन्दी"],
                    ["mr", "मराठी"],
                    ["te", "తెలుగు"],
                  ] as Array<[LanguageMode, string]>
                ).map(([val, label]) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() =>
                      applySetting({ language_mode: val }, `Language: ${label}`)
                    }
                    className={`py-1.5 rounded-full text-[11px] font-medium transition cursor-pointer ${
                      (settings?.language_mode ?? "auto") === val
                        ? "bg-white/14 text-white"
                        : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-[12px] text-zinc-400">
                Background Noise Rejection
              </label>
              <div className="grid grid-cols-3 gap-1 rounded-full bg-black/40 border border-white/8 p-1">
                {(
                  [
                    ["sensitive", "Quiet"],
                    ["balanced", "Balanced"],
                    ["strict", "Noisy"],
                  ] as Array<[MicSensitivity, string]>
                ).map(([val, label]) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() =>
                      applySetting({ mic_sensitivity: val }, `Noise gate: ${label}`)
                    }
                    className={`py-1.5 rounded-full text-[11px] font-medium transition cursor-pointer ${
                      (settings?.mic_sensitivity ?? "balanced") === val
                        ? "bg-white/14 text-white"
                        : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-[12px] text-zinc-400 tabular-nums">
                  Speed ({(draftSpeed ?? settings?.tts_speed ?? 1.05).toFixed(2)}×)
                </label>
                <input
                  type="range"
                  min={0.8}
                  max={1.5}
                  step={0.05}
                  value={draftSpeed ?? settings?.tts_speed ?? 1.05}
                  onChange={(e) => setDraftSpeed(Number(e.target.value))}
                  onPointerUp={() => {
                    if (draftSpeed !== null) {
                      applySetting({ tts_speed: draftSpeed }, "Speed saved");
                      setDraftSpeed(null);
                    }
                  }}
                  onKeyUp={() => {
                    if (draftSpeed !== null) {
                      applySetting({ tts_speed: draftSpeed }, "Speed saved");
                      setDraftSpeed(null);
                    }
                  }}
                  className="w-full accent-sky-400"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[12px] text-zinc-400 tabular-nums">
                  Pitch ({(draftPitch ?? settings?.tts_pitch ?? 0) >= 0 ? "+" : ""}
                  {draftPitch ?? settings?.tts_pitch ?? 0} Hz)
                </label>
                <input
                  type="range"
                  min={-12}
                  max={12}
                  step={1}
                  value={draftPitch ?? settings?.tts_pitch ?? 0}
                  onChange={(e) => setDraftPitch(Number(e.target.value))}
                  onPointerUp={() => {
                    if (draftPitch !== null) {
                      applySetting({ tts_pitch: draftPitch }, "Pitch saved");
                      setDraftPitch(null);
                    }
                  }}
                  onKeyUp={() => {
                    if (draftPitch !== null) {
                      applySetting({ tts_pitch: draftPitch }, "Pitch saved");
                      setDraftPitch(null);
                    }
                  }}
                  className="w-full accent-violet-400"
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-[12px] text-zinc-400">TTS Engine</label>
              <select
                value={settings?.tts_engine ?? "piper"}
                onChange={(e) =>
                  applySetting({ tts_engine: e.target.value as TtsEngine }, "TTS updated")
                }
                className="w-full rounded-lg bg-zinc-950/80 border border-white/10 px-2.5 py-1.5 text-[12px] text-zinc-100"
              >
                <option value="piper">Local Offline Voices (Piper ONNX — Instant, Default)</option>
                <option value="edge_tts">Cloud HD (Edge-TTS — Optional, Internet Required)</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-[12px] text-zinc-400">
                Microphone (WASAPI)
              </label>
              <select
                value={settings?.input_device_name ?? ""}
                  onChange={(e) =>
                    applySetting(
                      { input_device_name: e.target.value || null },
                      "Microphone updated"
                    )
                  }
                className="w-full rounded-lg bg-zinc-950/80 border border-white/10 px-2.5 py-1.5 text-[12px] text-zinc-100"
              >
                <option value="">System Default</option>
                {(hardware?.input_devices ?? []).map((dev) => (
                  <option key={dev.name} value={dev.name}>
                    {dev.name}
                    {dev.is_default ? " (Default)" : ""}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-2 pt-1">
              {[
                {
                  key: "hands_free_enabled" as const,
                  label: "Hands-free continuous listening (auto-stop on silence)",
                },
                {
                  key: "wake_word_enabled" as const,
                  label: 'Activate only on "Mama" wake word (10s follow-up)',
                },
                {
                  key: "reduced_motion" as const,
                  label: "Reduced motion animations",
                },
                {
                  key: "launch_at_startup" as const,
                  label: "Launch hidden at Windows startup",
                },
              ].map((toggle) => {
                const checked = Boolean(settings?.[toggle.key]);
                return (
                  <label
                    key={toggle.key}
                    className="flex items-center justify-between text-[12px] text-zinc-300 cursor-pointer"
                  >
                    <span>{toggle.label}</span>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={checked}
                      onClick={() =>
                        applySetting({ [toggle.key]: !checked }, "Saved")
                      }
                      className={`h-5 w-9 rounded-full p-0.5 transition cursor-pointer ${
                        checked ? "bg-sky-500" : "bg-white/15"
                      }`}
                    >
                      <span
                        className={`block h-4 w-4 rounded-full bg-white transition-transform ${
                          checked ? "translate-x-4" : "translate-x-0"
                        }`}
                      />
                    </button>
                  </label>
                );
              })}
            </div>
          </GlassCard>
        </div>

        {/* Optional Cloud HD Voice Packs Gallery */}
        <GlassCard className="p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Volume2 className="h-4 w-4 text-sky-400" />
              <h2 className="text-[15px] font-medium text-white">
                Optional Cloud HD Voices (Edge-TTS · Internet Required)
              </h2>
            </div>
            <span className="text-[11px] text-zinc-400">
              Fallback/opt-in only — offline EN/HI/MR/TE Piper packs live in Offline Mode Downloads below.
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {voicePacks.map((pack) => {
              const selected =
                (settings?.tts_voice ?? "en-US-AvaMultilingualNeural") === pack.id;
              return (
                <div
                  key={pack.id}
                  onClick={() =>
                    applySetting(
                      { tts_voice: pack.id, tts_engine: "edge_tts" },
                      `Voice: ${pack.name}`
                    )
                  }
                  className={`rounded-xl p-3.5 border transition cursor-pointer flex flex-col gap-2.5 ${
                    selected
                      ? "bg-sky-500/12 border-sky-400/40 shadow-[0_0_24px_-12px_rgba(96,165,250,0.6)]"
                      : "bg-black/35 border-white/8 hover:border-white/18"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-[13px] font-semibold text-white">
                        {pack.name}{" "}
                        <span className="text-[11px] font-normal text-zinc-400">
                          · {pack.locale}
                        </span>
                      </p>
                      <p className="text-[11px] text-zinc-400 mt-0.5">
                        {pack.subtitle}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        previewVoice(pack.id);
                      }}
                      disabled={previewing === pack.id}
                      className="shrink-0 px-2.5 py-1 rounded-full text-[11px] font-medium bg-white/10 hover:bg-white/18 border border-white/10 text-zinc-100 transition cursor-pointer disabled:opacity-50"
                    >
                      {previewing === pack.id ? "Playing…" : "Preview"}
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {pack.tags.map((tag) => (
                      <span
                        key={tag}
                        className="text-[10px] px-2 py-0.5 rounded-full bg-white/6 border border-white/8 text-zinc-300"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </GlassCard>

        {/* Offline AI, Speech & Voice Packs Manager */}
        <GlassCard className="p-5 space-y-4">
          <div>
            <h2 className="text-[15px] font-medium text-white">
              Offline Mode Downloads (Ollama LLM, Whisper &amp; Piper Voices)
            </h2>
            <p className="text-[12px] text-zinc-400 mt-0.5">
              Download optional local models anytime so Mama keeps listening, thinking, and speaking even with zero internet.
            </p>
          </div>
          <OfflineModelsPanel />
        </GlassCard>

        {/* Companion Browser Extension Bridge */}
        <GlassCard className="p-5 flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1 min-w-0">
            <div className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-sky-400" />
              <h2 className="text-[15px] font-medium text-white">
                Browser Extension (Mama Media Bridge)
              </h2>
              <span
                className={`text-[10px] px-2 py-0.5 rounded-full border ${
                  extStatus?.connected
                    ? "bg-emerald-500/15 border-emerald-400/25 text-emerald-300"
                    : "bg-white/6 border-white/10 text-zinc-400"
                }`}
              >
                {extStatus?.connected
                  ? `Connected · ${extStatus.tabs_count} tab${extStatus.tabs_count === 1 ? "" : "s"}`
                  : "Not connected"}
              </span>
            </div>
            <p className="text-[12px] text-zinc-400">
              Enables background-tab control &amp; live timeline on YouTube, Netflix, Prime Video, Spotify Web &amp; Twitch. Open <code className="text-zinc-200">chrome://extensions</code> → Developer mode → Load unpacked.
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={refreshExtStatus}
              className="px-3 py-1.5 rounded-full text-[11px] bg-white/8 hover:bg-white/14 border border-white/10 text-zinc-200 cursor-pointer"
            >
              Check
            </button>
            <button
              type="button"
              onClick={openExtFolder}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[11px] font-medium bg-white text-zinc-950 hover:bg-zinc-200 cursor-pointer"
            >
              <FolderOpen className="h-3.5 w-3.5" /> Open Extension Folder
            </button>
          </div>
        </GlassCard>

        <VoiceMatchCard />
      </div>
      <ApiKeyGuideModal guide={activeGuide} onClose={() => setActiveGuide(null)} />
    </AppShell>
  );
}
