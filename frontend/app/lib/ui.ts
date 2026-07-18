// ui.ts  -  Shared visual metadata (dark theme) so the dashboard and run detail
// stay consistent: one place mapping a status / timeline-kind to color + icon.

export const STATUS_META: Record<string, { badge: string; dot: string; label: string }> = {
  starting:   { badge: "bg-slate-500/15 text-slate-300",   dot: "bg-slate-400",   label: "starting" },
  awake:      { badge: "bg-emerald-500/15 text-emerald-300", dot: "bg-emerald-400", label: "awake" },
  sleeping:   { badge: "bg-sky-500/15 text-sky-300",         dot: "bg-sky-400",     label: "sleeping" },
  paused:     { badge: "bg-amber-500/15 text-amber-300",     dot: "bg-amber-400",   label: "paused" },
  completed:  { badge: "bg-violet-500/15 text-violet-300",   dot: "bg-violet-400",  label: "completed" },
  terminated: { badge: "bg-rose-500/15 text-rose-300",       dot: "bg-rose-400",    label: "terminated" },
};

export function statusMeta(status: string) {
  return STATUS_META[status] || STATUS_META.starting;
}

// Timeline row kinds -> icon + left-border accent + chip color.
export const KIND_META: Record<string, { icon: string; border: string; chip: string }> = {
  event:           { icon: "📩", border: "border-slate-500",  chip: "bg-slate-500/15 text-slate-300" },
  wakeup_decision: { icon: "🔎", border: "border-sky-500",    chip: "bg-sky-500/15 text-sky-300" },
  reasoning:       { icon: "🧠", border: "border-indigo-500", chip: "bg-indigo-500/15 text-indigo-300" },
  action:          { icon: "⚙️", border: "border-emerald-500",chip: "bg-emerald-500/15 text-emerald-300" },
  sleep:           { icon: "💤", border: "border-sky-700",    chip: "bg-sky-500/10 text-sky-400" },
  instruction:     { icon: "✍️", border: "border-amber-500",  chip: "bg-amber-500/15 text-amber-300" },
  status:          { icon: "◆", border: "border-slate-600",   chip: "bg-slate-500/15 text-slate-300" },
  final:           { icon: "📋", border: "border-violet-500", chip: "bg-violet-500/15 text-violet-300" },
  system:          { icon: "🧭", border: "border-slate-700",  chip: "bg-slate-500/15 text-slate-400" },
};

export function kindMeta(kind: string) {
  return KIND_META[kind] || KIND_META.system;
}
