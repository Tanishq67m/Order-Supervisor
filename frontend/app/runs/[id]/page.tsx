"use client";
// Run detail: watch the timeline live, inject events, add instructions, and
// pause / resume / terminate the run. This is the screen you'll demo the most.
import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { api, EVENT_TYPES } from "../../lib/api";
import { statusMeta, kindMeta } from "../../lib/ui";

export default function RunDetail() {
  const { id } = useParams<{ id: string }>();
  const [run, setRun] = useState<any>(null);
  const [live, setLive] = useState<any>(null);
  const [instruction, setInstruction] = useState("");
  const [msg, setMsg] = useState("");

  async function refresh() {
    try {
      const r = await api.getRun(id);
      setRun(r);
      if (!["completed", "terminated"].includes(r.status)) {
        try {
          setLive(await api.getRunState(id));
        } catch {}
      }
    } catch (e: any) {
      setMsg(e.message);
    }
  }

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 2000);
    return () => clearInterval(t);
  }, [id]);

  async function flash(fn: () => Promise<any>, label: string) {
    try {
      await fn();
      setMsg(`✓ ${label}`);
      refresh();
    } catch (e: any) {
      setMsg(`✗ ${e.message}`);
    }
  }

  if (!run) return <p className="text-sm text-slate-500 mono">loading run…</p>;

  const m = statusMeta(run.status);
  const final = run.final_output;

  return (
    <div className="space-y-6">
      <a href="/" className="text-sm text-indigo-400 hover:text-indigo-300 mono">← all runs</a>

      {/* header / snapshot */}
      <div className="card">
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div>
            <h1 className="text-xl font-bold text-slate-100">
              Order <span className="mono text-indigo-400">{run.order_id}</span>
            </h1>
            <p className="text-sm text-slate-400 mt-0.5">
              {run.supervisor_name}
              <span className="mx-2 text-slate-600">·</span>
              <span className="mono text-xs text-slate-500">{run.workflow_id}</span>
            </p>
            {run.order_context && (
              <div className="flex gap-2 mt-2 flex-wrap">
                {Object.entries(run.order_context).map(([k, v]) => (
                  <span key={k} className="badge bg-slate-500/15 text-slate-300 mono">
                    {k}={String(v)}
                  </span>
                ))}
              </div>
            )}
          </div>
          <span className={`badge ${m.badge} mono text-sm !px-3 !py-1.5`}>
            <span
              className={`h-2 w-2 rounded-full ${m.dot} ${
                run.sleep_state === "sleeping" ? "animate-softpulse" : ""
              }`}
            />
            {m.label}
          </span>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-5">
          <Stat label="sleep_state" value={run.sleep_state} />
          <Stat label="next_wakeup" value={fmt(run.next_wakeup_at)} />
          <Stat label="pending_events" value={live?.pending_events ?? "—"} />
          <Stat label="agent_runs" value={live?.iterations ?? "—"} />
        </div>
      </div>

      {/* memory + guidance */}
      <div className="grid md:grid-cols-2 gap-4">
        <Panel title="🧠 compact_memory" hint="rolling summary the agent rewrites each time it thinks">
          <p className="text-sm whitespace-pre-wrap text-slate-300">
            {run.memory_summary || "(empty — nothing has happened yet)"}
          </p>
        </Panel>
        <Panel title="🎯 wakeup_guidance" hint="the agent teaching its own classifier what to watch for">
          <p className="text-sm whitespace-pre-wrap text-slate-300">
            {run.wakeup_guidance || "(none yet)"}
          </p>
        </Panel>
      </div>

      {/* controls */}
      {!final && (
        <div className="grid md:grid-cols-2 gap-4">
          <Panel title="⚡ inject_event" hint="the event generator — signals the workflow">
            <div className="flex flex-wrap gap-2">
              {EVENT_TYPES.map((t) => (
                <button
                  key={t}
                  className="btn-secondary mono !text-xs"
                  onClick={() => flash(() => api.injectEvent(id, t), `sent ${t}`)}
                >
                  {t}
                </button>
              ))}
            </div>
          </Panel>

          <Panel title="🕹 run_controls">
            <div className="flex gap-2 mb-3">
              <button className="btn-secondary" onClick={() => flash(() => api.interrupt(id), "paused")}>
                ⏸ pause
              </button>
              <button className="btn-secondary" onClick={() => flash(() => api.resume(id), "resumed")}>
                ▶ resume
              </button>
              <button className="btn-danger" onClick={() => flash(() => api.terminate(id), "terminating")}>
                ⏹ terminate
              </button>
            </div>
            <div className="flex gap-2">
              <input
                className="input"
                placeholder='e.g. "if shipment is delayed, escalate immediately"'
                value={instruction}
                onChange={(e) => setInstruction(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && instruction.trim())
                    flash(async () => {
                      await api.addInstruction(id, instruction);
                      setInstruction("");
                    }, "instruction added");
                }}
              />
              <button
                className="btn shrink-0"
                onClick={() =>
                  flash(async () => {
                    await api.addInstruction(id, instruction);
                    setInstruction("");
                  }, "instruction added")
                }
              >
                add
              </button>
            </div>
          </Panel>
        </div>
      )}

      {msg && <div className="text-xs text-slate-500 mono">{msg}</div>}

      {/* final report */}
      {final && (
        <Panel title="📋 final_report" hint="generated by a final agent pass when the workflow completed">
          <FinalReport report={final} />
        </Panel>
      )}

      {/* timeline (console style) */}
      <Panel title="🧾 timeline" hint="every event, decision, action & instruction — the audit trail">
        <div className="rounded-lg border border-slate-800 bg-slate-950/60 divide-y divide-slate-800/70">
          {run.timeline?.length === 0 && (
            <p className="text-sm text-slate-600 mono p-3">// nothing yet…</p>
          )}
          {run.timeline?.map((row: any) => {
            const km = kindMeta(row.kind);
            return (
              <div key={row.id} className={`border-l-2 ${km.border} px-3 py-2 hover:bg-slate-800/20`}>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="mono text-[11px] text-slate-600">{fmt(row.ts)}</span>
                  <span>{km.icon}</span>
                  <span className={`badge ${km.chip} mono !py-0.5 !text-[10px]`}>{row.kind}</span>
                  <span className="mono text-xs text-slate-300">{row.name}</span>
                </div>
                {row.summary && <p className="text-sm text-slate-400 mt-1 pl-1">{row.summary}</p>}
              </div>
            );
          })}
        </div>
      </Panel>
    </div>
  );
}

