"use client";

import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Info, KeyRound, ShieldCheck, X } from "lucide-react";
import { ApiKeyGuideModal, KEY_GUIDES, KeyGuideSpec } from "@/components/ApiKeyGuideModal";
import { useAppSettings } from "@/components/AppDataProvider";
import { getApiBase } from "@/hooks/types";

const SNOOZE_KEY = "mama_key_reminder_snooze_until";
const DISMISS_KEY = "mama_key_reminder_dismissed";

/**
 * First-open popup & 24h reminder asking users to configure Gemini / Serper / Tavily
 * keys if not yet saved. Easily snoozed or permanently dismissed for offline-only users.
 */
export function ApiKeyReminderModal() {
  const { keys, saveKey, refreshAll } = useAppSettings();
  const [open, setOpen] = useState(false);
  const [gemini, setGemini] = useState("");
  const [serper, setSerper] = useState("");
  const [tavily, setTavily] = useState("");
  const [saving, setSaving] = useState(false);
  const [activeGuide, setActiveGuide] = useState<KeyGuideSpec | null>(null);
  const [missingSearch, setMissingSearch] = useState({ serper: false, tavily: false });

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (window.localStorage.getItem(DISMISS_KEY) === "1") return;
    const snoozeUntil = Number(window.localStorage.getItem(SNOOZE_KEY) || "0");
    if (snoozeUntil > Date.now()) return;

    const geminiSet = keys.some((k) => k.provider === "gemini" && k.configured);
    fetch(`${getApiBase()}/api/search/keys`)
      .then((r) => r.json())
      .then((d) => {
        const arr = Array.isArray(d?.keys) ? d.keys : [];
        const sSet = arr.some((x: { provider: string; configured: boolean }) => x.provider === "serper" && x.configured);
        const tSet = arr.some((x: { provider: string; configured: boolean }) => x.provider === "tavily" && x.configured);
        setMissingSearch({ serper: !sSet, tavily: !tSet });
        if (keys.length > 0 && (!geminiSet || (!sSet && !tSet))) {
          setOpen(true);
        }
      })
      .catch(() => {});
  }, [keys]);

  const missingGemini = keys.length > 0 && !keys.some((k) => k.provider === "gemini" && k.configured);

  const snooze = () => {
    window.localStorage.setItem(SNOOZE_KEY, String(Date.now() + 24 * 3600 * 1000));
    setOpen(false);
  };

  const dismissForever = () => {
    window.localStorage.setItem(DISMISS_KEY, "1");
    setOpen(false);
  };

  const save = async () => {
    setSaving(true);
    try {
      if (gemini.trim()) await saveKey("gemini", gemini.trim());
      if (serper.trim()) {
        await fetch(`${getApiBase()}/api/search/keys`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: "serper", api_key: serper.trim() }),
        });
      }
      if (tavily.trim()) {
        await fetch(`${getApiBase()}/api/search/keys`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: "tavily", api_key: tavily.trim() }),
        });
      }
      await refreshAll(true);
      setOpen(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <AnimatePresence>
        {open && (missingGemini || missingSearch.serper || missingSearch.tavily) && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-40 flex items-center justify-center bg-black/65 backdrop-blur-md p-4"
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.95, y: 10 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.96, y: 6 }}
              className="w-full max-w-md rounded-2xl bg-zinc-950/95 border border-white/14 shadow-[0_24px_80px_rgba(0,0,0,0.85)] p-5 space-y-4"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="h-8 w-8 rounded-xl bg-sky-500/15 border border-sky-400/25 flex items-center justify-center">
                    <KeyRound className="h-4 w-4 text-sky-300" />
                  </div>
                  <div>
                    <h3 className="text-[15px] font-semibold text-white">Finish API Key Setup</h3>
                    <p className="text-[11px] text-zinc-400">Optional — click <strong>i</strong> for free-tier guides</p>
                  </div>
                </div>
                <button type="button" onClick={snooze} className="p-1.5 rounded-full text-zinc-400 hover:text-white hover:bg-white/10 cursor-pointer" aria-label="Remind later">
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="rounded-xl bg-emerald-500/8 border border-emerald-400/20 px-3 py-2 text-[11px] text-emerald-200 flex items-start gap-2">
                <ShieldCheck className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <span>Keys are encrypted in Windows Credential Manager. Leave blank to run free locally with Ollama &amp; built-in web fallback.</span>
              </div>

              <div className="space-y-2.5">
                {missingGemini && (
                  <div className="flex items-center gap-2">
                    <input
                      type="password"
                      value={gemini}
                      onChange={(e) => setGemini(e.target.value)}
                      placeholder="Google Gemini API key (complex tasks fallback)…"
                      className="flex-1 rounded-xl bg-black/45 border border-white/10 px-3 py-2 text-[12px] text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-sky-400/40"
                    />
                    <button type="button" onClick={() => setActiveGuide(KEY_GUIDES.gemini)} className="p-1.5 rounded-full text-zinc-400 hover:text-sky-300 cursor-pointer" aria-label="Gemini guide">
                      <Info className="h-4 w-4" />
                    </button>
                  </div>
                )}
                {missingSearch.serper && (
                  <div className="flex items-center gap-2">
                    <input
                      type="password"
                      value={serper}
                      onChange={(e) => setSerper(e.target.value)}
                      placeholder="Serper API key (Google News headlines)…"
                      className="flex-1 rounded-xl bg-black/45 border border-white/10 px-3 py-2 text-[12px] text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-sky-400/40"
                    />
                    <button type="button" onClick={() => setActiveGuide(KEY_GUIDES.serper)} className="p-1.5 rounded-full text-zinc-400 hover:text-sky-300 cursor-pointer" aria-label="Serper guide">
                      <Info className="h-4 w-4" />
                    </button>
                  </div>
                )}
                {missingSearch.tavily && (
                  <div className="flex items-center gap-2">
                    <input
                      type="password"
                      value={tavily}
                      onChange={(e) => setTavily(e.target.value)}
                      placeholder="Tavily API key (backup AI search)…"
                      className="flex-1 rounded-xl bg-black/45 border border-white/10 px-3 py-2 text-[12px] text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-sky-400/40"
                    />
                    <button type="button" onClick={() => setActiveGuide(KEY_GUIDES.tavily)} className="p-1.5 rounded-full text-zinc-400 hover:text-sky-300 cursor-pointer" aria-label="Tavily guide">
                      <Info className="h-4 w-4" />
                    </button>
                  </div>
                )}
              </div>

              <div className="flex items-center justify-between gap-2 pt-1">
                <button type="button" onClick={dismissForever} className="text-[11px] text-zinc-500 hover:text-zinc-300 cursor-pointer">
                  Don&apos;t remind again
                </button>
                <div className="flex items-center gap-2">
                  <button type="button" onClick={snooze} className="px-3 py-1.5 rounded-full text-[12px] bg-white/8 hover:bg-white/14 border border-white/10 text-zinc-200 cursor-pointer">
                    Later
                  </button>
                  <button
                    type="button"
                    onClick={save}
                    disabled={saving || (!gemini.trim() && !serper.trim() && !tavily.trim())}
                    className="px-4 py-1.5 rounded-full text-[12px] font-medium bg-white text-zinc-950 hover:bg-zinc-200 disabled:opacity-40 cursor-pointer"
                  >
                    {saving ? "Saving…" : "Save Keys"}
                  </button>
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
      <ApiKeyGuideModal guide={activeGuide} onClose={() => setActiveGuide(null)} />
    </>
  );
}
