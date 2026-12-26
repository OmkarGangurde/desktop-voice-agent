"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AppSettings,
  ChatMessage,
  ConfirmRequest,
  LiveToast,
  MediaState,
  PhoneEvent,
  ReminderCountdown,
  RoutingMode,
  SetupGate,
  SystemAudioState,
  VoiceState,
  getApiBase,
  getWsUrl,
} from "./types";

export interface VoiceWSController {
  connected: boolean;
  state: VoiceState;
  audioLevel: number;
  partialTranscript: string;
  activeProvider: string | null;
  providerLabel: string | null;
  statusMessage: string | null;
  toolLabel: string | null;
  toolElapsedMs: number;
  pendingConfirm: ConfirmRequest | null;
  messages: ChatMessage[];
  lastLatencyMs: number | null;
  liveSettings: AppSettings | null;
  mediaState: MediaState;
  systemAudio: SystemAudioState;
  liveToast: LiveToast | null;
  phoneEvent: PhoneEvent | null;
  dismissPhoneEvent: () => void;
  answerPhoneCall: () => void;
  declinePhoneCall: () => void;
  callPhone: (target: string) => void;
  openPhoneLink: () => void;
  reminderCountdown: ReminderCountdown | null;
  setupGate: SetupGate | null;
  pttStart: () => void;
  pttStop: (text?: string) => void;
  bargeIn: () => void;
  sendText: (text: string, speak?: boolean) => void;
  respondConfirm: (id: string, approved: boolean) => void;
  sendMediaControl: (
    action:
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
      | "mute_off",
    opts?: { target_app?: string; tab_id?: number; seconds?: number }
  ) => void;
  selectMediaPlayer: (app: string) => void;
  setAppVolume: (app: string, levelPercent: number) => void;
  focusMediaPlayer: (app: string) => void;
  quickScreenshot: () => void;
  quickAdjustVolume: (delta: number) => void;
  quickToggleMute: () => void;
  quickShowDesktop: () => void;
  setHandsFree: (enabled: boolean) => void;
  setMode: (mode: RoutingMode) => void;
  clearMessages: () => void;
  overridePreviewState: (next: VoiceState | null) => void;
}

const PROVIDER_BADGES: Record<string, string> = {
  ollama: "Local",
  groq: "Groq",
  gemini: "Gemini",
  openrouter: "OpenRouter",
  custom_openai: "Custom",
};

