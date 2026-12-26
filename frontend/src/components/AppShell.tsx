"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { AlertTriangle, ArrowUpCircle, BarChart3, Mic, Settings, ShieldCheck, Sparkles, Wrench } from "lucide-react";
import { useAppSettings, useAppVoice } from "@/components/AppDataProvider";
import { UpdateBanner } from "@/components/UpdateBanner";
import { useUpdate } from "@/components/UpdateProvider";
import { RoutingMode } from "@/hooks/types";

const NAV_ITEMS = [
  { href: "/", label: "Session", icon: Mic },
  { href: "/analytics/", label: "Analytics", icon: BarChart3 },
  { href: "/tools/", label: "Tools", icon: Wrench },
  { href: "/settings/", label: "Settings", icon: Settings },
  { href: "/onboarding/", label: "Setup", icon: ShieldCheck },
];

const MODE_ORDER: RoutingMode[] = ["auto_hybrid", "force_local", "cloud_first"];

const MODE_META: Record<RoutingMode, { label: string; title: string; className: string }> = {
  auto_hybrid: {
    label: "Hybrid",
    title: "Routing: Local Ollama first, escalates to Gemini for complex tasks. Click to switch.",
    className: "bg-emerald-500/12 border-emerald-400/25 text-emerald-200 hover:bg-emerald-500/20",
  },
  force_local: {
    label: "Local Only",
    title: "Routing: Strictly local GPU Ollama (offline & private). Click to switch.",
    className: "bg-sky-500/12 border-sky-400/25 text-sky-200 hover:bg-sky-500/20",
  },
  cloud_first: {
    label: "Gemini First",
    title: "Routing: Cloud Gemini first, local Ollama fallback. Click to switch.",
    className: "bg-violet-500/12 border-violet-400/25 text-violet-200 hover:bg-violet-500/20",
  },
};

