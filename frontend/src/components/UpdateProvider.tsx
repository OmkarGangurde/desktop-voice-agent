"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

interface AvailableUpdate {
  version: string;
  body: string;
  download: (
    onEvent?: (ev: { event: string; data?: { contentLength?: number; chunkLength?: number } }) => void
  ) => Promise<void>;
  install: (options?: { restartAfterInstall?: boolean }) => Promise<void>;
}

interface UpdateContextValue {
  update: AvailableUpdate | null;
  bannerDismissed: boolean;
  installing: boolean;
  progress: number | null;
  error: string | null;
  dismissBanner: () => void;
  showBanner: () => void;
  installUpdate: () => Promise<void>;
  checkNow: () => Promise<void>;
}

const UpdateContext = createContext<UpdateContextValue>({
  update: null,
  bannerDismissed: false,
  installing: false,
  progress: null,
  error: null,
  dismissBanner: () => {},
  showBanner: () => {},
  installUpdate: async () => {},
  checkNow: async () => {},
});

export function useUpdate() {
  return useContext(UpdateContext);
}

/**
 * Single shared Tauri v2 updater context for Navbar, UpdateBanner, and Dynamic Island.
 * Calls Rust `prepare_for_update` BEFORE `downloadAndInstall` so the Python sidecar
 * releases locked DLLs (VCOMP140.DLL, MSVCP140_1.dll) cleanly with zero setup errors.
 */
export function UpdateProvider({ children }: { children: React.ReactNode }) {
  const [update, setUpdate] = useState<AvailableUpdate | null>(null);
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const checkingRef = useRef(false);

  const checkNow = useCallback(async () => {
    if (typeof window === "undefined" || !("__TAURI_INTERNALS__" in window)) return;
    if (checkingRef.current) return;
    checkingRef.current = true;
    try {
      const { check } = await import("@tauri-apps/plugin-updater");
      const found = await check();
      if (found) {
        setUpdate({
          version: found.version,
          body: found.body || "",
          download: found.download.bind(found),
          install: found.install.bind(found),
        });
      }
    } catch {
      // Offline or endpoint unreachable — stay silent
    } finally {
      checkingRef.current = false;
    }
  }, []);

  useEffect(() => {
    const t = window.setTimeout(checkNow, 2500);
    const interval = window.setInterval(checkNow, 6 * 60 * 60 * 1000);
    return () => {
      window.clearTimeout(t);
      window.clearInterval(interval);
    };
  }, [checkNow]);

  const installUpdate = useCallback(async () => {
    if (!update || installing) return;
    setInstalling(true);
    setBannerDismissed(false);
    setError(null);
    setProgress(0);
    let total = 0;
    let received = 0;
    try {
      // 1. Download FIRST while Mama stays 100% online & usable!
      await update.download((ev) => {
        if (ev.event === "Started" && ev.data?.contentLength) {
          total = ev.data.contentLength;
        } else if (ev.event === "Progress" && ev.data?.chunkLength) {
          received += ev.data.chunkLength;
          if (total > 0) setProgress(Math.min(100, Math.round((received / total) * 100)));
        } else if (ev.event === "Finished") {
          setProgress(100);
        }
      });
      // 2. Now stop the Python sidecar & wait until zero processes hold vcruntime140.dll
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        try {
          const { invoke } = await import("@tauri-apps/api/core");
          await invoke("prepare_for_update");
        } catch {}
      }
      // 3. Run the Windows installer (auto-relaunches updated app cleanly)
      await update.install({ restartAfterInstall: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed. Please retry.");
      setInstalling(false);
    }
  }, [update, installing]);

  return (
    <UpdateContext.Provider
      value={{
        update,
        bannerDismissed,
        installing,
        progress,
        error,
        dismissBanner: () => setBannerDismissed(true),
        showBanner: () => setBannerDismissed(false),
        installUpdate,
        checkNow,
      }}
    >
      {children}
    </UpdateContext.Provider>
  );
}
