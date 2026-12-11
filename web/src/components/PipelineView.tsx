import { useState } from "react";
import type { Day, DriveDetail, Guardrails, Meta, ModelInfo, Results } from "../types";
import { Donut } from "./charts";
import { n } from "../api";

type Props = {
  meta: Meta;
  day: Day | null;
  model: ModelInfo | null;
  guard: Guardrails | null;
  results: Results | null;
  drive: DriveDetail | null;
  playing: boolean;
  onPickDrive: (id: string) => void;
  onClearDrive: () => void;
};

const STAGES = [
  { key: "telemetry", icon: "📡", title: "SMART telemetry" },
  { key: "features", icon: "🧮", title: "Features" },
  { key: "model", icon: "🧠", title: "Frozen model" },
  { key: "decision", icon: "⚖️", title: "Decision" },
  { key: "guardrails", icon: "🛡️", title: "Guardrails" },
  { key: "action", icon: "🔧", title: "Action" },
  { key: "outcome", icon: "🏁", title: "Outcome" },
] as const;

const STATUS_COLOR: Record<string, string> = {
  ok: "#338ced", info: "#5b6573", watch: "#d28e05", alert: "#f18a59", blocked: "#9887ef",
  acting: "#338ced", good: "#0aac23", bad: "#dc3c3d", muted: "#5b6573",
};

const pct = (v: number) => `${(v * 100).toFixed(0)}%`;