export function AppShell({
  children,
  connected = false,
  tierLabel,
}: {
  children: React.ReactNode;
  connected?: boolean;
  tierLabel?: string | null;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const voice = useAppVoice();
  const { settings, updateSettings } = useAppSettings();
  const { update, showBanner, installUpdate } = useUpdate();
  const [bootGrace, setBootGrace] = useState(true);

  // During cold launch (first ~12s), show calm "Starting…" instead of alarming "Offline"
  useEffect(() => {
    if (connected) {
      setBootGrace(false);
      return;
    }
    const t = window.setTimeout(() => setBootGrace(false), 12000);
    return () => window.clearTimeout(t);
  }, [connected]);

  const normalizedRoute = pathname === "/" ? "/" : pathname.replace(/\/$/, "");
  const isOnboardingRoute = normalizedRoute === "/onboarding";
  const setupRequired = Boolean(voice.connected && voice.setupGate && !voice.setupGate.complete);

  // Listen for Dynamic Island "Open Setup" navigation event in Tauri
  useEffect(() => {
    if (typeof window === "undefined" || !("__TAURI_INTERNALS__" in window)) return;
    let unlisten: (() => void) | undefined;
    import("@tauri-apps/api/event")
      .then(({ listen }) =>
        listen<string>("navigate_route", (ev) => {
          if (typeof ev.payload === "string" && ev.payload.startsWith("/")) {
            router.push(ev.payload);
          }
        })
      )
      .then((fn) => {
        unlisten = fn;
      })
      .catch(() => {});
    return () => {
      unlisten?.();
    };
  }, [router]);

  // First-run / incomplete setup gate: redirect main dashboard pages straight to /onboarding/
  useEffect(() => {
    if (setupRequired && !isOnboardingRoute) {
      router.replace("/onboarding/");
    }
  }, [setupRequired, isOnboardingRoute, router]);

  const currentMode: RoutingMode =
    (voice.liveSettings?.routing_mode ?? settings?.routing_mode ?? "auto_hybrid") as RoutingMode;
  const meta = MODE_META[currentMode] ?? MODE_META.auto_hybrid;

  const cycleMode = () => {
    const idx = MODE_ORDER.indexOf(currentMode);
    const next = MODE_ORDER[(idx + 1) % MODE_ORDER.length];
    voice.setMode(next);
    updateSettings({ routing_mode: next }).catch(() => {});
  };

  return (
    <div className="min-h-screen dashboard-bg text-zinc-100 flex flex-col">
      <header className="sticky top-0 z-30 border-b border-white/8 bg-zinc-950/60 backdrop-blur-2xl">
        <div className="mx-auto max-w-5xl px-5 h-14 flex items-center justify-between gap-4">
          <Link href="/" className="flex items-center gap-2.5 shrink-0">
            <div className="h-7 w-7 rounded-xl bg-gradient-to-br from-sky-400/90 to-violet-500/90 flex items-center justify-center shadow-[0_0_20px_-4px_rgba(96,165,250,0.65)]">
              <Sparkles className="h-3.5 w-3.5 text-zinc-950" />
            </div>
            <span className="text-[14px] font-semibold tracking-tight text-white">
              Mama
            </span>
          </Link>

          <nav className="relative z-40 flex items-center gap-1 rounded-full bg-white/5 border border-white/8 p-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const normalizedPath = pathname === "/" ? "/" : pathname.replace(/\/$/, "");
              const normalizedHref = item.href === "/" ? "/" : item.href.replace(/\/$/, "");
              const active = normalizedPath === normalizedHref;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  prefetch={false}
                  className={`relative flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[12px] font-medium transition cursor-pointer ${
                    active
                      ? "bg-white/12 text-white shadow-[inset_0_1px_0_0_rgba(255,255,255,0.12)]"
                      : "text-zinc-400 hover:text-zinc-100"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{item.label}</span>
                  {setupRequired && normalizedHref === "/onboarding" && (
                    <span className="h-1.5 w-1.5 rounded-full bg-amber-400 animate-pulse" />
                  )}
                </Link>
              );
            })}
          </nav>

          <div className="flex items-center gap-2 shrink-0">
            {update && (
              <button
                type="button"
                onClick={() => {
                  showBanner();
                  installUpdate();
                }}
                title={`Update available: Mama v${update.version}. Click to update & restart.`}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-sky-500/20 border border-sky-400/40 text-sky-200 hover:bg-sky-400/30 transition cursor-pointer animate-pulse"
              >
                <ArrowUpCircle className="h-3 w-3" />
                <span>v{update.version}</span>
              </button>
            )}
            <button
              type="button"
              onClick={cycleMode}
              title={meta.title}
              aria-label={meta.title}
              className={`hidden sm:inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-medium border transition cursor-pointer ${meta.className}`}
            >
              {tierLabel && currentMode === "auto_hybrid" ? meta.label : meta.label}
            </button>
            <span
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-white/5 border border-white/8 text-zinc-300"
              title={
                connected
                  ? "Connected to local Mama engine"
                  : bootGrace
                  ? "Starting local Mama engine…"
                  : "Local Mama engine is offline"
              }
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  connected
                    ? "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.9)]"
                    : bootGrace
                    ? "bg-amber-400 animate-pulse"
                    : "bg-zinc-500"
                }`}
              />
              {connected ? "Live" : bootGrace ? "Starting…" : "Offline"}
            </span>
          </div>
        </div>
      </header>

      <UpdateBanner />

      {setupRequired && (
        <div className="mx-auto w-full max-w-5xl px-5 pt-4">
          <div className="rounded-2xl bg-amber-500/10 border border-amber-400/30 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[12px] text-amber-100">
            <span className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-amber-300 shrink-0" />
              <span>
                <strong>Setup incomplete:</strong>{" "}
                {voice.setupGate?.missing?.[0] || "Finish Setup to unlock Mama."}
              </span>
            </span>
            {!isOnboardingRoute && (
              <Link
                href="/onboarding/"
                className="px-3 py-1 rounded-full text-[11px] font-semibold bg-amber-400 hover:bg-amber-300 text-zinc-950"
              >
                Open Setup
              </Link>
            )}
          </div>
        </div>
      )}

      <main className="flex-1 mx-auto w-full max-w-5xl px-5 py-7">
        {children}
      </main>
    </div>
  );
}
