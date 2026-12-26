"use client";

import React, { createContext, useContext, useEffect, useRef } from "react";
import { useSettings } from "@/hooks/useSettings";
import { useVoiceWS, VoiceWSController } from "@/hooks/useVoiceWS";

type SettingsController = ReturnType<typeof useSettings>;

const VoiceContext = createContext<VoiceWSController | null>(null);
const SettingsContext = createContext<SettingsController | null>(null);

/**
 * Single persistent connection & settings store mounted once in RootLayout.
 * Eliminates WebSocket reconnects, duplicate REST fetches, and "Offline" flashes
 * when switching between Session, Analytics, Tools, Settings, and Setup tabs.
 */
export function AppDataProvider({ children }: { children: React.ReactNode }) {
  const voice = useVoiceWS();
  const settings = useSettings();
  const wasConnectedRef = useRef(false);

  // Whenever the local sidecar finishes cold-starting (Offline -> Live), immediately
  // refresh settings, hardware & Ollama status so stale "Ollama: Offline" disappears!
  useEffect(() => {
    if (voice.connected && !wasConnectedRef.current) {
      settings.refreshAll(true).catch(() => {});
    }
    wasConnectedRef.current = voice.connected;
  }, [voice.connected, settings]);

  // If sidecar is live but Ollama is still waking up, poll softly until Online (max ~30s)
  useEffect(() => {
    if (!voice.connected) return;
    if (settings.hardware?.ollama?.reachable) return;
    let tries = 0;
    const id = window.setInterval(() => {
      tries += 1;
      if (tries > 10) {
        window.clearInterval(id);
        return;
      }
      settings.refreshAll(true).catch(() => {});
    }, 3000);
    return () => window.clearInterval(id);
  }, [voice.connected, settings.hardware?.ollama?.reachable]);

  return (
    <VoiceContext.Provider value={voice}>
      <SettingsContext.Provider value={settings}>
        {children}
      </SettingsContext.Provider>
    </VoiceContext.Provider>
  );
}

export function useAppVoice(): VoiceWSController {
  const ctx = useContext(VoiceContext);
  if (!ctx) throw new Error("useAppVoice must be used inside AppDataProvider");
  return ctx;
}

export function useAppSettings(): SettingsController {
  const ctx = useContext(SettingsContext);
  if (!ctx) throw new Error("useAppSettings must be used inside AppDataProvider");
  return ctx;
}
