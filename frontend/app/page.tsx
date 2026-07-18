"use client";
// Dashboard: create supervisor templates, start order runs, and see all runs.
import { useEffect, useState } from "react";
import { api } from "./lib/api";
import { statusMeta } from "./lib/ui";

export default function Dashboard() {
  const [supervisors, setSupervisors] = useState<any[]>([]);
  const [runs, setRuns] = useState<any[]>([]);
  const [error, setError] = useState("");

  async function refresh() {
    try {
      const [s, r] = await Promise.all([api.listSupervisors(), api.listRuns()]);
      setSupervisors(s);
      setRuns(r);
      setError("");
    } catch (e: any) {
      setError(e.message);
    }
  }

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 3000);
    return () => clearInterval(t);
  }, []);

  const active = runs.filter((r) => !["completed", "terminated"].includes(r.status));

  return (
    <div className="space-y-8">
      {/* intro / stat strip */}
      <div className="card flex flex-col md:flex-row md:items-center md:justify-between gap-5">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">
            One durable AI workflow per order —{" "}
            <span className="text-indigo-400">creation → delivery.</span>
          </h2>
          <p className="text-sm text-slate-400 mt-1 max-w-2xl">
            Each order runs as a long-lived Temporal workflow that sleeps, wakes on
            important events, reasons with an LLM, acts, and writes a final report.
          </p>
        </div>
        <div className="flex gap-6 shrink-0">
          <Stat label="templates" value={supervisors.length} />
          <Stat label="active" value={active.length} accent />
          <Stat label="total runs" value={runs.length} />
        </div>
      </div>

      {error && (
        <div className="badge bg-rose-500/15 text-rose-300 !rounded-lg !px-3 !py-2 w-full block mono">
          ✗ can’t reach backend ({error}) — is FastAPI on :8000 and the worker running?
        </div>
      )}

      <div className="grid md:grid-cols-2 gap-6">
        <SupervisorForm onCreated={refresh} />
        <StartRunForm supervisors={supervisors} onStarted={refresh} />
      </div>

      <SupervisorList supervisors={supervisors} />
      <RunList runs={runs} />
    </div>
  );
}

function Card({ step, title, children }: any) {
  return (
    <section className="card">
      <h2 className="font-semibold text-slate-100 mb-4 flex items-center gap-2">
        {step && (
          <span className="badge bg-indigo-500/15 text-indigo-300 mono !px-2 !py-0.5">
            {step}
          </span>
        )}
        {title}
      </h2>
      {children}
    </section>
  );
}

