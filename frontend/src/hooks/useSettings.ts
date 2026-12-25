"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AppSettings,
  AuditLog,
  HardwareProfile,
  KeyTestResult,
  MaskedKeyStatus,
  ProviderId,
  RiskTier,
  ToolInfo,
  getApiBase,
} from "./types";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${getApiBase()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // Ignore parse error
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function useSettings() {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [keys, setKeys] = useState<MaskedKeyStatus[]>([]);
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [policies, setPolicies] = useState<Record<string, RiskTier>>({});
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refreshAll = useCallback(async (forceHardware = false) => {
    try {
      setError(null);
      const [sRes, kRes, hRes, tRes] = await Promise.all([
        apiFetch<{ settings: AppSettings }>("/api/settings"),
        apiFetch<{ keys: MaskedKeyStatus[] }>("/api/keys"),
        apiFetch<HardwareProfile>(
          `/api/system/hardware${forceHardware ? "?refresh=true" : ""}`
        ),
        apiFetch<{ policies: Record<string, RiskTier>; tools: ToolInfo[] }>("/api/tools"),
      ]);
      setSettings(sRes.settings);
      setKeys(kRes.keys);
      setHardware(hRes);
      setPolicies(tRes.policies);
      setTools(tRes.tools);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sidecar unreachable");
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshAudit = useCallback(async (category?: string, search?: string) => {
    const params = new URLSearchParams({ limit: "100" });
    if (category && category !== "all") params.set("category", category);
    if (search && search.trim()) params.set("search", search.trim());
    const res = await apiFetch<{ logs: AuditLog[] }>(`/api/audit?${params.toString()}`);
    setAuditLogs(res.logs);
  }, []);

  useEffect(() => {
    refreshAll(false);
  }, [refreshAll]);

  const updateSettings = useCallback(async (patch: Partial<AppSettings>) => {
    setSettings((prev) => (prev ? { ...prev, ...patch } : prev));
    const res = await apiFetch<{ settings: AppSettings }>("/api/settings", {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
    setSettings(res.settings);
    return res.settings;
  }, []);

  const saveKey = useCallback(
    async (
      provider: ProviderId,
      apiKey: string,
      opts?: { base_url?: string; model?: string }
    ) => {
      const res = await apiFetch<{ key: MaskedKeyStatus }>("/api/keys", {
        method: "POST",
        body: JSON.stringify({
          provider,
          api_key: apiKey,
          base_url: opts?.base_url ?? null,
          model: opts?.model ?? null,
        }),
      });
      setKeys((prev) =>
        prev.map((k) => (k.provider === provider ? res.key : k))
      );
      return res.key;
    },
    []
  );

  const deleteKey = useCallback(async (provider: ProviderId) => {
    await apiFetch(`/api/keys/${provider}`, { method: "DELETE" });
    setKeys((prev) =>
      prev.map((k) =>
        k.provider === provider
          ? { ...k, configured: false, preview: null, base_url: null, model: null }
          : k
      )
    );
  }, []);

  const testKey = useCallback(async (provider: ProviderId) => {
    return apiFetch<KeyTestResult>(`/api/keys/${provider}/test`, {
      method: "POST",
    });
  }, []);

  const updateToolPolicy = useCallback(async (category: string, riskTier: RiskTier) => {
    setPolicies((prev) => ({ ...prev, [category]: riskTier }));
    const res = await apiFetch<{ policies: Record<string, RiskTier> }>(
      `/api/tools/${encodeURIComponent(category)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ risk_tier: riskTier }),
      }
    );
    setPolicies(res.policies);
    const tRes = await apiFetch<{ policies: Record<string, RiskTier>; tools: ToolInfo[] }>("/api/tools");
    setTools(tRes.tools);
  }, []);

  return {
    settings,
    keys,
    hardware,
    tools,
    policies,
    auditLogs,
    loading,
    error,
    refreshAll,
    refreshAudit,
    updateSettings,
    saveKey,
    deleteKey,
    testKey,
    updateToolPolicy,
  };
}
