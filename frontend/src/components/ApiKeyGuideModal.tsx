"use client";

import React from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ExternalLink, Info, ShieldCheck, X } from "lucide-react";

export interface KeyGuideSpec {
  id: string;
  title: string;
  purpose: string;
  quota: string;
  url: string;
  linkLabel: string;
  steps: string[];
  requiredPrefix?: string;
}

export const KEY_GUIDES: Record<string, KeyGuideSpec> = {
  gemini: {
    id: "gemini",
    title: "Google Gemini API Key",
    purpose:
      "Used by Mama only as fallback when local Ollama is offline OR when you ask a complex task (coding, debugging, architecture, deep analysis). Everyday chat and news stay local on Ollama.",
    quota: "Free tier available via Google AI Studio (model: gemini-3.1-flash-lite-preview).",
    url: "https://aistudio.google.com/apikey",
    linkLabel: "Open Google AI Studio",
    requiredPrefix: "Starts with AIza… or AQ.…",
    steps: [
      "Sign in at Google AI Studio using the link below.",
      "Click 'Get API key' → 'Create API key' (choose any project or create a new one).",
      "Copy the generated key and paste it into Mama's Google Gemini field.",
      "Click Save (or Update), then click Test to confirm HTTP 200.",
    ],
  },
  serper: {
    id: "serper",
    title: "Serper.dev (Google Search & News)",
    purpose:
      "Primary live internet source for breaking Google News headlines, stock prices, scores, and current facts. If omitted, Mama falls back to Tavily or free DuckDuckGo/Bing search.",
    quota: "2,500 free Google searches on signup (no credit card required).",
    url: "https://serper.dev/api-key",
    linkLabel: "Open Serper.dev",
    steps: [
      "Create a free account at serper.dev using the link below.",
      "Go to Dashboard → API Key.",
      "Copy your 40-character key and paste it into Mama's Serper field.",
      "Click Save, then click Test to verify live Google News results.",
    ],
  },
  tavily: {
    id: "tavily",
    title: "Tavily AI Search Key",
    purpose:
      "Backup AI-optimized search engine used automatically if Serper is not set or hits its quota. Optional — free built-in DDGS/Bing fallback works without any key.",
    quota: "1,000 free API credits every month.",
    url: "https://app.tavily.com/home",
    linkLabel: "Open Tavily Dashboard",
    requiredPrefix: "Starts with tvly-…",
    steps: [
      "Sign up at app.tavily.com using the link below.",
      "Copy the default API key starting with 'tvly-' from the Overview page.",
      "Paste it into Mama's Tavily field and click Save.",
      "Click Test to confirm live search connectivity.",
    ],
  },
};

export function ApiKeyGuideModal({
  guide,
  onClose,
}: {
  guide: KeyGuideSpec | null;
  onClose: () => void;
}) {
  return (
    <AnimatePresence>
      {guide && (
        <motion.div
          key="guide-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-md p-4"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.95, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 6 }}
            transition={{ duration: 0.16 }}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-2xl bg-zinc-950/95 border border-white/14 shadow-[0_24px_80px_rgba(0,0,0,0.85)] p-5 space-y-4 text-zinc-100"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="h-8 w-8 rounded-xl bg-sky-500/15 border border-sky-400/25 flex items-center justify-center">
                  <Info className="h-4 w-4 text-sky-300" />
                </div>
                <div>
                  <h3 className="text-[15px] font-semibold text-white">
                    {guide.title}
                  </h3>
                  {guide.requiredPrefix && (
                    <p className="text-[11px] text-zinc-400">
                      {guide.requiredPrefix}
                    </p>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={onClose}
                className="p-1.5 rounded-full text-zinc-400 hover:text-white hover:bg-white/10 cursor-pointer"
                aria-label="Close guide"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-2 text-[12px] text-zinc-300 leading-relaxed">
              <p>{guide.purpose}</p>
              <p className="text-emerald-300/90 text-[11px] bg-emerald-500/8 border border-emerald-400/20 rounded-xl px-3 py-2 flex items-start gap-2">
                <ShieldCheck className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <span>
                  <strong className="font-medium">Free tier:</strong> {guide.quota} Stored encrypted in Windows Credential Manager (never in browser storage or plain files).
                </span>
              </p>
            </div>

            <ol className="space-y-1.5 text-[12px] text-zinc-300 list-decimal list-inside bg-white/4 border border-white/8 rounded-xl p-3.5">
              {guide.steps.map((step, i) => (
                <li key={i} className="leading-snug">
                  {step}
                </li>
              ))}
            </ol>

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="px-3.5 py-1.5 rounded-full text-[12px] bg-white/8 hover:bg-white/14 border border-white/10 text-zinc-200 cursor-pointer"
              >
                Close
              </button>
              <a
                href={guide.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-[12px] font-medium bg-white text-zinc-950 hover:bg-zinc-200 transition"
              >
                {guide.linkLabel} <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
