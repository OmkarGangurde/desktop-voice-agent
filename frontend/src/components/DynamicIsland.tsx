"use client";

import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  Bell,
  Camera,
  Check,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  LayoutDashboard,
  Maximize2,
  Mic,
  MicOff,
  Monitor,
  Music,
  Pause,
  Phone,
  PhoneOff,
  Pin,
  PinOff,
  Play,
  RotateCcw,
  RotateCw,
  SkipBack,
  SkipForward,
  Sparkles,
  Volume2,
  VolumeX,
  Wrench,
  X,
} from "lucide-react";
import {
  ConfirmRequest,
  LiveToast,
  MediaSessionItem,
  MediaState,
  PhoneEvent,
  ReminderCountdown,
  SetupGate,
  SystemAudioState,
  VoiceState,
} from "@/hooks/types";
import { AudioWaveform } from "./AudioWaveform";

type MediaAction =
  | "play"
  | "pause"
  | "play_pause"
  | "next"
  | "previous"
  | "stop"
  | "seek_forward"
  | "seek_backward"
  | "fullscreen"
  | "mute_player"
  | "mute_on"
  | "mute_off";

interface DynamicIslandProps {
  state: VoiceState;
  audioLevel?: number;
  partialTranscript?: string;
  providerLabel?: string | null;
  statusMessage?: string | null;
  toolLabel?: string | null;
  toolElapsedMs?: number;
  pendingConfirm?: ConfirmRequest | null;
  mediaState?: MediaState | null;
  systemAudio?: SystemAudioState | null;
  liveToast?: LiveToast | null;
  phoneEvent?: PhoneEvent | null;
  onDismissPhone?: () => void;
  onAnswerPhone?: () => void;
  onDeclinePhone?: () => void;
  onCallPhone?: (target: string) => void;
  onOpenPhoneLink?: () => void;
  reminderCountdown?: ReminderCountdown | null;
  setupGate?: SetupGate | null;
  onOpenSetup?: () => void;
  updateVersion?: string | null;
  onOpenUpdate?: () => void;
  reducedMotion?: boolean;
  onPrimaryClick?: () => void;
  onBargeIn?: () => void;
  onApprove?: (id: string) => void;
  onCancel?: (id: string) => void;
  onMediaControl?: (action: MediaAction, opts?: { target_app?: string; tab_id?: number; seconds?: number }) => void;
  onSelectMediaPlayer?: (app: string) => void;
  onSetAppVolume?: (app: string, levelPercent: number) => void;
  onFocusPlayer?: (app: string) => void;
  onQuickScreenshot?: () => void;
  onQuickVolume?: (delta: number) => void;
  onQuickMute?: () => void;
  onQuickDesktop?: () => void;
  onToggleDashboard?: () => void;
  micMuted?: boolean;
  onToggleMic?: () => void;
  onStartDrag?: () => void;
  onExpandChange?: (expanded: boolean, mode: "media" | "quick") => void;
}

const DIMENSIONS: Record<VoiceState, { width: number; height: number; radius: number }> = {
  idle: { width: 120, height: 32, radius: 999 },
  listening: { width: 300, height: 44, radius: 999 },
  thinking: { width: 280, height: 44, radius: 999 },
  tool_running: { width: 340, height: 68, radius: 24 },
  awaiting_confirmation: { width: 380, height: 128, radius: 26 },
  speaking: { width: 320, height: 52, radius: 999 },
  degraded: { width: 328, height: 48, radius: 999 },
  error: { width: 328, height: 48, radius: 999 },
};

const SPRING = {
  type: "spring" as const,
  stiffness: 480,
  damping: 36,
  mass: 0.68,
};