function FinalReport({ report }: { report: any }) {
  return (
    <div className="space-y-3 text-sm text-slate-300">
      <div className="rounded-lg bg-violet-500/10 border border-violet-500/30 p-3">
        <b className="text-violet-300">summary.</b> {report.summary}
      </div>
      <ReportList title="⚙️ important actions" items={report.important_actions} />
      <ReportList title="💡 key learnings" items={report.learnings} />
      <ReportList title="📣 feedback & recommendations" items={report.feedback} />
      {report._completion_reason && (
        <p className="text-xs text-slate-600 mono">completion_reason: {report._completion_reason}</p>
      )}
    </div>
  );
}

function ReportList({ title, items }: { title: string; items?: string[] }) {
  if (!items || items.length === 0) return null;
  return (
    <div>
      <b className="text-slate-200">{title}</b>
      <ul className="list-disc ml-5 mt-1 space-y-0.5 text-slate-400">
        {items.map((x, i) => (
          <li key={i}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

function Panel({ title, hint, children }: any) {
  return (
    <section className="card">
      <h3 className="font-semibold text-slate-100 mono text-[15px]">{title}</h3>
      {hint ? (
        <p className="text-xs text-slate-500 mb-3 mt-0.5">{hint}</p>
      ) : (
        <div className="mb-3" />
      )}
      {children}
    </section>
  );
}

function Stat({ label, value }: any) {
  return (
    <div className="rounded-lg bg-slate-950/50 border border-slate-800 px-3 py-2">
      <div className="label mono">{label}</div>
      <div className="font-medium text-slate-200 mt-1 mono text-sm">{String(value)}</div>
    </div>
  );
}

function fmt(ts?: string) {
  if (!ts) return "—";
  try {
    return new Date(ts).toLocaleTimeString();
  } catch {
    return ts;
  }
}
