import type { Costs, Day, DriveDetail, Guardrails, Meta, ModelInfo, Results, Timeline, Topology } from "./types";

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return (await r.json()) as T;
}

export function costQuery(c: Costs | null): string {
  if (!c) return "";
  const p = new URLSearchParams({
    failure_cost: String(c.failure_cost),
    p_save: String(c.p_save),
    ...Object.fromEntries(Object.entries(c.action_cost).map(([k, v]) => [k, String(v)])),
  });
  return "?" + p.toString();
}

export const api = {
  meta: () => get<Meta>("/api/meta"),
  topology: () => get<Topology>("/api/topology"),
  day: (i: number) => get<Day>(`/api/day/${i}`),
  states: async (i: number): Promise<Uint8Array> => {
    const r = await fetch(`/api/day/${i}/states`);
    if (!r.ok) throw new Error(`states ${i}: ${r.status}`);
    return new Uint8Array(await r.arrayBuffer());
  },
  timeline: (c: Costs | null) => get<Timeline>(`/api/timeline${costQuery(c)}`),
  results: (i: number, c: Costs | null) => get<Results>(`/api/results/${i}${costQuery(c)}`),
  model: () => get<ModelInfo>("/api/model"),
  guardrails: (i: number) => get<Guardrails>(`/api/guardrails/${i}`),
  drive: (id: string, i: number) => get<DriveDetail>(`/api/drive/${encodeURIComponent(id)}?day=${i}`),
  search: (q: string) => get<string[]>(`/api/search?q=${encodeURIComponent(q)}`),
};

export function money(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const sign = v < 0 ? "−" : "";
  const a = Math.abs(v);
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(2)}M`;
  if (a >= 1e4) return `${sign}$${(a / 1e3).toFixed(0)}k`;
  return `${sign}$${a.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}

export function fmtDate(iso: string, opts: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" }): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", { ...opts, timeZone: "UTC" });
}

export const n = (v: unknown): number => (typeof v === "number" ? v : 0);
