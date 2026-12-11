import type { Costs, Meta, Results, Timeline } from "../types";
import { Donut, LineChart } from "./charts";
import { money, n } from "../api";

type Props = {
  meta: Meta;
  results: Results | null;
  timeline: Timeline | null;
  dayIdx: number;
  baseline: boolean;
  costs: Costs;
  setCosts: (c: Costs) => void;
};

export default function ResultsView({ meta, results, timeline, dayIdx, baseline, costs, setCosts }: Props) {
  if (!results || !timeline) return null;
  const a = results.agent;
  const r = results.reactive;
  const b = results.breakdown;
  const f = costs.failure_cost;
  const mix = results.failure_mix;
  const cmp = [
    { label: "Failures prevented", agent: n(a.prevented), base: r.prevented, good: "up" },
    { label: "Unplanned failures", agent: n(a.unplanned), base: r.unplanned, good: "down" },
    { label: "False alarms", agent: n(a.false_alarms), base: r.false_alarms, good: "down" },
    { label: "Protective actions", agent: n(a.protective_actions), base: r.protective_actions, good: "" },
    { label: "Total cost so far", agent: n(a.cost), base: r.cost, good: "down", money: true },
  ];
  return (
    <div className="results">
      <div className="res-top">
        <div className="panel">
          <div className="panel-h"><span>{baseline ? "Replace on failure (no prediction)" : "With the agent"} · so far</span><span className="muted">{results.date}</span></div>
          <div className="res-kpis">
            <Big label="Failures prevented" v={baseline ? "0" : n(a.prevented).toLocaleString()} c="#0aac23" />
            <Big label="Unplanned failures" v={(baseline ? r.unplanned : n(a.unplanned)).toLocaleString()} c="#dc3c3d" />
            <Big label="False alarms" v={baseline ? "0" : n(a.false_alarms).toLocaleString()} c="#8b96a5" />
            <Big label="Average warning" v={baseline || a.avg_lead_days == null ? "—" : `${n(a.avg_lead_days).toFixed(1)} days`} c="#338ced" />
            <Big label="Net savings vs reactive" v={money(baseline ? 0 : n(a.net_savings))} c={n(a.net_savings) >= 0 || baseline ? "#0aac23" : "#f18a59"} />
            <Big label="Human approvals" v={baseline ? "0" : n(a.reviews_approved).toLocaleString()} c="#9887ef" sub={!baseline && n(a.reviews_pending) ? `${a.reviews_pending} waiting` : undefined} />
          </div>
        </div>
        <div className="panel mixp">
          <div className="panel-h"><span>Failure mix</span><span className="muted">real failures so far</span></div>
          <div className="mix">
            <Donut parts={baseline
              ? [{ label: "Unplanned", value: r.unplanned, color: "#dc3c3d" }]
              : [
                  { label: "No warning", value: mix.surprise ?? 0, color: "#dc3c3d" },
                  { label: "Prevented", value: mix.prevented ?? 0, color: "#0aac23" },
                  { label: "After a false alarm", value: mix.late_failure ?? 0, color: "#c9a0dc" },
                  { label: "Watched only", value: mix.warned_failure ?? 0, color: "#f18a59" },
                ]} />
            <div className="mix-legend">
              {(baseline
                ? [["Unplanned (every failure)", r.unplanned, "#dc3c3d"]]
                : [["Prevented", mix.prevented, "#0aac23"], ["No warning", mix.surprise, "#dc3c3d"], ["Watched only", mix.warned_failure, "#f18a59"], ["After a false alarm", mix.late_failure, "#c9a0dc"]]
              ).map(([l, v, c]) => (
                <div key={String(l)}><span className="dot" style={{ background: String(c) }} />{l} <b>{Number(v ?? 0).toLocaleString()}</b></div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="res-mid">
        <div className="panel">
          <div className="panel-h"><span>Cumulative cost: reactive vs the agent</span><span className="legend-inline"><i style={{ background: "#e76624" }} />replace on failure <i style={{ background: "#338ced" }} />with the agent</span></div>
          <LineChart dates={timeline.dates} upto={dayIdx} series={[
            { name: "reactive", color: "#e76624", values: timeline.reactive, dashed: true },
            { name: "agent", color: "#338ced", values: timeline.agent },
          ]} />
        </div>
        <div className="panel">
          <div className="panel-h"><span>Net savings over time</span><span className="muted">{money(timeline.savings[dayIdx])} today</span></div>
          <LineChart dates={timeline.dates} upto={dayIdx} series={[{ name: "savings", color: "#0aac23", values: timeline.savings }]} zero />
        </div>
      </div>

      <div className="res-bot">
        <div className="panel">
          <div className="panel-h"><span>Same fleet, same failures: the agent vs replacing on failure</span></div>
          <table className="cmp">
            <thead><tr><th /><th>Replace on failure</th><th>With the agent</th><th>Difference</th></tr></thead>
            <tbody>
              {cmp.map((row) => {
                const d = row.agent - row.base;
                const better = row.good === "up" ? d > 0 : row.good === "down" ? d < 0 : null;
                const fmt = (v: number) => (row.money ? money(v) : v.toLocaleString());
                return (
                  <tr key={row.label} className={baseline ? "base-on" : ""}>
                    <td>{row.label}</td><td>{fmt(row.base)}</td><td>{fmt(row.agent)}</td>
                    <td className={better === null || d === 0 ? "" : better ? "pos" : "neg"}>{d > 0 ? "+" : d < 0 ? "−" : ""}{fmt(Math.abs(d))}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="muted small">"Replace on failure" is the engine's own reactive baseline (cost_timeline): every real failure is an unplanned incident at full cost. A simple-rule baseline (for example "act when SMART 5 rises") is not in the recording.</p>
        </div>
        <div className="panel">
          <div className="panel-h"><span>How the savings are calculated</span><span className="muted">day {dayIdx + 1}</span></div>
          <table className="kv sv">
            <tbody>
              <tr><td>Replace on failure</td><td>{b.failures.toLocaleString()} failures × {money(f)}</td><td>{money(b.reactive)}</td></tr>
              <tr><td>Agent: actions</td><td>{Object.entries(b.actions).filter(([, v]) => v).map(([t, v]) => `${v.toLocaleString()} ${t} × ${money(costs.action_cost[t as keyof Costs["action_cost"]])}`).join(" + ") || "—"}</td><td>{money(Object.values(b.action_spend).reduce((x, y) => x + y, 0))}</td></tr>
              <tr><td>Agent: prevented</td><td>{b.prevented.toLocaleString()} × (1 − {(b.p_save * 100).toFixed(0)}%) × {money(f)}</td><td>{money(b.residual)}</td></tr>
              <tr><td>Agent: unplanned</td><td>{b.unplanned.toLocaleString()} × {money(f)}</td><td>{money(b.unplanned_cost)}</td></tr>
              <tr className="tot"><td>Net savings</td><td /><td>{money(b.savings)}</td></tr>
            </tbody>
          </table>
          <div className="sliders">
            <label>Cost of an unplanned failure <b>{money(costs.failure_cost)}</b>
              <input type="range" min={500} max={20000} step={250} value={costs.failure_cost} onChange={(e) => setCosts({ ...costs, failure_cost: Number(e.target.value) })} />
            </label>
            <label>Share avoided when data moved first <b>{(costs.p_save * 100).toFixed(0)}%</b>
              <input type="range" min={0.5} max={1} step={0.05} value={costs.p_save} onChange={(e) => setCosts({ ...costs, p_save: Number(e.target.value) })} />
            </label>
            <button className="linkbtn" onClick={() => setCosts(meta.costs)}>Reset to configs/demo.yaml</button>
          </div>
          <p className="muted small">Counts are measured by the replay; the money is illustrative (configs/demo.yaml costs: the project has no measured cost data). Computed by components.savings_breakdown / cost_timeline, the same as the Streamlit app.</p>
        </div>
      </div>
    </div>
  );
}

function Big({ label, v, c, sub }: { label: string; v: string; c: string; sub?: string }) {
  return (
    <div className="big">
      <div className="big-v" style={{ color: c }}>{v}</div>
      <div className="big-l">{label}</div>
      {sub && <div className="big-s">{sub}</div>}
    </div>
  );
}