export function useVoiceWS(): VoiceWSController {
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<number | null>(null);
  const retryDelay = useRef<number>(600);
  const unmounted = useRef<boolean>(false);

  const [connected, setConnected] = useState(false);
  const [liveState, setLiveState] = useState<VoiceState>("idle");
  const [previewState, setPreviewState] = useState<VoiceState | null>(null);
  const [audioLevel, setAudioLevel] = useState(0);
  const [partialTranscript, setPartialTranscript] = useState("");
  const [activeProvider, setActiveProvider] = useState<string | null>(null);
  const [providerLabel, setProviderLabel] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [toolLabel, setToolLabel] = useState<string | null>(null);
  const [toolElapsedMs, setToolElapsedMs] = useState(0);
  const [pendingConfirm, setPendingConfirm] = useState<ConfirmRequest | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null);
  const [liveSettings, setLiveSettings] = useState<AppSettings | null>(null);
  const [mediaState, setMediaState] = useState<MediaState>({
    active: false,
    playing: false,
    title: "",
    artist: "",
    app: "",
    muted: false,
    volume_percent: 100,
    position_sec: 0,
    duration_sec: 0,
    source: "none",
    sessions: [],
  });
  const [systemAudio, setSystemAudio] = useState<SystemAudioState>({
    volume_percent: 100,
    muted: false,
  });
  const [liveToast, setLiveToast] = useState<LiveToast | null>(null);
  const [setupGate, setSetupGate] = useState<SetupGate | null>(null);
  const [phoneEvent, setPhoneEvent] = useState<PhoneEvent | null>(null);
  const [reminderCountdown, setReminderCountdown] = useState<ReminderCountdown | null>(null);
  const toastTimer = useRef<number | null>(null);
  const phoneTimer = useRef<number | null>(null);

  const sendJson = useCallback((payload: Record<string, unknown>) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
    }
  }, []);

  useEffect(() => {
    unmounted.current = false;

    const connect = () => {
      if (unmounted.current) return;
      let ws: WebSocket;
      try {
        ws = new WebSocket(getWsUrl());
      } catch {
        scheduleReconnect();
        return;
      }
      wsRef.current = ws;

      ws.onopen = () => {
        if (unmounted.current) return;
        setConnected(true);
        retryDelay.current = 600;
      };

      ws.onclose = () => {
        if (unmounted.current) return;
        setConnected(false);
        setLiveState("idle");
        setPartialTranscript("");
        setToolLabel(null);
        setAudioLevel(0);
        setMessages((prev) =>
          prev.some((m) => m.streaming)
            ? prev.map((m) => (m.streaming ? { ...m, streaming: false } : m))
            : prev
        );
        wsRef.current = null;
        scheduleReconnect();
      };

      ws.onerror = () => {
        ws.close();
      };

      ws.onmessage = (event) => {
        if (unmounted.current) return;
        let msg: Record<string, unknown>;
        try {
          msg = JSON.parse(String(event.data));
        } catch {
          return;
        }
        const type = String(msg.type || "");
        if (type === "state_change") {
          const next = String(msg.state || "idle") as VoiceState;
          setLiveState(next);
          if (typeof msg.provider === "string") {
            setActiveProvider(msg.provider);
            setProviderLabel(PROVIDER_BADGES[msg.provider] ?? msg.provider);
          }
          setStatusMessage(typeof msg.message === "string" ? msg.message : null);
          if (next === "idle") {
            setPartialTranscript("");
            setToolLabel(null);
            setAudioLevel(0);
          }
        } else if (type === "audio_level") {
          const rms = Number(msg.rms ?? 0);
          const clamped = Number.isFinite(rms)
            ? Math.round(Math.min(1, Math.max(0, rms)) * 50) / 50
            : 0;
          setAudioLevel((prev) => (prev === clamped ? prev : clamped));
        } else if (type === "transcript_partial") {
          setPartialTranscript(String(msg.text || ""));
        } else if (type === "transcript_final") {
          const text = String(msg.text || "").trim();
          setPartialTranscript("");
          if (text) {
            setMessages((prev) => [
              ...prev,
              { id: `u-${Date.now()}-${Math.random()}`, role: "user", content: text },
            ]);
          }
        } else if (type === "provider_status") {
          const p = typeof msg.provider === "string" ? msg.provider : null;
          setActiveProvider(p);
          setProviderLabel(
            typeof msg.label === "string"
              ? msg.label
              : p
              ? PROVIDER_BADGES[p] ?? p
              : null
          );
        } else if (type === "assistant_delta") {
          const delta = String(msg.text || "");
          const lat = typeof msg.latency_ms === "number" ? msg.latency_ms : null;
          const prov = typeof msg.provider === "string" ? msg.provider : null;
          if (lat !== null) setLastLatencyMs(lat);
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.role === "assistant" && last.streaming) {
              return [
                ...prev.slice(0, -1),
                { ...last, content: last.content + delta, provider: prov, latencyMs: lat },
              ];
            }
            return [
              ...prev,
              {
                id: `a-${Date.now()}`,
                role: "assistant",
                content: delta,
                provider: prov,
                latencyMs: lat,
                streaming: true,
              },
            ];
          });
        } else if (type === "assistant_done") {
          const text = String(msg.text || "");
          const lat = typeof msg.latency_ms === "number" ? msg.latency_ms : null;
          const prov = typeof msg.provider === "string" ? msg.provider : null;
          if (lat !== null) setLastLatencyMs(lat);
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.role === "assistant" && last.streaming) {
              return [
                ...prev.slice(0, -1),
                { ...last, content: text, provider: prov, latencyMs: lat, streaming: false },
              ];
            }
            return [
              ...prev,
              {
                id: `a-${Date.now()}`,
                role: "assistant",
                content: text,
                provider: prov,
                latencyMs: lat,
                streaming: false,
              },
            ];
          });
        } else if (type === "tool_status") {
          setLiveState("tool_running");
          setToolLabel(String(msg.label || msg.name || "Running tool…"));
          setToolElapsedMs(Number(msg.elapsed_ms ?? 0));
        } else if (type === "confirm_request") {
          setLiveState("awaiting_confirmation");
          setPendingConfirm({
            id: String(msg.id || ""),
            tool: String(msg.tool || "action"),
            category: String(msg.category || "general"),
            summary: String(msg.summary || "Confirm action"),
            args: (msg.args as Record<string, unknown>) || {},
            destructive: Boolean(msg.destructive),
          });
        } else if (type === "settings_updated") {
          if (msg.settings && typeof msg.settings === "object") {
            setLiveSettings(msg.settings as AppSettings);
          }
        } else if (type === "media_state") {
          setMediaState({
            active: Boolean(msg.active),
            playing: Boolean(msg.playing),
            title: String(msg.title || ""),
            artist: String(msg.artist || ""),
            app: String(msg.app || ""),
            muted: Boolean(msg.muted),
            volume_percent: typeof msg.volume_percent === "number" ? msg.volume_percent : undefined,
            position_sec: Number(msg.position_sec ?? 0),
            duration_sec: Number(msg.duration_sec ?? 0),
            source: String(msg.source || "window"),
            sessions: Array.isArray(msg.sessions) ? (msg.sessions as MediaState[]) : [],
          });
        } else if (type === "system_audio") {
          setSystemAudio({
            volume_percent: Number(msg.volume_percent ?? 100),
            muted: Boolean(msg.muted),
          });
        } else if (type === "live_toast") {
          const duration = Math.max(1200, Math.min(6000, Number(msg.duration_ms ?? 2600)));
          const id = Date.now();
          setLiveToast({ id, kind: String(msg.kind || "info"), text: String(msg.text || "") });
          if (toastTimer.current !== null) window.clearTimeout(toastTimer.current);
          toastTimer.current = window.setTimeout(() => {
            setLiveToast((cur) => (cur && cur.id === id ? null : cur));
          }, duration);
        } else if (type === "phone_event") {
          const ev: PhoneEvent = {
            id: String(msg.id || Date.now()),
            kind: (String(msg.kind || "notification") as PhoneEvent["kind"]),
            platform: (String(msg.platform || "phone_link") as PhoneEvent["platform"]),
            sender: String(msg.sender || "Phone"),
            preview: String(msg.preview || ""),
            app: String(msg.app || "Phone Link"),
            number: typeof msg.number === "string" ? msg.number : "",
            ts: Number(msg.ts || Date.now() / 1000),
          };
          setPhoneEvent(ev);
          if (phoneTimer.current !== null) window.clearTimeout(phoneTimer.current);
          // Auto-hide smoothly: calls 15s, messages 6s, general Windows/app notifications 4.5s
          const ttl = ev.kind === "call" ? 15000 : ev.kind === "message" ? 6000 : 4500;
          phoneTimer.current = window.setTimeout(() => {
            setPhoneEvent((cur) => (cur && cur.id === ev.id ? null : cur));
          }, ttl);
        } else if (type === "reminder_countdown") {
          if (msg.active) {
            setReminderCountdown({
              active: true,
              id: typeof msg.id === "number" ? msg.id : null,
              text: String(msg.text || ""),
              due_ts: Number(msg.due_ts || 0),
            });
          } else {
            setReminderCountdown(null);
          }
        } else if (type === "reminder_fired") {
          const text = String(msg.text || "Reminder");
          setStatusMessage(text);
          setMessages((prev) => [
            ...prev,
            {
              id: `rem-${Date.now()}-${Math.random()}`,
              role: "assistant",
              content: text,
              provider: "reminder",
              streaming: false,
            },
          ]);
        } else if (type === "setup_gate" || type === "setup_required") {
          const gate: SetupGate = {
            complete: Boolean(msg.complete),
            onboarding_completed: Boolean(msg.onboarding_completed),
            ai_ready: Boolean(msg.ai_ready),
            stt_ready: Boolean(msg.stt_ready),
            voice_ready: Boolean(msg.voice_ready),
            missing: Array.isArray(msg.missing) ? msg.missing.map(String) : [],
            message: String(msg.message || ""),
          };
          setSetupGate(gate);
          if (type === "setup_required") {
            setStatusMessage(gate.message || "Complete setup to start Mama.");
          }
        } else if (type === "error") {
          setStatusMessage(String(msg.message || "Unexpected error"));
          setLiveState("error");
        }
      };
    };

    const scheduleReconnect = () => {
      if (unmounted.current) return;
      if (reconnectTimer.current !== null) window.clearTimeout(reconnectTimer.current);
      const wait = retryDelay.current;
      retryDelay.current = Math.min(8000, Math.round(retryDelay.current * 1.6));
      reconnectTimer.current = window.setTimeout(connect, wait);
    };

    connect();
    return () => {
      unmounted.current = true;
      if (reconnectTimer.current !== null) window.clearTimeout(reconnectTimer.current);
      if (toastTimer.current !== null) window.clearTimeout(toastTimer.current);
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, []);

  const pttStart = useCallback(() => {
    setPreviewState(null);
    sendJson({ type: "ptt_start" });
  }, [sendJson]);

  const pttStop = useCallback(
    (text?: string) => {
      sendJson({ type: "ptt_stop", text: text ?? "", speak: true });
    },
    [sendJson]
  );

  const bargeIn = useCallback(() => {
    setPreviewState(null);
    sendJson({ type: "barge_in" });
  }, [sendJson]);

  const sendText = useCallback(
    (text: string, speak = false) => {
      const cleaned = text.trim();
      if (!cleaned) return;
      setPreviewState(null);
      sendJson({ type: "text_prompt", text: cleaned, speak });
    },
    [sendJson]
  );

  const respondConfirm = useCallback(
    (id: string, approved: boolean) => {
      sendJson({ type: "confirm_response", id, approved });
      setPendingConfirm(null);
      setLiveState(approved ? "tool_running" : "idle");
    },
    [sendJson]
  );

  const sendMediaControl = useCallback(
    (
      action:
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
        | "mute_off",
      opts?: { target_app?: string; tab_id?: number; seconds?: number }
    ) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(
          JSON.stringify({
            type: "media_control",
            action,
            target_app: opts?.target_app ?? null,
            tab_id: opts?.tab_id ?? null,
            seconds: opts?.seconds ?? 10,
          })
        );
        return;
      }
      fetch(`${getApiBase()}/api/media/control/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(opts || {}),
      }).catch(() => {});
    },
    []
  );

  const selectMediaPlayer = useCallback(
    (app: string) => {
      sendJson({ type: "select_media_player", app });
    },
    [sendJson]
  );

  const setAppVolume = useCallback(
    (app: string, levelPercent: number) => {
      const clamped = Math.max(0, Math.min(100, Math.round(levelPercent)));
      sendJson({ type: "set_app_volume", app, level_percent: clamped });
    },
    [sendJson]
  );

  const focusMediaPlayer = useCallback((app: string) => {
    fetch(`${getApiBase()}/api/media/focus`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app }),
    }).catch(() => {});
  }, []);

  const quickScreenshot = useCallback(() => {
    fetch(`${getApiBase()}/api/quick/screenshot`, { method: "POST" }).catch(() => {});
  }, []);

  const quickAdjustVolume = useCallback((delta: number) => {
    fetch(`${getApiBase()}/api/quick/volume/${delta}`, { method: "POST" }).catch(() => {});
  }, []);

  const quickToggleMute = useCallback(() => {
    fetch(`${getApiBase()}/api/quick/mute-toggle`, { method: "POST" }).catch(() => {});
  }, []);

  const quickShowDesktop = useCallback(() => {
    fetch(`${getApiBase()}/api/quick/show-desktop`, { method: "POST" }).catch(() => {});
  }, []);

  const dismissPhoneEvent = useCallback(() => {
    if (phoneTimer.current !== null) {
      window.clearTimeout(phoneTimer.current);
      phoneTimer.current = null;
    }
    setPhoneEvent(null);
  }, []);

  const answerPhoneCall = useCallback(() => {
    dismissPhoneEvent();
    fetch(`${getApiBase()}/api/phone/call-action/answer`, { method: "POST" }).catch(() => {});
  }, [dismissPhoneEvent]);

  const declinePhoneCall = useCallback(() => {
    dismissPhoneEvent();
    fetch(`${getApiBase()}/api/phone/call-action/decline`, { method: "POST" }).catch(() => {});
  }, [dismissPhoneEvent]);

  const callPhone = useCallback((target: string) => {
    fetch(`${getApiBase()}/api/phone/call`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target }),
    }).catch(() => {});
  }, []);

  const openPhoneLink = useCallback(() => {
    fetch(`${getApiBase()}/api/phone/open`, { method: "POST" }).catch(() => {});
  }, []);

  const setHandsFree = useCallback(
    (enabled: boolean) => {
      sendJson({ type: "set_hands_free", enabled });
    },
    [sendJson]
  );

  const setMode = useCallback(
    (mode: RoutingMode) => {
      sendJson({ type: "set_mode", routing_mode: mode });
    },
    [sendJson]
  );

  const clearMessages = useCallback(() => setMessages([]), []);

  return {
    connected,
    state: previewState ?? liveState,
    audioLevel,
    partialTranscript,
    activeProvider,
    providerLabel,
    statusMessage,
    toolLabel,
    toolElapsedMs,
    pendingConfirm,
    messages,
    lastLatencyMs,
    liveSettings,
    mediaState,
    systemAudio,
    liveToast,
    phoneEvent,
    dismissPhoneEvent,
    answerPhoneCall,
    declinePhoneCall,
    callPhone,
    openPhoneLink,
    reminderCountdown,
    setupGate,
    pttStart,
    pttStop,
    bargeIn,
    sendText,
    respondConfirm,
    sendMediaControl,
    selectMediaPlayer,
    setAppVolume,
    focusMediaPlayer,
    quickScreenshot,
    quickAdjustVolume,
    quickToggleMute,
    quickShowDesktop,
    setHandsFree,
    setMode,
    clearMessages,
    overridePreviewState: setPreviewState,
  };
}