export default function PipelineView({ meta, day, model, guard, results, drive, playing, onPickDrive, onClearDrive }: Props) {
  const [open, setOpen] = useState<string>("decision");
  const [q, setQ] = useState("");
  if (!day) return null;
  const k = day.kpis;
  const ec = day.event_counts;
  const levels = [1, 2, 3, 4].map((b) => day.risk.filter((r) => r[1] === b).length);
  const card = model?.card;
  const smart = model?.smart;
  const unplannedToday = n(ec.surprise) + n(ec.warned_failure) + n(ec.late_failure);
  const summary: Record<string, { big: string; sub: string }> = {
    telemetry: { big: n(k.fleet).toLocaleString(), sub: "drives reported SMART counters" },
    features: { big: card ? String(card.features) : "—", sub: `features per drive from ${smart ? smart.error_counters.length + smart.context.length : 10} SMART attributes` },
    model: { big: n(k.fleet).toLocaleString(), sub: "drives scored: chance of failing in 30 days" },
    decision: { big: n(k.above).toLocaleString(), sub: `at or above the watch line${n(k.deferred) ? ` · ${n(k.deferred).toLocaleString()} wait for capacity` : ""}` },
    guardrails: { big: String(n(ec.review_requested)), sub: `stopped for a human today · ${n(ec.review_approved)} approved` },
    action: { big: String(n(ec.cordon) + n(ec.migrate) + n(ec.drain)), sub: `protective actions today · ${n(ec.warn)} watches` },
    outcome: { big: `${n(ec.prevented)} / ${unplannedToday}`, sub: `prevented / unplanned failures today · ${n(ec.false_alarm)} false alarms` },
  };
  const step = (key: string) => drive?.pipeline.find((s) => s.key === key);

  return (
    <div className="pipeline">
      <div className="trace-bar">
        {drive ? (
          <>
            <span>Tracing drive <code>{drive.drive.drive_id}</code> on {drive.date} · {drive.state_label}</span>
            <button onClick={onClearDrive}>Show the whole fleet</button>
          </>
        ) : (
          <span className="muted">Showing the whole fleet today. Click a drive on the fleet map, an event, or a featured drive to trace its path.</span>
        )}
        <span className="grow" />
        {meta.spotlights.slice(0, 6).map((s) => (
          <button key={s.drive_id} className="chipbtn" title={s.reason} onClick={() => onPickDrive(s.drive_id)}>
            {s.drive_id}
          </button>
        ))}
        <form onSubmit={(e) => { e.preventDefault(); if (q.trim()) onPickDrive(q.trim()); }}>
          <input placeholder="drive id…" value={q} onChange={(e) => setQ(e.target.value)} />
        </form>
      </div>

      <div className={`flow ${playing ? "live" : ""}`}>
        {STAGES.map((s, i) => {
          const st = step(s.key);
          const color = st ? STATUS_COLOR[st.status] ?? "#338ced" : "#338ced";
          return (
            <div className="flow-cell" key={s.key}>
              <button
                className={`stage ${open === s.key ? "open" : ""} ${st ? "traced" : ""}`}
                style={{ borderColor: open === s.key || st ? color : undefined }}
                onClick={() => setOpen(s.key)}
              >
                <div className="stage-h"><span className="stage-i">{s.icon}</span>{s.title}</div>
                {st ? (
                  <div className="stage-trace" style={{ color }}>{st.text}</div>
                ) : (
                  <>
                    <div className="stage-big">{summary[s.key].big}</div>
                    <div className="stage-sub">{summary[s.key].sub}</div>
                  </>
                )}
              </button>
              {i < STAGES.length - 1 && (
                <div className="pipe"><span className="pulse" /><span className="pulse p2" /><span className="pulse p3" /></div>
              )}
            </div>
          );
        })}
      </div>

      <div className="stage-detail">
        {open === "telemetry" && (
          <div>
            <h3>SMART telemetry</h3>
            <p>Every drive reports its SMART health counters once a day (Backblaze's public daily files). The replay reads the real reports for each day of the window; failures land on the day Backblaze recorded them.</p>
            {drive?.smart ? (
              <table className="kv">
                <tbody>
                  {Object.entries(drive.smart).filter(([k2]) => k2 !== "p_fail").map(([k2, v]) => (
                    <tr key={k2}><td>{k2.replace(/_/g, " ")}</td><td>{v === null ? "—" : Number(v).toLocaleString()}</td></tr>
                  ))}
                </tbody>
              </table>
            ) : drive ? <p className="muted">{step("telemetry")?.text}</p> : null}
            <Foot>{step("telemetry")?.source ?? "docs/demo_q3_replay.md · days.parquet (fleet = drives scored that day)"}</Foot>
          </div>
        )}
        {open === "features" && smart && (
          <div>
            <h3>Features: {card ? `${card.features} per drive per day` : "trend features"}</h3>
            <div className="attr-cols">
              <div>
                <h4>{smart.error_counters.length} error counters <span className="muted">· full family over {smart.windows_days.join(", ")} days</span></h4>
                {smart.error_counters.map((a) => <div className="attr" key={a.name}><span className="sid">SMART {a.smart_id}</span>{a.label}</div>)}
                <p className="muted small">Rolling mean, maximum and spread, changes, slopes, days with increases, spike counts, and a comparison with drives of the same model.</p>
              </div>
              <div>
                <h4>{smart.context.length} context counters <span className="muted">· value plus its {smart.context_delta_windows_days.join(" and ")}-day change</span></h4>
                {smart.context.map((a) => <div className="attr" key={a.name}><span className="sid ctx">SMART {a.smart_id}</span>{a.label}</div>)}
              </div>
            </div>
            {card && card.top_features.length > 0 && (
              <>
                <h4>What Stage 1 leans on most</h4>
                {card.top_features.slice(0, 6).map((f) => (
                  <div className="frow" key={f.name}><span className="fl">{f.label}</span><span className="fb"><span style={{ width: `${(100 * f.share) / card.top_features[0].share}%` }} /></span><span className="fp">{pct(f.share)}</span></div>
                ))}
              </>
            )}
            <Foot>{smart.source}; docs/report.md §5{card ? ` · ${card.features} features: ${model?.card_source}` : ""}</Foot>
          </div>
        )}
        {open === "model" && (
          <div>
            <h3>{card?.name ?? "Frozen scorer"} <span className="muted">· {card?.folder ?? meta.scorer}</span></h3>
            {card ? (
              <table className="kv">
                <tbody>
                  <tr><td>Predicts</td><td>will a drive fail within {card.horizon_days} days?</td></tr>
                  <tr><td>Learned from</td><td>{card.windows.train_start} – {card.windows.train_end}; tuned on {card.windows.validation_start} – {card.windows.validation_end}. Frozen before the replayed quarter.</td></tr>
                  <tr><td>Stage 1</td><td>{card.stage1.kind}, {card.stage1.trees} trees, screens every drive on {card.features} features</td></tr>
                  <tr><td>Stage 2</td><td>{card.stage2.map((m) => `${m.kind === "lightgbm" ? "LightGBM" : m.kind === "cox" ? "Cox survival" : m.kind} (${m.trees ?? "?"} trees, ${pct(m.weight)})`).join(" + ")} re-rank the risky few</td></tr>
                  {card.validation_drive_ap != null && <tr><td>Validation AP</td><td>{card.validation_drive_ap.toFixed(3)} (per drive)</td></tr>}
                </tbody>
              </table>
            ) : <p className="muted">No model card in this recording.</p>}
            {drive && <p>Today's score for <code>{drive.drive.drive_id}</code>: <b>{drive.score?.toFixed(3) ?? "below the watch line"}</b></p>}
            <Foot>{model?.card_source}</Foot>
          </div>
        )}
        {open === "decision" && (
          <div>
            <h3>Decision: risk against the cut-offs</h3>
            <TierBar thresholds={meta.thresholds} ramp={meta.risk_ramp} score={drive?.score ?? null} />
            <div className="levels">
              {[1, 2, 3, 4].map((b, j) => (
                <div className="lvl" key={b}>
                  <span className="dot" style={{ background: meta.risk_ramp[String(b)] }} />
                  {meta.risk_levels[String(b)]} <b>{levels[j].toLocaleString()}</b>
                </div>
              ))}
            </div>
            <p className="muted small">Drives at or above the watch line today, by level. The agent decides them highest score first, at most {String(meta.settings.actions_per_day ?? "")} cordon / migrate / drain actions a day; the rest wait.</p>
            <Foot>meta.json action_thresholds · risk.parquet · src/simulator/replay.py</Foot>
          </div>
        )}
        {open === "guardrails" && guard && (
          <div>
            <h3>Guardrails <span className="muted">· {guard.rules.length} rules, safety before operations before efficiency</span></h3>
            {drive && <p>For <code>{drive.drive.drive_id}</code>: {step("guardrails")?.text}</p>}
            <div className="rules">
              {guard.rules.map((r) => (
                <div className={`rule-row ${guard.stops_so_far[r.id] ? "hit" : ""}`} key={r.id}>
                  <code>{r.id}</code>
                  <span className={`sev ${r.severity}`}>{r.severity}</span>
                  <span className="rd">{r.description}</span>
                  {guard.stops_so_far[r.id] ? <span className="stops">{guard.stops_so_far[r.id]} stop{guard.stops_so_far[r.id] === 1 ? "" : "s"} so far</span> : null}
                </div>
              ))}
            </div>
            <Foot>{guard.source}</Foot>
          </div>
        )}
        {open === "action" && (
          <div>
            <h3>Action ladder</h3>
            <div className="ladder">
              {[
                ["warn", "👁️ Watch", "a ticket someone reads; nothing touched"],
                ["cordon", "🚧 Cordon", "stop new writes, schedule a check"],
                ["migrate", "🔀 Migrate", "move the data off, planned swap"],
                ["drain", "⏏️ Drain", "drain the drive now, priority swap (one at a time)"],
              ].map(([key, label, d]) => (
                <div className="rung" key={key}>
                  <b>{label}</b><span className="muted">{d}</span><span className="cnt">{n(ec[key])} today · {n(k[`actions_${key}`]).toLocaleString()} so far</span>
                </div>
              ))}
            </div>
            {drive && <p>For <code>{drive.drive.drive_id}</code>: {step("action")?.text}</p>}
            <p className="muted small">Execution is simulated: no real drive was cordoned. The decisions are the agent's own (MAPE-K graph and guardrails) on that day's scores.</p>
            <Foot>configs/demo.yaml action_cost · docs/demo_q3_replay.md</Foot>
          </div>
        )}
        {open === "outcome" && results && (
          <div className="outcome">
            <Donut parts={[
              { label: "No warning", value: results.failure_mix.surprise ?? 0, color: "#dc3c3d" },
              { label: "Prevented", value: results.failure_mix.prevented ?? 0, color: "#0aac23" },
              { label: "After a false alarm", value: results.failure_mix.late_failure ?? 0, color: "#c9a0dc" },
              { label: "Watched only", value: results.failure_mix.warned_failure ?? 0, color: "#f18a59" },
            ]} />
            <div>
              <h3>Outcome so far</h3>
              <p><b>{n(results.agent.prevented)}</b> failures prevented (data already moved), <b>{n(results.agent.unplanned)}</b> unplanned, <b>{n(results.agent.false_alarms)}</b> false alarms (no failure within {String(meta.settings.outcome_days ?? 30)} days).</p>
              {drive && <p>For <code>{drive.drive.drive_id}</code>: {step("outcome")?.text}</p>}
              <Foot>events.parquet · components.failure_mix</Foot>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function TierBar({ thresholds, ramp, score }: { thresholds: Record<string, number>; ramp: Record<string, string>; score: number | null }) {
  const lo = Math.max(0, Math.min(thresholds.warn - (1 - thresholds.warn) * 0.6, thresholds.warn - 0.05));
  const X = (v: number) => `${Math.max(0, Math.min(100, ((v - lo) / (1 - lo)) * 100))}%`;
  const tiers = [["warn", 1, "Watch"], ["cordon", 2, "Cordon"], ["migrate", 3, "Migrate"], ["drain", 4, "Drain"]] as const;
  return (
    <div className="tierbar">
      <div className="tb-track">
        {tiers.map(([t, b], j) => {
          const end = j < 3 ? thresholds[tiers[j + 1][0]] : 1;
          return <span key={t} className="tb-seg" style={{ left: X(thresholds[t]), width: `calc(${X(end)} - ${X(thresholds[t])})`, background: ramp[String(b)] }} />;
        })}
        {score !== null && <span className="tb-score" style={{ left: X(score) }}><span>{score.toFixed(3)}</span></span>}
      </div>
      <div className="tb-labels">
        {tiers.map(([t, , label]) => <span key={t} style={{ left: X(thresholds[t]) }}>{label} ≥ {thresholds[t].toFixed(3)}</span>)}
      </div>
    </div>
  );
}

function Foot({ children }: { children: React.ReactNode }) {
  return <div className="foot">Source: {children}</div>;
}
