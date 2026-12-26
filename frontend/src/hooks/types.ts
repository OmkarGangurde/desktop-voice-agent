export type VoiceState =
  | "idle"
  | "listening"
  | "thinking"
  | "tool_running"
  | "awaiting_confirmation"
  | "speaking"
  | "degraded"
  | "error";

export type RiskTier = "auto" | "ask" | "disabled";
export type RoutingMode = "auto_hybrid" | "force_local" | "cloud_first";
export type IslandPosition = "top_center" | "bottom_center" | "tray_only";
export type TtsEngine = "edge_tts" | "piper" | "kokoro";
export type MicSensitivity = "sensitive" | "balanced" | "strict";
export type LanguageMode = "auto" | "en" | "hi" | "mr" | "te";
export type ProviderId = "groq" | "gemini" | "openrouter" | "custom_openai";

export interface VoicePack {
  id: string;
  name: string;
  subtitle: string;
  locale: string;
  gender: string;
  tags: string[];
  engine: string;
  sample: string;
}

export interface MaskedKeyStatus {
  provider: ProviderId;
  label: string;
  configured: boolean;
  preview: string | null;
  base_url: string | null;
  model: string | null;
}

export interface KeyTestResult {
  ok: boolean;
  provider: string;
  model?: string;
  status_code?: number;
  latency_ms?: number;
  rate_limit_remaining?: string | null;
  error?: string;
}

export interface InputDevice {
  name: string;
  channels: number;
  default_samplerate: number;
  is_default: boolean;
}

export interface HardwareProfile {
  os_name: string;
  os_version: string;
  architecture: string;
  python_version: string;
  cpu_name: string;
  cpu_cores_physical: number;
  cpu_cores_logical: number;
  avx2_supported: boolean | null;
  ram_total_gb: number;
  ram_available_gb: number;
  gpu: {
    detected: boolean;
    name: string | null;
    vram_total_mb: number;
    vram_free_mb: number;
    driver_version: string | null;
    dedicated_gpu_preferred?: boolean;
  };
  ollama: {
    url: string;
    reachable: boolean;
    models: string[];
    running_model?: string | null;
    gpu_processor?: string | null;
    vram_used_mb?: number | null;
    latency_ms: number | null;
    error: string | null;
  };
  recommended_tier: string;
  effective_tier: string;
  recommended_local_model: string | null;
  recommended_stt_model: string;
  recommended_stt_threads: number;
  recommended_vad_silence_ms: number;
  input_devices: InputDevice[];
  circuit_breakers: Record<
    string,
    {
      open: boolean;
      cooldown_remaining_sec: number;
      failures: number;
      last_error: string | null;
    }
  >;
}

export interface AppSettings {
  routing_mode: RoutingMode;
  auto_cloud_escalate?: boolean;
  fallback_order: ProviderId[];
  ollama_url: string;
  preferred_local_model: string | null;
  island_position: IslandPosition;
  theme_tint: string;
  reduced_motion: boolean;
  hotkey: string;
  hands_free_enabled: boolean;
  wake_word_enabled: boolean;
  wake_word_phrase: string;
  language_mode: LanguageMode;
  follow_up_window_sec: number;
  mic_sensitivity: MicSensitivity;
  vad_silence_ms: number;
  tts_engine: TtsEngine;
  tts_voice: string;
  tts_speed: number;
  tts_pitch: number;
  input_device_name: string | null;
  launch_at_startup: boolean;
  onboarding_completed: boolean;
}

export interface ToolInfo {
  name: string;
  category: string;
  description: string;
  destructive: boolean;
  effective_risk: RiskTier;
}

export interface AuditLog {
  id: number;
  ts: number;
  tool_name: string;
  category: string;
  risk_tier: string;
  args: Record<string, unknown>;
  status: string;
  duration_ms: number;
  provider: string | null;
}

export interface ConfirmRequest {
  id: string;
  tool: string;
  category: string;
  summary: string;
  args: Record<string, unknown>;
  destructive: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  provider?: string | null;
  latencyMs?: number | null;
  streaming?: boolean;
}

export interface MemoryItem {
  id: number;
  key: string;
  value: string;
  updated_at: number;
}

export interface NoteItem {
  id: number;
  title: string;
  body: string;
  created_at: number;
}

export interface TodoItem {
  id: number;
  title: string;
  done: boolean;
  created_at: number;
}

export interface ReminderItem {
  id: number;
  text: string;
  due_ts: number;
  language: string;
  fired: boolean;
  created_at: number;
}

export interface MediaSessionItem {
  active: boolean;
  playing: boolean;
  title: string;
  artist: string;
  app: string;
  muted?: boolean;
  volume_percent?: number;
  tab_id?: number;
  position_sec?: number;
  duration_sec?: number;
  source?: string;
}

export interface SystemAudioState {
  volume_percent: number;
  muted: boolean;
}

export interface MediaState extends MediaSessionItem {
  sessions?: MediaSessionItem[];
}

export interface LiveToast {
  id: number;
  kind: string;
  text: string;
}

export interface ReminderCountdown {
  active: boolean;
  id: number | null;
  text: string;
  due_ts: number;
}

export interface PhoneEvent {
  id: string;
  kind: "call" | "message" | "notification";
  platform: "android" | "iphone" | "phone_link";
  sender: string;
  preview: string;
  app: string;
  number?: string;
  ts: number;
}

export interface SetupGate {
  complete: boolean;
  onboarding_completed: boolean;
  ai_ready: boolean;
  stt_ready: boolean;
  voice_ready: boolean;
  missing: string[];
  message: string;
}

export function getApiBase(): string {
  if (typeof window !== "undefined") {
    const custom = (window as unknown as Record<string, unknown>).__VOICE_AGENT_API__;
    if (typeof custom === "string" && custom.trim()) {
      return custom.replace(/\/$/, "");
    }
  }
  return "http://127.0.0.1:8000";
}

export function getWsUrl(): string {
  const base = getApiBase();
  return base.replace(/^http/, "ws") + "/ws/voice";
}
