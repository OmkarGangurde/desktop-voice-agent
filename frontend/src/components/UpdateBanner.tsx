"use client";

import React, { useEffect, useState } from "react";
import { Download, Loader2, RefreshCw, X } from "lucide-react";

interface AvailableUpdate {
  version: string;
  body: string;
  downloadAndInstall: (onEvent?: (ev: { event: string; data?: { contentLength?: number; chunkLength?: number } }) => void) => Promise<void>;
}

/**
 * Silently checks GitHub Releases (`latest.json`) via Tauri v2's built-in updater
 * and surfaces a sleek non-intrusive install banner when a new version is live.
 */
export function UpdateBanner() {
  const [update, setUpdate] = useState<AvailableUpdate | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined" || !("__TAURI_INTERNALS__" in window)) return;
    let cancelled = false;

    const checkNow = async () => {
      try {
        const { check } = await import("@tauri-apps/plugin-updater");
        const found = await check();
        if (!cancelled && found) {
          setUpdate({
            version: found.version,
            body: found.body || "",
            downloadAndInstall: found.downloadAndInstall.bind(found),
          });
        }
      } catch {
        // Offline or release endpoint not yet published — stay completely silent
      }
    };

    const t = window.setTimeout(checkNow, 2500);
    const interval = window.setInterval(checkNow, 6 * 60 * 60 * 1000);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
      window.clearInterval(interval);
    };
  }, []);

  if (!update || dismissed) return null;

  const handleInstall = async () => {
    setInstalling(true);
    setError(null);
    setProgress(0);
    let total = 0;
    let received = 0;
    try {
      await update.downloadAndInstall((ev) => {
        if (ev.event === "Started" && ev.data?.contentLength) {
          total = ev.data.contentLength;
        } else if (ev.event === "Progress" && ev.data?.chunkLength) {
          received += ev.data.chunkLength;
          if (total > 0) setProgress(Math.min(100, Math.round((received / total) * 100)));
        } else if (ev.event === "Finished") {
          setProgress(100);
        }
      });
      const { relaunch } = await import("@tauri-apps/plugin-process");
      await relaunch();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed. Please retry.");
      setInstalling(false);
    }
  };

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
                ? `Downloading & verifying update…${progress !== null ? ` ${progress}%` : ""}`
                : update.body || "Verified via GitHub Releases. Installs cleanly and restarts."}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            disabled={installing}
            onClick={handleInstall}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-sky-400 hover:bg-sky-300 text-zinc-950 text-[11px] font-semibold transition disabled:opacity-60 cursor-pointer"
          >
            {installing ? <Loader2 className="h-3 w-3 animate-spin" /> : <Download className="h-3 w-3" />}
            {installing ? "Updating…" : "Update & Restart"}
          </button>
          {!installing && (
            <button
              type="button"
              onClick={() => setDismissed(true)}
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
