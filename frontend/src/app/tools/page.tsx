"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AppWindow,
  Bell,
  Brain,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  Clipboard,
  Code2,
  Eye,
  FolderKey,
  Globe,
  MonitorCog,
  Plus,
  Power,
  Search,
  ShieldAlert,
  StickyNote,
  Terminal,
  Trash2,
  Volume2,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { GlassCard } from "@/components/GlassCard";
import { useAppSettings, useAppVoice } from "@/components/AppDataProvider";
import {
  MemoryItem,
  NoteItem,
  ReminderItem,
  RiskTier,
  TodoItem,
  getApiBase,
} from "@/hooks/types";

const CATEGORIES: Array<{
  id: string;
  label: string;
  desc: string;
  icon: React.ComponentType<{ className?: string }>;
  alwaysAskNote?: string;
}> = [
  {
    id: "apps",
    label: "Apps & Telemetry",
    desc: "Launch allowlisted Windows apps and inspect CPU/RAM/battery.",
    icon: AppWindow,
  },
  {
    id: "volume_media",
    label: "Volume & Media",
    desc: "Volume, mute, and play/pause/next/previous media keys.",
    icon: Volume2,
  },
  {
    id: "web",
    label: "Live Web & Search",
    desc: "Search latest info, read webpages, and open safe http/https URLs.",
    icon: Globe,
  },
  {
    id: "windows",
    label: "Windows & Brightness",
    desc: "List, focus, minimize, maximize, snap windows, and adjust brightness.",
    icon: MonitorCog,
  },
  {
    id: "assistant",
    label: "Memory, Notes & Reminders",
    desc: "Persistent user facts, notes, to-dos, and spoken reminders.",
    icon: Brain,
  },
  {
    id: "clipboard",
    label: "Clipboard",
    desc: "Read (local-only privacy gate) and copy text to clipboard.",
    icon: Clipboard,
  },
  {
    id: "dev",
    label: "Developer Workflows",
    desc: "Open projects under C:\\work in VS Code and check git status.",
    icon: Code2,
  },
  {
    id: "files",
    label: "Files & Downloads",
    desc: "Search/read user files; organizing Downloads always asks.",
    icon: FolderKey,
    alwaysAskNote: "Organizing/deleting files always prompts",
  },
  {
    id: "powershell",
    label: "PowerShell & Processes",
    desc: "Run commands or terminate processes.",
    icon: Terminal,
    alwaysAskNote: "Destructive actions always prompt",
  },
  {
    id: "screen_vision",
    label: "On-Demand Screen Vision",
    desc: "Single screenshot on request only (never continuous).",
    icon: Eye,
  },
  {
    id: "system_power",
    label: "System Power",
    desc: "Lock, sleep, restart, or shut down Windows.",
    icon: Power,
    alwaysAskNote: "Always requires approval",
  },
];

const TIERS: Array<{ value: RiskTier; label: string }> = [
  { value: "auto", label: "Auto" },
  { value: "ask", label: "Ask First" },
  { value: "disabled", label: "Disabled" },
];

type StateTab = "memory" | "todos" | "reminders" | "notes";

