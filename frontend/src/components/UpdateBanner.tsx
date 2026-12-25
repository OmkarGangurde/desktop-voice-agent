"use client";

import React from "react";
import { Download, Loader2, RefreshCw, X } from "lucide-react";
import { useUpdate } from "@/components/UpdateProvider";

/**
 * Slim update banner rendered directly below the sticky Navbar on EVERY Dashboard page.
 */
export function UpdateBanner() {
  const { update, bannerDismissed, installing, progress, error, dismissBanner, installUpdate } = useUpdate();

  if (!update || bannerDismissed) return null;

  return (
    <div className="mx-auto max-w-5xl w-full px-5 pt-3">
      <div className="rounded-2xl border border-sky-400/30 bg-sky-500/10 backdrop-blur-xl px-4 py-2.5 flex items-center justify-between gap-3 shadow-[0_8px_24px_-12px_rgba(56,189,248,0.45)]">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="h-7 w-7 rounded-xl bg-sky-400/20 border border-sky-400/30 flex items-center justify-center shrink-0">
            <RefreshCw className={`h-3.5 w-3.5 text-sky-300 ${installing ? "animate-spin" : ""}`} />
          </div>
          <div className="min-w-0">
            <p className="text-[12px] font-semibold text-white truncate">
              Mama v{update.version} is available
            </p>
            <p className="text-[11px] text-zinc-300 truncate">
              {error
                ? error
                : installing
                ? `Downloading & installing update automatically…${progress !== null ? ` ${progress}%` : ""}`
                : update.body || "One-click verified update via GitHub Releases. Restarts automatically."}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            disabled={installing}
            onClick={() => installUpdate()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-sky-400 hover:bg-sky-300 text-zinc-950 text-[11px] font-semibold transition disabled:opacity-60 cursor-pointer"
          >
            {installing ? <Loader2 className="h-3 w-3 animate-spin" /> : <Download className="h-3 w-3" />}
            {installing ? "Updating…" : "Update & Restart"}
          </button>
          {!installing && (
            <button
              type="button"
              onClick={dismissBanner}
              aria-label="Dismiss update notification"
              className="p-1 rounded-full text-zinc-400 hover:text-white hover:bg-white/10 transition cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
