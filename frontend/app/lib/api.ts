// api.ts  -  Thin wrapper around fetch so the components stay readable.
// Every function talks to the FastAPI backend. The base URL comes from
// NEXT_PUBLIC_API_BASE (see .env.local).

const BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

async function req(path: string, opts: RequestInit = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
    ...opts,
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export const api = {
  // supervisors
  listSupervisors: () => req("/api/supervisors"),
  createSupervisor: (body: any) =>
    req("/api/supervisors", { method: "POST", body: JSON.stringify(body) }),

  // runs
  listRuns: () => req("/api/runs"),
  getRun: (id: string) => req(`/api/runs/${id}`),
  getRunState: (id: string) => req(`/api/runs/${id}/state`),
  createRun: (body: any) =>
    req("/api/runs", { method: "POST", body: JSON.stringify(body) }),

  // signals
  injectEvent: (id: string, type: string, data: any = {}) =>
    req(`/api/runs/${id}/events`, { method: "POST", body: JSON.stringify({ type, data }) }),
  addInstruction: (id: string, text: string) =>
    req(`/api/runs/${id}/instructions`, { method: "POST", body: JSON.stringify({ text }) }),
  interrupt: (id: string) => req(`/api/runs/${id}/interrupt`, { method: "POST" }),
  resume: (id: string) => req(`/api/runs/${id}/resume`, { method: "POST" }),
  terminate: (id: string) => req(`/api/runs/${id}/terminate`, { method: "POST" }),
};

// The event types the simulator/UI can inject.
export const EVENT_TYPES = [
  "order_created",
  "payment_confirmed",
  "payment_failed",
  "shipment_created",
  "shipment_delayed",
  "delivered",
  "refund_requested",
  "customer_message_received",
  "no_update_for_n_hours",
];
