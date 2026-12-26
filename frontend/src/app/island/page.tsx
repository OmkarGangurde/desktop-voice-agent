"use client";

import React, { useEffect } from "react";
import { DynamicIsland } from "@/components/DynamicIsland";
import { useUpdate } from "@/components/UpdateProvider";
import { useSettings } from "@/hooks/useSettings";
import { useVoiceWS } from "@/hooks/useVoiceWS";
import { VoiceState } from "@/hooks/types";

// Exact native window bounding box per state (+ generous glow/DPI pad) so the
// pill never clips or shows scrollbars AND never blocks dashboard navbar clicks!
const ISLAND_WIN_BOUNDS: Record<VoiceState, { w: number; h: number }> = {
  idle: { w: 144, h: 48 },
  listening: { w: 328, h: 64 },
  thinking: { w: 308, h: 64 },
  tool_running: { w: 368, h: 88 },
  awaiting_confirmation: { w: 408, h: 150 },
  speaking: { w: 348, h: 72 },
  degraded: { w: 356, h: 68 },
  error: { w: 356, h: 68 },
};

/**
 * Dedicated transparent, frameless Dynamic Island overlay route.
 * Loaded inside Tauri v2's `island` always-on-top window.
 * Dynamically resizes & repositions in lockstep with voice state & Settings.
 */