function SupervisorForm({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState("My Order Supervisor");
  const [instruction, setInstruction] = useState(
    "Supervise this order end to end. Keep the customer informed, fix payment and shipping problems via the right team, escalate anything unusual, and stay quiet when all is well."
  );
  const [aggr, setAggr] = useState("balanced");
  const [wakeup, setWakeup] = useState(30);
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    try {
      await api.createSupervisor({
        name,
        base_instruction: instruction,
        wakeup_aggressiveness: aggr,
        default_wakeup_seconds: Number(wakeup),
      });
      onCreated();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card step="01" title="Create a supervisor template">
      <div className="space-y-3 text-sm">
        <Field label="name">
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="base_instruction — the standing mission">
          <textarea
            className="input h-24 resize-none"
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
          />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="wakeup_aggressiveness">
            <select className="input" value={aggr} onChange={(e) => setAggr(e.target.value)}>
              <option value="low">low — only urgent</option>
              <option value="balanced">balanced</option>
              <option value="high">high — wakes often</option>
            </select>
          </Field>
          <Field label="default_sleep (s)">
            <input
              type="number"
              className="input"
              value={wakeup}
              onChange={(e) => setWakeup(Number(e.target.value))}
            />
          </Field>
        </div>
        <button className="btn w-full" onClick={submit} disabled={busy}>
          {busy ? "creating…" : "+ create supervisor"}
        </button>
      </div>
    </Card>
  );
}

function StartRunForm({ supervisors, onStarted }: any) {
  const [supId, setSupId] = useState("");
  const [orderId, setOrderId] = useState("ORD-1001");
  const [customer, setCustomer] = useState("Asha");
  const [item, setItem] = useState("Mechanical Keyboard");
  const [value, setValue] = useState(129);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!supId && supervisors.length) setSupId(supervisors[0].id);
  }, [supervisors]);

  async function submit() {
    setBusy(true);
    try {
      await api.createRun({
        supervisor_id: supId,
        order_id: orderId,
        order_context: { customer, item, value: Number(value) },
      });
      onStarted();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card step="02" title="Start an order run">
      <div className="space-y-3 text-sm">
        <Field label="supervisor template">
          <select className="input" value={supId} onChange={(e) => setSupId(e.target.value)}>
            {supervisors.length === 0 && <option>create a supervisor first…</option>}
            {supervisors.map((s: any) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="order_id">
            <input className="input mono" value={orderId} onChange={(e) => setOrderId(e.target.value)} />
          </Field>
          <Field label="customer">
            <input className="input" value={customer} onChange={(e) => setCustomer(e.target.value)} />
          </Field>
          <Field label="item">
            <input className="input" value={item} onChange={(e) => setItem(e.target.value)} />
          </Field>
          <Field label="value ($)">
            <input
              type="number"
              className="input"
              value={value}
              onChange={(e) => setValue(Number(e.target.value))}
            />
          </Field>
        </div>
        <button className="btn w-full" onClick={submit} disabled={busy || !supId}>
          {busy ? "starting…" : "▶  start supervised run"}
        </button>
      </div>
    </Card>
  );
}

function SupervisorList({ supervisors }: any) {
  return (
    <Card title="Supervisor templates">
      {supervisors.length === 0 ? (
        <p className="text-sm text-slate-500">none yet — create one above.</p>
      ) : (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {supervisors.map((s: any) => (
            <div key={s.id} className="rounded-lg border border-slate-800 bg-slate-950/40 p-3">
              <div className="font-medium text-slate-100">{s.name}</div>
              <div className="text-xs text-slate-500 mt-1 line-clamp-2">
                {s.base_instruction}
              </div>
              <div className="flex gap-2 mt-2">
                <span className="badge bg-slate-500/15 text-slate-300 mono">
                  {s.wakeup_aggressiveness}
                </span>
                <span className="badge bg-slate-500/15 text-slate-300 mono">
                  sleep {s.default_wakeup_seconds}s
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function RunList({ runs }: any) {
  return (
    <Card title="Runs — active & completed">
      {runs.length === 0 ? (
        <p className="text-sm text-slate-500">no runs yet — start one above.</p>
      ) : (
        <div className="overflow-hidden rounded-lg border border-slate-800">
          <table className="w-full text-sm">
            <thead className="bg-slate-950/50 text-left">
              <tr className="label">
                <th className="py-2.5 px-4">order</th>
                <th>supervisor</th>
                <th>status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r: any) => {
                const m = statusMeta(r.status);
                return (
                  <tr key={r.id} className="border-t border-slate-800/70 hover:bg-slate-800/30">
                    <td className="py-2.5 px-4 font-medium text-slate-100 mono">{r.order_id}</td>
                    <td className="text-slate-400">{r.supervisor_name}</td>
                    <td>
                      <span className={`badge ${m.badge} mono`}>
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${m.dot} ${
                            r.status === "sleeping" ? "animate-softpulse" : ""
                          }`}
                        />
                        {m.label}
                      </span>
                    </td>
                    <td className="text-right pr-4">
                      <a className="text-indigo-400 hover:text-indigo-300 font-medium" href={`/runs/${r.id}`}>
                        open →
                      </a>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function Field({ label, children }: any) {
  return (
    <label className="block">
      <span className="label mono">{label}</span>
      <div className="mt-1.5">{children}</div>
    </label>
  );
}

function Stat({ label, value, accent }: any) {
  return (
    <div className="text-center">
      <div className={`text-2xl font-bold ${accent ? "text-indigo-400" : "text-slate-100"}`}>
        {value}
      </div>
      <div className="label mono">{label}</div>
    </div>
  );
}
