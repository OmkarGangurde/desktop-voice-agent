"use client";

import React, { createContext, useContext } from "react";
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