export default function IslandOverlayPage() {
  const voice = useVoiceWS();
  const { settings } = useSettings();
  const { update } = useUpdate();
  const [islandExpanded, setIslandExpanded] = React.useState(false);
  const [islandTab, setIslandTab] = React.useState<"media" | "quick">("media");
  const lastSizeRef = React.useRef<string>("");
  const lastDimsRef = React.useRef<{ w: number; h: number }>({ w: 168, h: 72 });
  const shrinkTimerRef = React.useRef<number | null>(null);
  const lastPosPrefRef = React.useRef<string>("");
  const userDraggedRef = React.useRef<boolean>(false);
  const effectiveSettings = voice.liveSettings ?? settings;
  const position = effectiveSettings?.island_position ?? "top_center";
  const reducedMotion = Boolean(effectiveSettings?.reduced_motion);
  const micMuted = effectiveSettings ? !effectiveSettings.hands_free_enabled : false;
  const state = voice.state;

  // Never allow native scrollbars inside the frameless floating pill
  useEffect(() => {
    const prevHtml = document.documentElement.style.overflow;
    const prevBody = document.body.style.overflow;
    document.documentElement.style.overflow = "hidden";
    document.body.style.overflow = "hidden";
    return () => {
      document.documentElement.style.overflow = prevHtml;
      document.body.style.overflow = prevBody;
    };
  }, []);

  // Sync native Tauri window size, placement & visibility with live state + Settings
  useEffect(() => {
    if (typeof window === "undefined") return;
    const isTauri = "__TAURI_INTERNALS__" in window;
    if (!isTauri) return;

    (async () => {
      try {
        const { getCurrentWindow, currentMonitor, LogicalPosition, LogicalSize } =
          await import("@tauri-apps/api/window");
        const win = getCurrentWindow();
        if (position === "tray_only") {
          await win.hide();
          return;
        }
        const setupRequired = Boolean(voice.setupGate && !voice.setupGate.complete);
        const showPhone = !setupRequired && Boolean(voice.phoneEvent) && state !== "awaiting_confirmation";
        const hasToast = !setupRequired && !showPhone && state === "idle" && Boolean(voice.liveToast?.text);
        const hasAnyMedia = Boolean(
          (voice.mediaState?.sessions && voice.mediaState.sessions.length > 0) ||
            (voice.mediaState?.active && voice.mediaState.title)
        );
        const hasMedia = !setupRequired && state === "idle" && !hasToast && !showPhone && hasAnyMedia;
        const hasCountdown =
          !setupRequired &&
          state === "idle" &&
          !hasToast &&
          !showPhone &&
          !hasMedia &&
          Boolean(voice.reminderCountdown?.active);
        const canExpand = !setupRequired && state !== "awaiting_confirmation" && !hasToast && !showPhone;
        // Generous +32px transparent pad keeps the rounded shadow completely unclipped (no box!)
        const bounds = setupRequired
          ? islandExpanded
            ? { w: 388, h: 148 }
            : { w: 206, h: 64 }
          : showPhone
          ? { w: 388, h: 94 }
          : hasToast
          ? { w: 332, h: 72 }
          : canExpand && islandExpanded
          ? { w: 416, h: hasAnyMedia && islandTab === "media" ? 214 : 152 }
          : hasMedia
          ? { w: 296, h: 68 }
          : hasCountdown
          ? { w: 230, h: 68 }
          : {
              w: (ISLAND_WIN_BOUNDS[state] ?? ISLAND_WIN_BOUNDS.idle).w + 24,
              h: (ISLAND_WIN_BOUNDS[state] ?? ISLAND_WIN_BOUNDS.idle).h + 24,
            };
        const sizeKey = `${position}:${bounds.w}x${bounds.h}`;
        const posChanged = lastPosPrefRef.current !== "" && lastPosPrefRef.current !== position;
        if (posChanged) {
          userDraggedRef.current = false;
        }
        lastPosPrefRef.current = position;
        if (lastSizeRef.current !== sizeKey) {
          const shrinking = bounds.w < lastDimsRef.current.w || bounds.h < lastDimsRef.current.h;
          if (shrinkTimerRef.current !== null) {
            window.clearTimeout(shrinkTimerRef.current);
            shrinkTimerRef.current = null;
          }
          const applyBounds = async () => {
            lastSizeRef.current = sizeKey;
            lastDimsRef.current = { w: bounds.w, h: bounds.h };
            const monitor = await currentMonitor();
            if (monitor) {
              const scale = monitor.scaleFactor;
              const area = monitor.workArea;
              const logicalW = area.size.width / scale;
              const logicalH = area.size.height / scale;
              const logicalX = area.position.x / scale;
              const logicalY = area.position.y / scale;
              let targetX = Math.round(logicalX + (logicalW - bounds.w) / 2);
              let targetY =
                position === "bottom_center"
                  ? Math.round(logicalY + logicalH - bounds.h - 4)
                  : Math.round(logicalY + 2);
              if (userDraggedRef.current) {
                try {
                  const [outer, sz] = await Promise.all([win.outerPosition(), win.outerSize()]);
                  const curCenterX = outer.x / scale + sz.width / scale / 2;
                  const curY = outer.y / scale;
                  const minX = logicalX + 4;
                  const maxX = Math.max(minX, logicalX + logicalW - bounds.w - 4);
                  const minY = logicalY + 2;
                  const maxY = Math.max(minY, logicalY + logicalH - bounds.h - 2);
                  targetX = Math.round(Math.min(maxX, Math.max(minX, curCenterX - bounds.w / 2)));
                  targetY = Math.round(Math.min(maxY, Math.max(minY, curY)));
                } catch {}
              }
              const { invoke } = await import("@tauri-apps/api/core");
              const ok = await invoke<boolean>("set_island_bounds", {
                x: targetX,
                y: targetY,
                w: bounds.w,
                h: bounds.h,
              });
              if (!ok) {
                await Promise.all([
                  win.setPosition(new LogicalPosition(targetX, targetY)),
                  win.setSize(new LogicalSize(bounds.w, bounds.h)),
                ]);
              }
            } else {
              await win.setSize(new LogicalSize(bounds.w, bounds.h));
            }
          };
          if (shrinking && !posChanged) {
            // Let the Framer Motion collapse finish cleanly BEFORE tightening OS window bounds
            shrinkTimerRef.current = window.setTimeout(() => {
              shrinkTimerRef.current = null;
              applyBounds().catch(() => {});
            }, 170);
          } else {
            await applyBounds();
          }
        }
        await win.show();
      } catch (err) {
        // Use warn (not error) so Next.js dev overlay never covers the floating pill
        console.warn("[DynamicIsland] Tauri window sync warning:", err);
      }
    })();
  }, [position, state, islandExpanded, islandTab, voice.setupGate, voice.phoneEvent, voice.liveToast, voice.mediaState?.active, voice.mediaState?.title, voice.reminderCountdown?.active]);

  if (position === "tray_only") {
    return (
      <main className="h-screen w-screen overflow-hidden bg-transparent flex items-start justify-center p-1">
        <div className="glass-surface rounded-full px-3.5 py-1.5 text-[11px] text-zinc-400">
          Dynamic Island hidden (Tray Only)
        </div>
      </main>
    );
  }

  return (
    <main
      className={`h-screen w-screen overflow-hidden bg-transparent flex justify-center p-3 ${
        position === "bottom_center" ? "items-end" : "items-start"
      }`}
    >
      <DynamicIsland
        state={voice.state}
        audioLevel={voice.audioLevel}
        partialTranscript={voice.partialTranscript}
        providerLabel={voice.providerLabel}
        statusMessage={voice.statusMessage}
        toolLabel={voice.toolLabel}
        toolElapsedMs={voice.toolElapsedMs}
        pendingConfirm={voice.pendingConfirm}
        mediaState={voice.mediaState}
        systemAudio={voice.systemAudio}
        liveToast={voice.liveToast}
        phoneEvent={voice.phoneEvent}
        onDismissPhone={() => voice.dismissPhoneEvent()}
        onAnswerPhone={() => voice.answerPhoneCall()}
        onDeclinePhone={() => voice.declinePhoneCall()}
        onCallPhone={(t) => voice.callPhone(t)}
        onOpenPhoneLink={() => voice.openPhoneLink()}
        reminderCountdown={voice.reminderCountdown}
        setupGate={voice.setupGate}
        onOpenSetup={() => {
          if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
            import("@tauri-apps/api/core")
              .then(({ invoke }) => invoke("open_setup_dashboard"))
              .catch(() => {});
          }
        }}
        updateVersion={update?.version ?? null}
        onOpenUpdate={() => {
          if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
            import("@tauri-apps/api/core")
              .then(({ invoke }) => invoke("toggle_dashboard"))
              .catch(() => {});
          }
        }}
        reducedMotion={reducedMotion}
        onPrimaryClick={() => voice.pttStart()}
        onBargeIn={() => voice.bargeIn()}
        onApprove={(id) => voice.respondConfirm(id, true)}
        onCancel={(id) => voice.respondConfirm(id, false)}
        onMediaControl={(action, opts) => voice.sendMediaControl(action, opts)}
        onSelectMediaPlayer={(app) => voice.selectMediaPlayer(app)}
        onSetAppVolume={(app, level) => voice.setAppVolume(app, level)}
        onFocusPlayer={(app) => voice.focusMediaPlayer(app)}
        onQuickScreenshot={() => voice.quickScreenshot()}
        onQuickVolume={(delta) => voice.quickAdjustVolume(delta)}
        onQuickMute={() => voice.quickToggleMute()}
        onQuickDesktop={() => voice.quickShowDesktop()}
        micMuted={micMuted}
        onToggleMic={() => voice.setHandsFree(micMuted)}
        onStartDrag={() => {
          if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
            userDraggedRef.current = true;
            import("@tauri-apps/api/window")
              .then(({ getCurrentWindow }) => getCurrentWindow().startDragging())
              .catch(() => {});
          }
        }}
        onToggleDashboard={() => {
          if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
            import("@tauri-apps/api/core")
              .then(({ invoke }) => invoke("toggle_dashboard"))
              .catch(() => {});
          }
        }}
        onExpandChange={(exp, mode) => {
          setIslandExpanded(exp);
          setIslandTab(mode);
        }}
      />
    </main>
  );
}