export default function ToolsPage() {
  const voice = useAppVoice();
  const { policies, auditLogs, hardware, refreshAudit, updateToolPolicy } =
    useAppSettings();
  const [search, setSearch] = useState("");
  const [catFilter, setCatFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "ok" | "error" | "cancelled">("all");
  const [sortBy, setSortBy] = useState<"newest" | "oldest" | "slowest" | "name">("newest");
  const [historyOpen, setHistoryOpen] = useState(false);
  const [showAllRows, setShowAllRows] = useState(false);
  const [savedToast, setSavedToast] = useState<string | null>(null);

  const [tab, setTab] = useState<StateTab>("memory");
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [todos, setTodos] = useState<TodoItem[]>([]);
  const [reminders, setReminders] = useState<ReminderItem[]>([]);

  const [memKey, setMemKey] = useState("");
  const [memVal, setMemVal] = useState("");
  const [todoInput, setTodoInput] = useState("");
  const [remText, setRemText] = useState("");
  const [remMins, setRemMins] = useState("15");
  const [noteTitle, setNoteTitle] = useState("");
  const [noteBody, setNoteBody] = useState("");

  const api = getApiBase();

  const loadAssistantState = useCallback(async () => {
    try {
      const [mRes, nRes, tRes, rRes] = await Promise.all([
        fetch(`${api}/api/memory`).then((r) => r.json()),
        fetch(`${api}/api/notes`).then((r) => r.json()),
        fetch(`${api}/api/todos`).then((r) => r.json()),
        fetch(`${api}/api/reminders`).then((r) => r.json()),
      ]);
      setMemories(mRes.memories ?? []);
      setNotes(nRes.notes ?? []);
      setTodos(tRes.todos ?? []);
      setReminders(rRes.reminders ?? []);
    } catch {
      // backend still booting
    }
  }, [api]);

  useEffect(() => {
    loadAssistantState();
  }, [loadAssistantState]);

  const setPolicy = async (category: string, label: string, tier: RiskTier) => {
    await updateToolPolicy(category, tier);
    const msg = `${label} → ${tier}`;
    setSavedToast(msg);
    window.setTimeout(() => setSavedToast((c) => (c === msg ? null : c)), 1600);
  };

  useEffect(() => {
    refreshAudit(catFilter, search).catch(() => {});
  }, [catFilter, search, refreshAudit]);

  const addMemory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!memKey.trim() || !memVal.trim()) return;
    await fetch(`${api}/api/memory`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: memKey.trim(), value: memVal.trim() }),
    });
    setMemKey("");
    setMemVal("");
    loadAssistantState();
  };

  const addTodo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!todoInput.trim()) return;
    await fetch(`${api}/api/todos`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: todoInput.trim() }),
    });
    setTodoInput("");
    loadAssistantState();
  };

  const toggleTodo = async (t: TodoItem) => {
    await fetch(`${api}/api/todos/${t.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ done: !t.done }),
    });
    loadAssistantState();
  };

  const addReminder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!remText.trim()) return;
    const mins = Math.max(0.1, Number(remMins) || 15);
    await fetch(`${api}/api/reminders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: remText.trim(), minutes_from_now: mins }),
    });
    setRemText("");
    loadAssistantState();
  };

  const addNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!noteTitle.trim() || !noteBody.trim()) return;
    await fetch(`${api}/api/notes`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: noteTitle.trim(), body: noteBody.trim() }),
    });
    setNoteTitle("");
    setNoteBody("");
    loadAssistantState();
  };

  const deleteItem = async (kind: StateTab, id: number) => {
    await fetch(`${api}/api/${kind}/${id}`, { method: "DELETE" });
    loadAssistantState();
  };

  return (
    <AppShell
      connected={voice.connected}
      tierLabel={hardware?.effective_tier ?? null}
    >
      <div className="space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">
              Agent Capabilities, Memory & Audit
            </h1>
            <p className="mt-1 text-[13px] text-zinc-400">
              Manage Mama&apos;s autonomous permissions, persistent memory,
              notes, to-dos, and spoken reminders.
            </p>
          </div>
          {savedToast && (
            <span className="shrink-0 px-3 py-1 rounded-full text-[11px] font-medium bg-emerald-500/15 border border-emerald-400/25 text-emerald-300">
              Saved · {savedToast}
            </span>
          )}
        </div>

        {/* Agent Memory / To-Dos / Reminders / Notes */}
        <GlassCard className="p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-[14px] font-medium text-white">
              Assistant Workspace
            </h2>
            <div className="flex items-center gap-1 rounded-full bg-black/40 border border-white/8 p-1">
              {(
                [
                  ["memory", "Memory", Brain, memories.length],
                  ["todos", "To-Dos", CheckSquare, todos.filter((t) => !t.done).length],
                  ["reminders", "Reminders", Bell, reminders.length],
                  ["notes", "Notes", StickyNote, notes.length],
                ] as const
              ).map(([id, label, Icon, count]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setTab(id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-medium transition cursor-pointer ${
                    tab === id
                      ? "bg-white/14 text-white"
                      : "text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  <Icon className="h-3 w-3" />
                  {label}
                  {count > 0 && (
                    <span className="text-[10px] text-zinc-400 tabular-nums">
                      ({count})
                    </span>
                  )}
                </button>
              ))}
            </div>
          </div>

          {tab === "memory" && (
            <div className="space-y-3">
              <form onSubmit={addMemory} className="flex flex-col sm:flex-row gap-2">
                <input
                  value={memKey}
                  onChange={(e) => setMemKey(e.target.value)}
                  placeholder="Key (e.g., name, preferred_editor)"
                  className="sm:w-48 rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                />
                <input
                  value={memVal}
                  onChange={(e) => setMemVal(e.target.value)}
                  placeholder="Fact Mama should remember…"
                  className="flex-1 rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                />
                <button
                  type="submit"
                  className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-white text-zinc-950 text-[12px] font-medium hover:bg-zinc-200 cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" /> Save
                </button>
              </form>
              {memories.length === 0 ? (
                <p className="py-4 text-center text-[12px] text-zinc-500">
                  No saved memories yet. Say &ldquo;Mama, remember my name is…&rdquo;
                </p>
              ) : (
                <div className="divide-y divide-white/5">
                  {memories.map((m) => (
                    <div
                      key={m.id}
                      className="flex items-center justify-between gap-3 py-2 text-[12px]"
                    >
                      <div className="min-w-0">
                        <span className="font-mono text-sky-300">{m.key}</span>
                        <span className="mx-2 text-zinc-600">=</span>
                        <span className="text-zinc-200">{m.value}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => deleteItem("memory", m.id)}
                        className="p-1 text-zinc-500 hover:text-rose-300 cursor-pointer"
                        aria-label="Delete memory"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {tab === "todos" && (
            <div className="space-y-3">
              <form onSubmit={addTodo} className="flex gap-2">
                <input
                  value={todoInput}
                  onChange={(e) => setTodoInput(e.target.value)}
                  placeholder="Add a to-do item…"
                  className="flex-1 rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                />
                <button
                  type="submit"
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-white text-zinc-950 text-[12px] font-medium hover:bg-zinc-200 cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" /> Add
                </button>
              </form>
              {todos.length === 0 ? (
                <p className="py-4 text-center text-[12px] text-zinc-500">
                  No to-dos yet.
                </p>
              ) : (
                <div className="divide-y divide-white/5">
                  {todos.map((t) => (
                    <div
                      key={t.id}
                      className="flex items-center justify-between gap-3 py-2 text-[12px]"
                    >
                      <button
                        type="button"
                        onClick={() => toggleTodo(t)}
                        className={`text-left flex items-center gap-2 cursor-pointer ${
                          t.done ? "line-through text-zinc-500" : "text-zinc-200"
                        }`}
                      >
                        <span
                          className={`h-3.5 w-3.5 rounded border inline-block ${
                            t.done
                              ? "bg-emerald-400 border-emerald-400"
                              : "border-white/25"
                          }`}
                        />
                        {t.title}
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteItem("todos", t.id)}
                        className="p-1 text-zinc-500 hover:text-rose-300 cursor-pointer"
                        aria-label="Delete to-do"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {tab === "reminders" && (
            <div className="space-y-3">
              <form onSubmit={addReminder} className="flex flex-col sm:flex-row gap-2">
                <input
                  value={remText}
                  onChange={(e) => setRemText(e.target.value)}
                  placeholder="Reminder text (Mama speaks it aloud when due)…"
                  className="flex-1 rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                />
                <input
                  type="number"
                  min={1}
                  max={10080}
                  value={remMins}
                  onChange={(e) => setRemMins(e.target.value)}
                  className="sm:w-24 rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 tabular-nums focus:outline-none"
                  title="Minutes from now"
                />
                <button
                  type="submit"
                  className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-white text-zinc-950 text-[12px] font-medium hover:bg-zinc-200 cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" /> Set ({remMins}m)
                </button>
              </form>
              {reminders.length === 0 ? (
                <p className="py-4 text-center text-[12px] text-zinc-500">
                  No upcoming reminders.
                </p>
              ) : (
                <div className="divide-y divide-white/5">
                  {reminders.map((r) => (
                    <div
                      key={r.id}
                      className="flex items-center justify-between gap-3 py-2 text-[12px]"
                    >
                      <div className="min-w-0">
                        <span className="text-zinc-200">{r.text}</span>
                        <span className="ml-2 text-[11px] text-sky-300 tabular-nums">
                          {new Date(r.due_ts * 1000).toLocaleTimeString([], {
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => deleteItem("reminders", r.id)}
                        className="p-1 text-zinc-500 hover:text-rose-300 cursor-pointer"
                        aria-label="Delete reminder"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {tab === "notes" && (
            <div className="space-y-3">
              <form onSubmit={addNote} className="space-y-2">
                <div className="flex gap-2">
                  <input
                    value={noteTitle}
                    onChange={(e) => setNoteTitle(e.target.value)}
                    placeholder="Note title…"
                    className="flex-1 rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-white text-zinc-950 text-[12px] font-medium hover:bg-zinc-200 cursor-pointer"
                  >
                    <Plus className="h-3.5 w-3.5" /> Save
                  </button>
                </div>
                <input
                  value={noteBody}
                  onChange={(e) => setNoteBody(e.target.value)}
                  placeholder="Note contents…"
                  className="w-full rounded-lg bg-zinc-950/80 border border-white/10 px-3 py-1.5 text-[12px] text-zinc-100 placeholder:text-zinc-600 focus:outline-none"
                />
              </form>
              {notes.length === 0 ? (
                <p className="py-4 text-center text-[12px] text-zinc-500">
                  No saved notes yet.
                </p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {notes.map((n) => (
                    <div
                      key={n.id}
                      className="rounded-xl bg-black/35 border border-white/8 p-3 flex items-start justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <p className="text-[12px] font-medium text-white truncate">
                          {n.title}
                        </p>
                        <p className="text-[11px] text-zinc-400 mt-0.5 line-clamp-2">
                          {n.body}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => deleteItem("notes", n.id)}
                        className="p-1 text-zinc-500 hover:text-rose-300 cursor-pointer"
                        aria-label="Delete note"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </GlassCard>

        {/* Tool Risk Policies */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {CATEGORIES.map((cat) => {
            const Icon = cat.icon;
            const current: RiskTier = policies[cat.id] ?? "ask";
            return (
              <GlassCard key={cat.id} className="p-4 flex flex-col gap-3">
                <div className="flex items-start gap-3">
                  <div className="h-9 w-9 shrink-0 rounded-xl bg-white/8 border border-white/10 flex items-center justify-center">
                    <Icon className="h-4 w-4 text-sky-300" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <h2 className="text-[14px] font-medium text-white">
                      {cat.label}
                    </h2>
                    <p className="text-[12px] text-zinc-400 mt-0.5">
                      {cat.desc}
                    </p>
                    {cat.alwaysAskNote && (
                      <p className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-amber-300/90">
                        <ShieldAlert className="h-3 w-3" /> {cat.alwaysAskNote}
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex items-center rounded-full bg-black/40 border border-white/8 p-1">
                  {TIERS.map((tier) => {
                    const active = current === tier.value;
                    return (
                      <button
                        key={tier.value}
                        type="button"
                        onClick={() => setPolicy(cat.id, cat.label, tier.value)}
                        className={`flex-1 text-[11px] font-medium py-1.5 rounded-full transition cursor-pointer ${
                          active
                            ? tier.value === "disabled"
                              ? "bg-rose-500/20 text-rose-200 border border-rose-400/25"
                              : tier.value === "ask"
                              ? "bg-amber-500/20 text-amber-200 border border-amber-400/25"
                              : "bg-emerald-500/20 text-emerald-200 border border-emerald-400/25"
                            : "text-zinc-400 hover:text-zinc-200 border border-transparent"
                        }`}
                      >
                        {tier.label}
                      </button>
                    );
                  })}
                </div>
              </GlassCard>
            );
          })}
        </div>

        {/* Collapsible, Filterable & Sortable Execution History */}
        <GlassCard className="p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => setHistoryOpen((o) => !o)}
              className="flex items-center gap-2 text-left cursor-pointer group"
            >
              {historyOpen ? (
                <ChevronUp className="h-4 w-4 text-zinc-400 group-hover:text-white" />
              ) : (
                <ChevronDown className="h-4 w-4 text-zinc-400 group-hover:text-white" />
              )}
              <h2 className="text-[14px] font-medium text-white">
                Execution History
              </h2>
              <span className="text-[11px] tabular-nums px-2 py-0.5 rounded-full bg-white/6 border border-white/10 text-zinc-400">
                {auditLogs.length}
              </span>
            </button>

            {historyOpen && (
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-2 rounded-full bg-black/40 border border-white/10 px-3 py-1">
                  <Search className="h-3.5 w-3.5 text-zinc-500" />
                  <input
                    type="text"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search tool or args…"
                    className="bg-transparent text-[11.5px] text-zinc-100 placeholder:text-zinc-500 focus:outline-none w-36"
                  />
                </div>
                <select
                  value={catFilter}
                  onChange={(e) => setCatFilter(e.target.value)}
                  className="rounded-full bg-black/40 border border-white/10 px-2.5 py-1 text-[11.5px] text-zinc-200 focus:outline-none"
                >
                  <option value="all">All categories</option>
                  {CATEGORIES.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </select>
                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as "newest" | "oldest" | "slowest" | "name")}
                  className="rounded-full bg-black/40 border border-white/10 px-2.5 py-1 text-[11.5px] text-zinc-200 focus:outline-none"
                >
                  <option value="newest">Newest</option>
                  <option value="oldest">Oldest</option>
                  <option value="slowest">Slowest</option>
                  <option value="name">Tool Name</option>
                </select>
                <div className="inline-flex rounded-full bg-black/40 border border-white/10 p-0.5 gap-0.5">
                  {(
                    [
                      ["all", "All"],
                      ["ok", "OK"],
                      ["error", "Failed"],
                      ["cancelled", "Cancelled"],
                    ] as const
                  ).map(([val, lbl]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => setStatusFilter(val)}
                      className={`px-2 py-0.5 rounded-full text-[10px] font-medium cursor-pointer ${
                        statusFilter === val
                          ? "bg-white/15 text-white"
                          : "text-zinc-400 hover:text-zinc-200"
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {!historyOpen ? (
            <p className="text-[11.5px] text-zinc-500">
              Collapsed to keep this page compact. Click above to search, filter, or sort tool executions.
            </p>
          ) : (() => {
            const q = search.trim().toLowerCase();
            const filtered = auditLogs
              .filter((log) => {
                if (statusFilter !== "all") {
                  if (statusFilter === "error" && (log.status === "ok" || log.status === "cancelled")) return false;
                  if (statusFilter !== "error" && log.status !== statusFilter) return false;
                }
                if (q) {
                  const hay = `${log.tool_name} ${log.status} ${JSON.stringify(log.args || {})}`.toLowerCase();
                  if (!hay.includes(q)) return false;
                }
                return true;
              })
              .sort((a, b) => {
                if (sortBy === "oldest") return a.id - b.id;
                if (sortBy === "slowest") return (b.duration_ms || 0) - (a.duration_ms || 0);
                if (sortBy === "name") return a.tool_name.localeCompare(b.tool_name);
                return b.id - a.id;
              });
            const visible = showAllRows ? filtered : filtered.slice(0, 15);
            if (filtered.length === 0) {
              return (
                <p className="py-6 text-center text-[13px] text-zinc-500">
                  No matching tool executions.
                </p>
              );
            }
            return (
              <div className="space-y-2">
                <div className="overflow-x-auto max-h-[320px] overflow-y-auto rounded-xl border border-white/6">
                  <table className="w-full text-left text-[12px]">
                    <thead className="sticky top-0 bg-zinc-950/95 backdrop-blur">
                      <tr className="border-b border-white/8 text-zinc-500">
                        <th className="py-2 pl-3 pr-3 font-medium">Tool</th>
                        <th className="py-2 pr-3 font-medium">Risk</th>
                        <th className="py-2 pr-3 font-medium">Status</th>
                        <th className="py-2 pr-3 font-medium">Latency</th>
                        <th className="py-2 pr-3 font-medium">Args (Redacted)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {visible.map((log) => (
                        <tr key={log.id} className="text-zinc-300">
                          <td className="py-2 pl-3 pr-3 font-mono text-[11px] text-white">
                            {log.tool_name}
                          </td>
                          <td className="py-2 pr-3 capitalize">{log.risk_tier}</td>
                          <td className="py-2 pr-3">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                                log.status === "ok"
                                  ? "bg-emerald-500/15 text-emerald-300"
                                  : log.status === "cancelled"
                                  ? "bg-amber-500/15 text-amber-300"
                                  : "bg-rose-500/15 text-rose-300"
                              }`}
                            >
                              {log.status}
                            </span>
                          </td>
                          <td className="py-2 pr-3 tabular-nums text-zinc-400">
                            {log.duration_ms} ms
                          </td>
                          <td className="py-2 pr-3 font-mono text-[10px] text-zinc-400 max-w-xs truncate">
                            {JSON.stringify(log.args)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {filtered.length > 15 && (
                  <div className="flex justify-center">
                    <button
                      type="button"
                      onClick={() => setShowAllRows((v) => !v)}
                      className="text-[11px] text-sky-300 hover:text-sky-200 cursor-pointer"
                    >
                      {showAllRows ? "Show top 15" : `Show all ${filtered.length} entries`}
                    </button>
                  </div>
                )}
              </div>
            );
          })()}
        </GlassCard>
      </div>
    </AppShell>
  );
}