function formatClock(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${String(rem).padStart(2, "0")}`;
}

function appBadgeStyle(app: string): { bg: string; text: string; short: string; tone: "emerald" | "sky" | "violet" } {
  const low = (app || "").toLowerCase();
  if (low.includes("youtube")) return { bg: "bg-red-500/20 border-red-400/35", text: "text-red-300", short: "YT", tone: "emerald" };
  if (low.includes("vlc")) return { bg: "bg-orange-500/20 border-orange-400/35", text: "text-orange-300", short: "VLC", tone: "emerald" };
  if (low.includes("spotify")) return { bg: "bg-emerald-500/20 border-emerald-400/35", text: "text-emerald-300", short: "SP", tone: "emerald" };
  if (low.includes("netflix")) return { bg: "bg-rose-500/20 border-rose-400/35", text: "text-rose-300", short: "N", tone: "emerald" };
  if (low.includes("prime")) return { bg: "bg-sky-500/20 border-sky-400/35", text: "text-sky-300", short: "PV", tone: "sky" };
  if (low.includes("twitch")) return { bg: "bg-violet-500/20 border-violet-400/35", text: "text-violet-300", short: "TW", tone: "violet" };
  if (low.includes("hotstar")) return { bg: "bg-blue-500/20 border-blue-400/35", text: "text-blue-300", short: "HS", tone: "sky" };
  return { bg: "bg-white/10 border-white/20", text: "text-zinc-200", short: "", tone: "emerald" };
}

export function DynamicIsland({
  state,
  audioLevel = 0.25,
  partialTranscript = "",
  providerLabel = "Groq",
  statusMessage = null,
  toolLabel = "Running tool…",
  toolElapsedMs = 0,
  pendingConfirm = null,
  mediaState = null,
  systemAudio = null,
  liveToast = null,
  phoneEvent = null,
  onDismissPhone,
  onAnswerPhone,
  onDeclinePhone,
  onCallPhone,
  onOpenPhoneLink,
  reminderCountdown = null,
  setupGate = null,
  onOpenSetup,
  updateVersion = null,
  onOpenUpdate,
  reducedMotion = false,
  onPrimaryClick,
  onBargeIn,
  onApprove,
  onCancel,
  onMediaControl,
  onSelectMediaPlayer,
  onSetAppVolume,
  onFocusPlayer,
  onQuickScreenshot,
  onQuickVolume,
  onQuickMute,
  onQuickDesktop,
  onToggleDashboard,
  micMuted = false,
  onToggleMic,
  onStartDrag,
  onExpandChange,
}: DynamicIslandProps) {
  const [nowSec, setNowSec] = useState<number>(() => Math.floor(Date.now() / 1000));
  const [hovered, setHovered] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [tab, setTab] = useState<"media" | "quick">("media");
  const [selectedAppKey, setSelectedAppKey] = useState<string | null>(null);
  const [optimisticPlaying, setOptimisticPlaying] = useState<Record<string, { val: boolean; ts: number }>>({});
  const [optimisticMuted, setOptimisticMuted] = useState<Record<string, { val: boolean; ts: number }>>({});
  const [optimisticVol, setOptimisticVol] = useState<Record<string, { val: number; ts: number }>>({});
  const volTimerRef = React.useRef<number | null>(null);
  const leaveTimerRef = React.useRef<number | null>(null);

  const handleMouseEnter = () => {
    if (leaveTimerRef.current !== null) {
      window.clearTimeout(leaveTimerRef.current);
      leaveTimerRef.current = null;
    }
    setHovered(true);
  };

  const handleMouseLeave = () => {
    // 260ms grace prevents resize/reposition mouseleave flicker loop!
    if (leaveTimerRef.current !== null) window.clearTimeout(leaveTimerRef.current);
    leaveTimerRef.current = window.setTimeout(() => {
      setHovered(false);
      leaveTimerRef.current = null;
    }, 260);
  };

  useEffect(() => {
    return () => {
      if (leaveTimerRef.current !== null) window.clearTimeout(leaveTimerRef.current);
    };
  }, []);

  const sessions: MediaSessionItem[] =
    mediaState?.sessions && mediaState.sessions.length > 0
      ? mediaState.sessions
      : mediaState?.active && mediaState.title
      ? [mediaState]
      : [];

  // Lock onto selected player by app name so session re-ordering never switches VLC -> YouTube!
  const matchedIdx = selectedAppKey
    ? sessions.findIndex((s) => `${s.app}::${s.title}` === selectedAppKey || s.app === selectedAppKey.split("::")[0])
    : -1;
  const safeIdx = matchedIdx >= 0 ? matchedIdx : 0;
  const rawActiveMedia: MediaSessionItem | null = sessions[safeIdx] ?? null;

  const optKey = rawActiveMedia ? rawActiveMedia.app : "";
  const optEntry = optKey ? optimisticPlaying[optKey] : undefined;
  const optMuteEntry = optKey ? optimisticMuted[optKey] : undefined;
  const optVolEntry = optKey ? optimisticVol[optKey] : undefined;
  const activeMedia: MediaSessionItem | null = rawActiveMedia
    ? {
        ...rawActiveMedia,
        playing: optEntry && Date.now() - optEntry.ts < 1500 ? optEntry.val : rawActiveMedia.playing,
        muted: optMuteEntry && Date.now() - optMuteEntry.ts < 1500 ? optMuteEntry.val : Boolean(rawActiveMedia.muted),
        volume_percent:
          optVolEntry && Date.now() - optVolEntry.ts < 1500
            ? optVolEntry.val
            : typeof rawActiveMedia.volume_percent === "number"
            ? rawActiveMedia.volume_percent
            : 100,
      }
    : null;

  const setupRequired = Boolean(setupGate && !setupGate.complete);
  const showPhone = !setupRequired && Boolean(phoneEvent) && state !== "awaiting_confirmation";
  const showToast = !setupRequired && !showPhone && state === "idle" && Boolean(liveToast?.text);
  // Allow seamless hover/pin access to Now Playing & Quick during listening, thinking, speaking, tool_running!
  const canExpand = !setupRequired && state !== "awaiting_confirmation" && !showToast && !showPhone;
  const expanded = canExpand && (hovered || pinned);
  const showMediaCompact = !setupRequired && state === "idle" && !showToast && !expanded && Boolean(activeMedia?.title);
  const showCountdown =
    !setupRequired &&
    state === "idle" &&
    !showToast &&
    !expanded &&
    !showMediaCompact &&
    Boolean(reminderCountdown?.active && reminderCountdown.due_ts > nowSec);
  const setupExpanded = setupRequired && (hovered || pinned);

  const cycleSession = (dir: -1 | 1) => {
    if (sessions.length <= 1) return;
    const next = sessions[(safeIdx + dir + sessions.length) % sessions.length];
    if (next) {
      setSelectedAppKey(`${next.app}::${next.title}`);
      onSelectMediaPlayer?.(next.app);
    }
  };

  useEffect(() => {
    onExpandChange?.(expanded, tab);
  }, [expanded, tab, onExpandChange]);

  useEffect(() => {
    if (!reminderCountdown?.active) return;
    const t = window.setInterval(() => setNowSec(Math.floor(Date.now() / 1000)), 1000);
    return () => window.clearInterval(t);
  }, [reminderCountdown?.active]);

  useEffect(() => {
    if (showPhone) {
      setHovered(false);
      setPinned(false);
    }
  }, [showPhone]);

  useEffect(() => {
    if (sessions.length === 0 && selectedAppKey !== null) {
      setSelectedAppKey(null);
    }
  }, [sessions.length, selectedAppKey]);

  // Auto-select Quick Actions tab if user hovers idle Island with no media
  useEffect(() => {
    if (!activeMedia && tab === "media" && expanded) {
      setTab("quick");
    } else if (activeMedia && !expanded) {
      setTab("media");
    }
  }, [activeMedia, expanded, tab]);

  const remLeftSec = reminderCountdown?.active
    ? Math.max(0, Math.floor(reminderCountdown.due_ts - nowSec))
    : 0;
  const remLabel = `${String(Math.floor(remLeftSec / 60)).padStart(2, "0")}:${String(remLeftSec % 60).padStart(2, "0")}`;

  const badge = appBadgeStyle(activeMedia?.app || "");
  const hasTimeline = Boolean(activeMedia && (activeMedia.duration_sec ?? 0) > 0);
  const progressPct = hasTimeline
    ? Math.min(100, Math.max(0, ((activeMedia?.position_sec ?? 0) / (activeMedia?.duration_sec || 1)) * 100))
    : 0;

  const dim = setupExpanded
    ? { width: 356, height: 118, radius: 24 }
    : setupRequired
    ? { width: 174, height: 34, radius: 999 }
    : showPhone
    ? { width: 356, height: 62, radius: 999 }
    : showToast
    ? { width: 296, height: 40, radius: 999 }
    : expanded
    ? { width: 376, height: activeMedia && tab === "media" ? 174 : 114, radius: 28 }
    : showMediaCompact
    ? { width: 256, height: 36, radius: 999 }
    : showCountdown
    ? { width: 192, height: 36, radius: 999 }
    : DIMENSIONS[state];

  // Keyboard shortcuts for HITL approval card
  useEffect(() => {
    if (state !== "awaiting_confirmation" || !pendingConfirm) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Enter") {
        e.preventDefault();
        onApprove?.(pendingConfirm.id);
      } else if (e.key === "Escape") {
        e.preventDefault();
        onCancel?.(pendingConfirm.id);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [state, pendingConfirm, onApprove, onCancel]);

  const borderClass =
    setupRequired
      ? "border-amber-400/55 shadow-[0_6px_18px_-4px_rgba(251,191,36,0.34)]"
      : state === "awaiting_confirmation"
      ? "border-amber-400/50 shadow-[0_6px_18px_-4px_rgba(251,191,36,0.32)]"
      : state === "error" || state === "degraded"
      ? "border-rose-400/40 shadow-[0_6px_16px_-4px_rgba(251,113,133,0.28)]"
      : state === "listening"
      ? "border-sky-400/40 shadow-[0_6px_18px_-4px_rgba(96,165,250,0.32)]"
      : state === "speaking"
      ? "border-emerald-400/35 shadow-[0_6px_16px_-4px_rgba(52,211,153,0.28)]"
      : expanded
      ? "border-white/18 shadow-[0_8px_22px_-6px_rgba(0,0,0,0.72)]"
      : "border-white/15 shadow-[0_4px_12px_-3px_rgba(0,0,0,0.58)]";

  const handleClick = () => {
    if (setupRequired) {
      onOpenSetup?.();
    } else if (state === "speaking") {
      onBargeIn?.();
    } else if (state === "idle" && !expanded) {
      onPrimaryClick?.();
    }
  };

  const confirmSummary = pendingConfirm
    ? String(pendingConfirm.args?.command || pendingConfirm.args?.app_name || pendingConfirm.summary)
    : "powershell: Get-Process";

  return (
    <motion.div
      role="status"
      aria-live="polite"
      onClick={handleClick}
      onMouseDown={(e) => {
        if (e.ctrlKey && e.shiftKey && e.button === 0) {
          e.preventDefault();
          e.stopPropagation();
          onStartDrag?.();
        }
      }}
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      title="Ctrl+Shift+Drag to move"
      animate={{
        width: dim.width,
        height: dim.height,
        borderRadius: dim.radius,
      }}
      style={{ transformOrigin: "top center", willChange: "width, height, border-radius" }}
      transition={reducedMotion ? { duration: 0.1 } : SPRING}
      className={`relative overflow-hidden select-none bg-zinc-950/92 backdrop-blur-2xl border ${borderClass} flex items-center justify-center text-zinc-100 ring-1 ring-inset ring-white/8 ${
        state === "idle" || state === "speaking" ? "cursor-pointer" : ""
      }`}
    >
      {state === "thinking" && (
        <div className="pointer-events-none absolute inset-0 island-shimmer opacity-60" />
      )}

      <AnimatePresence mode="wait" initial={false}>
        {setupRequired && (
          <motion.div
            key={setupExpanded ? "setup-expanded" : "setup-compact"}
            initial={{ opacity: 0, scale: 0.94 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.94 }}
            transition={{ duration: 0.14 }}
            onClick={(e) => {
              e.stopPropagation();
              onOpenSetup?.();
            }}
            className={`w-full h-full flex cursor-pointer ${
              setupExpanded ? "flex-col justify-between p-3.5 gap-2" : "items-center justify-center gap-2 px-3"
            }`}
          >
            {setupExpanded ? (
              <>
                <div className="flex items-start gap-2.5 min-w-0">
                  <div className="h-7 w-7 rounded-xl bg-amber-500/20 border border-amber-400/35 text-amber-300 flex items-center justify-center shrink-0">
                    <AlertTriangle className="h-3.5 w-3.5" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="text-[12px] font-semibold text-amber-200">
                      Setup Required to Start Mama
                    </p>
                    <p className="text-[10.5px] text-zinc-300 line-clamp-2 mt-0.5">
                      {setupGate?.missing?.length
                        ? `Missing: ${setupGate.missing[0]}`
                        : "Finish the 4-step Setup wizard to unlock voice & tasks."}
                    </p>
                  </div>
                </div>
                <div className="flex items-center justify-end">
                  <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-[11px] font-semibold bg-amber-400 hover:bg-amber-300 text-zinc-950">
                    Open Setup <ExternalLink className="h-3 w-3" />
                  </span>
                </div>
              </>
            ) : (
              <>
                <span className="h-2 w-2 rounded-full bg-amber-400 animate-pulse shadow-[0_0_8px_rgba(251,191,36,0.9)]" />
                <span className="text-[11.5px] font-semibold text-amber-200 truncate">
                  Setup required
                </span>
              </>
            )}
          </motion.div>
        )}

        {!setupRequired && showPhone && phoneEvent && (
          <motion.div
            key={`phone-${phoneEvent.id}`}
            initial={{ opacity: 0, scale: 0.94, y: -2 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.94, y: -2 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            onClick={(e) => {
              e.stopPropagation();
              onDismissPhone?.();
            }}
            title="Click to dismiss"
            className="w-full h-full flex items-center gap-3 px-3.5 cursor-pointer"
          >
            {/* Leading Apple-style icon badge */}
            <div className="relative shrink-0">
              <div
                className={`h-9 w-9 rounded-full border flex items-center justify-center ${
                  phoneEvent.kind === "call"
                    ? "bg-emerald-500/20 border-emerald-400/40 text-emerald-300 shadow-[0_0_16px_-4px_rgba(52,211,153,0.75)]"
                    : phoneEvent.kind === "message"
                    ? "bg-sky-500/20 border-sky-400/35 text-sky-300"
                    : "bg-white/10 border-white/15 text-zinc-200"
                }`}
              >
                {phoneEvent.kind === "call" ? (
                  <Phone className="h-4 w-4 animate-pulse" />
                ) : (
                  <Bell className="h-4 w-4" />
                )}
              </div>
              {phoneEvent.kind === "call" && (
                <span className="absolute -top-0.5 -right-0.5 h-2.5 w-2.5 rounded-full bg-emerald-400 ring-2 ring-zinc-950 animate-ping" />
              )}
            </div>

            {/* Title + preview */}
            <div className="min-w-0 flex-1 leading-tight">
              <p className="text-[12.5px] font-semibold tracking-tight text-white truncate">
                {phoneEvent.sender}
              </p>
              <p className="text-[11px] text-zinc-400 truncate mt-0.5">
                {phoneEvent.preview ||
                  (phoneEvent.kind === "call" ? "Incoming call" : phoneEvent.app)}
              </p>
            </div>

            {/* Trailing compact source pill */}
            <span
              className={`shrink-0 text-[9.5px] font-medium px-2 py-0.5 rounded-full border ${
                phoneEvent.kind === "call"
                  ? "bg-emerald-500/15 border-emerald-400/30 text-emerald-200"
                  : phoneEvent.kind === "message"
                  ? "bg-sky-500/12 border-sky-400/25 text-sky-200"
                  : "bg-white/8 border-white/12 text-zinc-300"
              }`}
            >
              {phoneEvent.platform === "iphone"
                ? "iPhone"
                : phoneEvent.platform === "android"
                ? "Android"
                : phoneEvent.app || "Windows"}
            </span>
          </motion.div>
        )}

        {!setupRequired && !showPhone && showToast && liveToast && (
          <motion.div
            key={`toast-${liveToast.id}`}
            initial={{ opacity: 0, scale: 0.94 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.94 }}
            transition={{ duration: 0.14 }}
            className="w-full flex items-center justify-center gap-2 px-3.5"
          >
            <Check className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
            <span className="text-[12px] font-medium text-zinc-100 truncate">
              {liveToast.text}
            </span>
          </motion.div>
        )}

        {!setupRequired && !showPhone && expanded && (
          <motion.div
            key="expanded"
            initial={{ opacity: 0, scale: 0.96 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.96 }}
            transition={{ duration: 0.11, ease: [0.22, 1, 0.36, 1] }}
            style={{ transformOrigin: "top center" }}
            onClick={(e) => e.stopPropagation()}
            className="w-full h-full flex flex-col justify-between p-3 gap-1.5"
          >
            {/* Header Row: Tabs + Switcher + Pin */}
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1 rounded-full bg-white/6 border border-white/10 p-0.5">
                {activeMedia && (
                  <button
                    type="button"
                    onClick={() => setTab("media")}
                    className={`px-2 py-0.5 rounded-full text-[10px] font-medium transition cursor-pointer ${
                      tab === "media" ? "bg-white/16 text-white" : "text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    Now Playing
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setTab("quick")}
                  className={`px-2 py-0.5 rounded-full text-[10px] font-medium transition cursor-pointer ${
                    tab === "quick" || !activeMedia ? "bg-white/16 text-white" : "text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  Quick
                </button>
              </div>

              <div className="flex items-center gap-1">
                {state !== "idle" && (
                  <button
                    type="button"
                    onClick={() => (state === "speaking" ? onBargeIn?.() : undefined)}
                    className={`flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[9px] font-medium border transition ${
                      state === "listening"
                        ? "bg-sky-500/20 border-sky-400/35 text-sky-200"
                        : state === "thinking" || state === "tool_running"
                        ? "bg-violet-500/20 border-violet-400/35 text-violet-200"
                        : state === "speaking"
                        ? "bg-emerald-500/20 border-emerald-400/35 text-emerald-200 hover:bg-emerald-500/30 cursor-pointer"
                        : "bg-rose-500/20 border-rose-400/35 text-rose-200"
                    }`}
                    title={state === "speaking" ? "Click to interrupt speech" : statusMessage || state}
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        state === "listening"
                          ? "bg-sky-400 animate-pulse"
                          : state === "thinking" || state === "tool_running"
                          ? "bg-violet-300 animate-pulse"
                          : state === "speaking"
                          ? "bg-emerald-400 animate-pulse"
                          : "bg-rose-400"
                      }`}
                    />
                    {state === "listening"
                      ? "Listening"
                      : state === "thinking"
                      ? "Thinking"
                      : state === "tool_running"
                      ? "Working"
                      : state === "speaking"
                      ? "Stop"
                      : "Issue"}
                  </button>
                )}
                {activeMedia && sessions.length > 1 && tab === "media" && (
                  <div className="flex items-center gap-0.5 rounded-full bg-white/6 border border-white/10 px-1 py-0.5">
                    <button
                      type="button"
                      onClick={() => cycleSession(-1)}
                      className="text-zinc-300 hover:text-white cursor-pointer"
                      aria-label="Previous player"
                    >
                      <ChevronLeft className="h-3 w-3" />
                    </button>
                    <span className="text-[9px] tabular-nums text-zinc-300 px-0.5">
                      {safeIdx + 1}/{sessions.length}
                    </span>
                    <button
                      type="button"
                      onClick={() => cycleSession(1)}
                      className="text-zinc-300 hover:text-white cursor-pointer"
                      aria-label="Next player"
                    >
                      <ChevronRight className="h-3 w-3" />
                    </button>
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => onToggleMic?.()}
                  className={`p-1 rounded-full transition cursor-pointer ${
                    micMuted
                      ? "bg-rose-500/20 text-rose-300 hover:bg-rose-500/30"
                      : "text-emerald-300 hover:bg-white/10"
                  }`}
                  title={micMuted ? "Unmute mic (resume hands-free)" : "Mute mic (pause listening)"}
                  aria-label={micMuted ? "Unmute microphone" : "Mute microphone"}
                >
                  {micMuted ? <MicOff className="h-3 w-3" /> : <Mic className="h-3 w-3" />}
                </button>
                <button
                  type="button"
                  onClick={() => onToggleDashboard?.()}
                  className="p-1 rounded-full text-zinc-400 hover:bg-white/10 hover:text-white transition cursor-pointer"
                  title="Open / Close Dashboard"
                  aria-label="Open or close Dashboard"
                >
                  <LayoutDashboard className="h-3 w-3" />
                </button>
                {updateVersion && (
                  <button
                    type="button"
                    onClick={() => onOpenUpdate?.()}
                    className="px-1.5 py-0.5 rounded-full bg-sky-500/25 border border-sky-400/40 text-sky-200 hover:bg-sky-400/35 text-[9px] font-semibold transition cursor-pointer"
                    title={`Mama v${updateVersion} available — click to open Dashboard & update`}
                  >
                    ↑{updateVersion}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setPinned((p) => !p)}
                  className={`p-1 rounded-full transition cursor-pointer ${
                    pinned ? "bg-sky-500/25 text-sky-300" : "text-zinc-400 hover:bg-white/10 hover:text-white"
                  }`}
                  title={pinned ? "Unpin Island" : "Pin Island open"}
                  aria-label={pinned ? "Unpin Island" : "Pin Island open"}
                >
                  {pinned ? <PinOff className="h-3 w-3" /> : <Pin className="h-3 w-3" />}
                </button>
              </div>
            </div>

            {activeMedia && tab === "media" ? (
              <>
                {/* Track Info Row (click badge to focus player window) */}
                <button
                  type="button"
                  onClick={() => onFocusPlayer?.(activeMedia.app)}
                  className="w-full flex items-center gap-2.5 min-w-0 text-left hover:bg-white/5 rounded-xl px-1.5 py-1 transition cursor-pointer"
                  title={`Click to bring ${activeMedia.app} to front`}
                >
                  <div className={`h-8 w-8 rounded-xl border flex items-center justify-center shrink-0 text-[9px] font-bold ${badge.bg} ${badge.text}`}>
                    {badge.short || <Music className="h-3.5 w-3.5" />}
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="text-[12px] font-semibold text-white truncate leading-tight">
                      {activeMedia.title}
                    </p>
                    <p className="text-[10px] text-zinc-400 truncate leading-tight mt-0.5 flex items-center gap-1">
                      <span>{activeMedia.artist || activeMedia.app}</span>
                      <ExternalLink className="h-2.5 w-2.5 opacity-60 shrink-0" />
                    </p>
                  </div>
                  <AudioWaveform
                    level={activeMedia.playing ? 0.52 : 0.12}
                    active={activeMedia.playing}
                    bars={4}
                    tone={badge.tone}
                    reducedMotion={reducedMotion}
                  />
                </button>

                {/* Live Timeline (GSMTC only) */}
                {hasTimeline && (
                  <div className="flex items-center gap-2 px-1">
                    <span className="text-[9px] tabular-nums text-zinc-400 w-7">
                      {formatClock(activeMedia.position_sec ?? 0)}
                    </span>
                    <div className="flex-1 h-1 rounded-full bg-white/12 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-emerald-400 transition-all duration-500"
                        style={{ width: `${progressPct}%` }}
                      />
                    </div>
                    <span className="text-[9px] tabular-nums text-zinc-400 w-7 text-right">
                      {formatClock(activeMedia.duration_sec ?? 0)}
                    </span>
                  </div>
                )}

                {/* Tactile Media Control Strip */}
                <div className="flex items-center justify-between gap-1 px-1">
                  <button
                    type="button"
                    onClick={() => onMediaControl?.("seek_backward", { target_app: activeMedia.app, tab_id: activeMedia.tab_id, seconds: 10 })}
                    className="flex items-center gap-0.5 px-2 py-1 rounded-full bg-white/6 hover:bg-white/14 text-[10px] text-zinc-200 cursor-pointer"
                    title="Rewind 10s"
                  >
                    <RotateCcw className="h-3 w-3" /> 10s
                  </button>
                  <button
                    type="button"
                    onClick={() => onMediaControl?.("previous", { target_app: activeMedia.app, tab_id: activeMedia.tab_id })}
                    className="p-1.5 rounded-full hover:bg-white/12 text-zinc-200 cursor-pointer"
                    aria-label="Previous"
                  >
                    <SkipBack className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const targetApp = activeMedia.app;
                      setOptimisticPlaying((prev) => ({
                        ...prev,
                        [targetApp]: { val: !activeMedia.playing, ts: Date.now() },
                      }));
                      onMediaControl?.("play_pause", { target_app: targetApp, tab_id: activeMedia.tab_id });
                    }}
                    className="h-7 w-7 rounded-full bg-white text-zinc-950 hover:bg-zinc-200 flex items-center justify-center cursor-pointer shadow-sm"
                    aria-label="Play or pause"
                  >
                    {activeMedia.playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5 ml-0.5" />}
                  </button>
                  <button
                    type="button"
                    onClick={() => onMediaControl?.("next", { target_app: activeMedia.app, tab_id: activeMedia.tab_id })}
                    className="p-1.5 rounded-full hover:bg-white/12 text-zinc-200 cursor-pointer"
                    aria-label="Next"
                  >
                    <SkipForward className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onMediaControl?.("seek_forward", { target_app: activeMedia.app, tab_id: activeMedia.tab_id, seconds: 10 })}
                    className="flex items-center gap-0.5 px-2 py-1 rounded-full bg-white/6 hover:bg-white/14 text-[10px] text-zinc-200 cursor-pointer"
                    title="Fast-forward 10s"
                  >
                    10s <RotateCw className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const targetApp = activeMedia.app;
                      const nextMuted = !Boolean(activeMedia.muted);
                      setOptimisticMuted((prev) => ({
                        ...prev,
                        [targetApp]: { val: nextMuted, ts: Date.now() },
                      }));
                      onMediaControl?.(nextMuted ? "mute_on" : "mute_off", { target_app: targetApp, tab_id: activeMedia.tab_id });
                    }}
                    className={`p-1.5 rounded-full hover:bg-white/12 cursor-pointer transition ${
                      activeMedia.muted ? "text-rose-300 bg-rose-500/15" : "text-zinc-300"
                    }`}
                    title={activeMedia.muted ? `Unmute ${activeMedia.app}` : `Mute ${activeMedia.app}`}
                    aria-label={activeMedia.muted ? "Unmute player" : "Mute player"}
                  >
                    {activeMedia.muted ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
                  </button>
                  <button
                    type="button"
                    onClick={() => onMediaControl?.("fullscreen", { target_app: activeMedia.app, tab_id: activeMedia.tab_id })}
                    className="p-1.5 rounded-full hover:bg-white/12 text-zinc-300 cursor-pointer"
                    title="Fullscreen"
                  >
                    <Maximize2 className="h-3.5 w-3.5" />
                  </button>
                </div>

                {/* Live Per-Player Volume Slider */}
                <div className="flex items-center gap-2 px-1.5 pt-0.5">
                  <button
                    type="button"
                    onClick={() => {
                      const targetApp = activeMedia.app;
                      const nextMuted = !Boolean(activeMedia.muted);
                      setOptimisticMuted((prev) => ({
                        ...prev,
                        [targetApp]: { val: nextMuted, ts: Date.now() },
                      }));
                      onMediaControl?.(nextMuted ? "mute_on" : "mute_off", { target_app: targetApp, tab_id: activeMedia.tab_id });
                    }}
                    className={`shrink-0 transition cursor-pointer ${
                      activeMedia.muted ? "text-rose-300" : "text-zinc-400 hover:text-zinc-200"
                    }`}
                    title={activeMedia.muted ? `Unmute ${activeMedia.app}` : `Mute ${activeMedia.app}`}
                    aria-label="Toggle player mute"
                  >
                    {activeMedia.muted ? <VolumeX className="h-3 w-3" /> : <Volume2 className="h-3 w-3" />}
                  </button>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    step={2}
                    value={activeMedia.muted ? 0 : activeMedia.volume_percent ?? 100}
                    aria-label={`${activeMedia.app} volume`}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      const targetApp = activeMedia.app;
                      setOptimisticVol((prev) => ({ ...prev, [targetApp]: { val, ts: Date.now() } }));
                      if (val > 0 && activeMedia.muted) {
                        setOptimisticMuted((prev) => ({ ...prev, [targetApp]: { val: false, ts: Date.now() } }));
                      }
                      if (volTimerRef.current !== null) window.clearTimeout(volTimerRef.current);
                      volTimerRef.current = window.setTimeout(() => {
                        onSetAppVolume?.(targetApp, val);
                        volTimerRef.current = null;
                      }, 45);
                    }}
                    className="flex-1 h-1 accent-emerald-400 bg-white/15 rounded-full cursor-pointer"
                  />
                  <span className="text-[9px] tabular-nums text-zinc-400 w-7 text-right shrink-0">
                    {activeMedia.muted ? "0%" : `${activeMedia.volume_percent ?? 100}%`}
                  </span>
                </div>
              </>
            ) : (
              /* Quick Control Center Actions (clean 5-button layout, no redundant % button) */
              <div className="grid grid-cols-5 gap-1.5 pt-1">
                {[
                  { label: "Talk", icon: Mic, onClick: () => onPrimaryClick?.(), accent: "text-sky-300 bg-sky-500/15 border-sky-400/25" },
                  { label: "Shot", icon: Camera, onClick: () => onQuickScreenshot?.(), accent: "text-emerald-300 bg-emerald-500/15 border-emerald-400/25" },
                  { label: "Vol -", icon: Volume2, onClick: () => onQuickVolume?.(-10), accent: "text-zinc-200 bg-white/8 border-white/12" },
                  { label: "Vol +", icon: Volume2, onClick: () => onQuickVolume?.(10), accent: "text-zinc-200 bg-white/8 border-white/12" },
                  { label: "Desk", icon: Monitor, onClick: () => onQuickDesktop?.(), accent: "text-violet-200 bg-violet-500/15 border-violet-400/25" },
                ].map((btn) => {
                  const Icon = btn.icon;
                  return (
                    <button
                      key={btn.label}
                      type="button"
                      onClick={btn.onClick}
                      className={`flex flex-col items-center justify-center gap-1 py-2 rounded-xl border text-[9.5px] font-medium hover:brightness-125 transition cursor-pointer ${btn.accent}`}
                    >
                      <Icon className="h-3.5 w-3.5" />
                      <span>{btn.label}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </motion.div>
        )}

        {!setupRequired && !showPhone && !expanded && showMediaCompact && activeMedia && (
          <motion.div
            key="media-compact"
            initial={{ opacity: 0, scale: 0.94 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.94 }}
            transition={{ duration: 0.14 }}
            className="w-full flex items-center justify-between gap-2 px-3"
          >
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <div className={`h-5 w-5 rounded-full border flex items-center justify-center shrink-0 text-[8px] font-bold ${badge.bg} ${badge.text}`}>
                {badge.short || <Music className="h-2.5 w-2.5" />}
              </div>
              <p className="text-[11px] font-medium text-zinc-100 truncate">
                {activeMedia.title}
              </p>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              {activeMedia.muted && <VolumeX className="h-3 w-3 text-rose-300 shrink-0" />}
              {sessions.length > 1 && (
                <span className="text-[9px] tabular-nums px-1.5 py-0.5 rounded-full bg-white/8 text-zinc-300">
                  {safeIdx + 1}/{sessions.length}
                </span>
              )}
              <AudioWaveform
                level={activeMedia.playing && !activeMedia.muted ? 0.55 : 0.12}
                active={activeMedia.playing && !activeMedia.muted}
                bars={4}
                tone={badge.tone}
                reducedMotion={reducedMotion}
              />
            </div>
          </motion.div>
        )}

        {!setupRequired && !showPhone && !expanded && showCountdown && reminderCountdown && (
          <motion.div
            key="countdown"
            initial={{ opacity: 0, scale: 0.94 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.94 }}
            transition={{ duration: 0.14 }}
            className="w-full flex items-center justify-between gap-2 px-3"
          >
            <div className="flex items-center gap-1.5 min-w-0">
              <Bell className="h-3 w-3 text-amber-300 shrink-0" />
              <span className="text-[11px] text-zinc-200 truncate">
                {reminderCountdown.text || "Reminder"}
              </span>
            </div>
            <span className="text-[11px] font-semibold tabular-nums text-amber-200 shrink-0">
              {remLabel}
            </span>
          </motion.div>
        )}

        {!setupRequired && !showPhone && state === "idle" && !showToast && !expanded && !showMediaCompact && !showCountdown && (
          <motion.div
            key="idle"
            initial={{ opacity: 0, scale: 0.92 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.92 }}
            transition={{ duration: 0.14 }}
            className="flex items-center gap-2 px-3"
          >
            <motion.span
              className={`h-2 w-2 rounded-full ${
                micMuted
                  ? "bg-rose-400 shadow-[0_0_6px_rgba(251,113,133,0.75)]"
                  : "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]"
              }`}
              animate={reducedMotion || micMuted ? undefined : { opacity: [0.55, 1, 0.55], scale: [0.9, 1.1, 0.9] }}
              transition={{ duration: 2.4, repeat: Infinity, ease: "easeInOut" }}
            />
            <span className="text-[12px] font-medium tracking-tight text-zinc-300 flex items-center gap-1">
              {micMuted ? <MicOff className="h-3 w-3 text-rose-300" /> : null}
              {systemAudio?.muted ? <VolumeX className="h-3 w-3 text-amber-300" /> : null}
              {updateVersion ? <span className="h-1.5 w-1.5 rounded-full bg-sky-400 animate-pulse" title={`Update v${updateVersion} ready`} /> : null}
              Mama
            </span>
          </motion.div>
        )}

        {!setupRequired && !showPhone && state === "listening" && !expanded && (
          <motion.div
            key="listening"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.14 }}
            className="w-full flex items-center justify-between gap-3 px-4"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-sky-400 shadow-[0_0_12px_rgba(96,165,250,0.95)]" />
              <span className="text-[13px] text-zinc-100 truncate">
                {partialTranscript || "Listening…"}
              </span>
            </div>
            <AudioWaveform level={Math.max(0.32, audioLevel)} active tone="sky" reducedMotion={reducedMotion} />
          </motion.div>
        )}

        {!setupRequired && !showPhone && state === "thinking" && !expanded && (
          <motion.div
            key="thinking"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.14 }}
            className="relative z-10 w-full flex items-center justify-between px-4"
          >
            <div className="flex items-center gap-2">
              <Sparkles className="h-3.5 w-3.5 text-violet-300" />
              <span className="text-[13px] font-medium text-zinc-100">Thinking…</span>
            </div>
            <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-white/10 text-zinc-200 border border-white/10">
              {providerLabel || "Auto"}
            </span>
          </motion.div>
        )}

        {!setupRequired && !showPhone && state === "tool_running" && !expanded && (
          <motion.div
            key="tool_running"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.14 }}
            className="w-full flex items-center justify-between px-4 py-2 gap-3"
          >
            <div className="flex items-center gap-3 min-w-0">
              <div className="h-8 w-8 shrink-0 rounded-xl bg-sky-500/15 border border-sky-400/25 flex items-center justify-center">
                <Wrench className="h-4 w-4 text-sky-300" />
              </div>
              <div className="min-w-0">
                <p className="text-[13px] font-medium text-zinc-100 truncate">{toolLabel || "Executing tool…"}</p>
                <p className="text-[11px] text-zinc-400">
                  {toolLabel && toolLabel.startsWith("Step ") ? "Autonomous agent task" : "Windows action"}
                </p>
              </div>
            </div>
            <span className="text-[11px] tabular-nums text-zinc-300 bg-white/5 border border-white/10 px-2 py-1 rounded-lg">
              {toolElapsedMs} ms
            </span>
          </motion.div>
        )}

        {!setupRequired && state === "awaiting_confirmation" && (
          <motion.div
            key="awaiting_confirmation"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            className="w-full h-full flex flex-col justify-between p-3.5"
          >
            <div className="flex items-start gap-2.5">
              <div className="mt-0.5 h-6 w-6 shrink-0 rounded-lg bg-amber-500/15 border border-amber-400/30 flex items-center justify-center">
                <AlertTriangle className="h-3.5 w-3.5 text-amber-300" />
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-[12px] font-semibold tracking-tight text-amber-200">
                  {pendingConfirm?.summary || "Approval Required"}
                </p>
                <p className="mt-0.5 text-[11px] font-mono text-zinc-300 truncate bg-black/40 border border-white/10 rounded-md px-2 py-1">
                  {confirmSummary}
                </p>
              </div>
            </div>
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  if (pendingConfirm) onCancel?.(pendingConfirm.id);
                }}
                className="flex items-center gap-1 text-[11px] font-medium px-3 py-1.5 rounded-full bg-white/8 hover:bg-white/15 border border-white/10 text-zinc-200 transition cursor-pointer"
              >
                <X className="h-3 w-3" /> Cancel <span className="text-zinc-500">Esc</span>
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  if (pendingConfirm) onApprove?.(pendingConfirm.id);
                }}
                className="flex items-center gap-1 text-[11px] font-semibold px-3 py-1.5 rounded-full bg-amber-400 hover:bg-amber-300 text-zinc-950 transition cursor-pointer"
              >
                <Check className="h-3 w-3" /> Approve <span className="text-zinc-800/70">↵</span>
              </button>
            </div>
          </motion.div>
        )}

        {!setupRequired && !showPhone && state === "speaking" && !expanded && (
          <motion.div
            key="speaking"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.14 }}
            className="w-full flex items-center justify-between px-5"
          >
            <AudioWaveform level={Math.max(0.45, audioLevel)} active bars={7} tone="emerald" reducedMotion={reducedMotion} />
            <span className="text-[12px] font-medium text-zinc-200">Tap to interrupt</span>
          </motion.div>
        )}

        {!setupRequired && !showPhone && (state === "degraded" || state === "error") && !expanded && (
          <motion.div
            key="alert"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.14 }}
            className="w-full flex items-center gap-2.5 px-4"
          >
            <AlertTriangle className={`h-4 w-4 shrink-0 ${state === "degraded" ? "text-amber-300" : "text-rose-400"}`} />
            <span className="text-[12px] text-zinc-100 truncate">
              {statusMessage || (state === "degraded" ? "Switched provider" : "Error")}
            </span>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  );
}
