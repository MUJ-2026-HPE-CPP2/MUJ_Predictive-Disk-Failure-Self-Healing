import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, fmtDate, money, n } from "./api";
import type { Costs, Day, DriveDetail, Guardrails, Meta, ModelInfo, Results, Timeline, Topology, Tour } from "./types";
import FleetMap from "./components/FleetMap";
import Feed from "./components/Feed";
import PipelineView from "./components/PipelineView";
import ResultsView from "./components/ResultsView";
import DriveDrawer from "./components/DriveDrawer";

type View = "fleet" | "pipeline" | "results";
const SPEEDS = [1, 2, 4, 8];
const LINGER_DAYS = 4; // components.story_slot_html

function initialParams() {
  const p = new URLSearchParams(window.location.search);
  return {
    view: (p.get("view") as View) || "fleet",
    day: p.get("day") ? Number(p.get("day")) : 0,
    drive: p.get("drive"),
    baseline: p.get("baseline") === "1",
  };
}

export default function App() {
  const init = useMemo(initialParams, []);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [topo, setTopo] = useState<Topology | null>(null);
  const [model, setModel] = useState<ModelInfo | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [view, setView] = useState<View>(init.view);
  const [dayIdx, setDayIdx] = useState(init.day);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(2);
  const [day, setDay] = useState<Day | null>(null);
  const [states, setStates] = useState<Uint8Array | null>(null);
  const [baseline, setBaseline] = useState(init.baseline);
  const [costs, setCosts] = useState<Costs | null>(null);
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [results, setResults] = useState<Results | null>(null);
  const [guard, setGuard] = useState<Guardrails | null>(null);
  const [selId, setSelId] = useState<string | null>(init.drive);
  const [drive, setDrive] = useState<DriveDetail | null>(null);
  const [drawer, setDrawer] = useState(!!init.drive);
  const [moment, setMoment] = useState<number | null>(null);
  const [toasts, setToasts] = useState<{ id: number; icon: string; text: string }[]>([]);
  const cache = useRef(new Map<number, Promise<[Day, Uint8Array]>>());
  const lastShown = useRef(-1);

  useEffect(() => {
    Promise.all([api.meta(), api.topology()])
      .then(([m, t]) => { setMeta(m); setTopo(t); setCosts(m.costs); })
      .catch((e) => setErr(String(e)));
    api.model().then(setModel).catch(() => undefined);
  }, []);

  const nDays = meta?.dates.length ?? 0;
  const load = useCallback((i: number) => {
    let p = cache.current.get(i);
    if (!p) {
      p = Promise.all([api.day(i), api.states(i)]);
      cache.current.set(i, p);
      p.catch(() => cache.current.delete(i));
    }
    return p;
  }, []);

  useEffect(() => {
    if (!meta) return;
    let live = true;
    load(dayIdx).then(([d, s]) => {
      if (!live) return;
      setDay(d);
      setStates(s);
      if (lastShown.current >= 0 && dayIdx === lastShown.current + 1 && d.toasts.length && !baseline) {
        const id = Date.now();
        setToasts((t) => [...t.slice(-2), ...d.toasts.map((x, k) => ({ id: id + k, ...x }))]);
        setTimeout(() => setToasts((t) => t.filter((x) => x.id < id)), 3200);
      }
      lastShown.current = dayIdx;
    }).catch((e) => setErr(String(e)));
    for (let k = 1; k <= 3; k++) if (dayIdx + k < nDays) load(dayIdx + k);
    return () => { live = false; };
  }, [dayIdx, meta, load, nDays, baseline]);

  useEffect(() => {
    if (!meta || !costs) return;
    const t = setTimeout(() => api.timeline(costs).then(setTimeline).catch(() => undefined), 120);
    return () => clearTimeout(t);
  }, [meta, costs]);
  useEffect(() => {
    if (!meta || !costs) return;
    const t = setTimeout(() => api.results(dayIdx, costs).then(setResults).catch(() => undefined), playing ? 0 : 60);
    return () => clearTimeout(t);
  }, [meta, costs, dayIdx, playing]);
  useEffect(() => {
    if (!meta) return;
    api.guardrails(dayIdx).then(setGuard).catch(() => undefined);
  }, [meta, dayIdx]);
  useEffect(() => {
    if (!selId) { setDrive(null); return; }
    api.drive(selId, dayIdx).then(setDrive).catch(() => { setDrive(null); });
  }, [selId, dayIdx]);

  // playback
  useEffect(() => {
    if (!playing) return;
    if (dayIdx >= nDays - 1) { setPlaying(false); return; }
    const t = setTimeout(() => setDayIdx((i) => Math.min(nDays - 1, i + 1)), 1000 / speed);
    return () => clearTimeout(t);
  }, [playing, dayIdx, speed, nDays]);

  // keep the URL shareable: ?view=&day=&drive=&baseline=
  useEffect(() => {
    const p = new URLSearchParams();
    p.set("view", view);
    p.set("day", String(dayIdx));
    if (selId) p.set("drive", selId);
    if (baseline) p.set("baseline", "1");
    window.history.replaceState(null, "", `?${p.toString()}`);
  }, [view, dayIdx, selId, baseline]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === "INPUT") return;
      if (e.key === " ") { e.preventDefault(); setPlaying((p) => !p); }
      if (e.key === "ArrowRight") setDayIdx((i) => Math.min(nDays - 1, i + 1));
      if (e.key === "ArrowLeft") setDayIdx((i) => Math.max(0, i - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [nDays]);

  const tour: Tour[] = meta?.tour ?? [];
  const tourDay = tour.map((m) => meta!.dates.indexOf(m.date));
  const caption = useMemo(() => {
    if (!meta) return null;
    const iso = meta.dates[dayIdx];
    if (moment !== null && tourDay[moment] === dayIdx && tour[moment]?.text) return { ...tour[moment], next: false };
    const daysBetween = (a: string, b: string) => (Date.parse(a) - Date.parse(b)) / 864e5;
    const cur = tour.filter((m) => m.text && m.date <= iso && daysBetween(iso, m.date) < LINGER_DAYS);
    if (cur.length) return { ...cur[cur.length - 1], next: false };
    const up = tour.find((m) => m.date > iso);
    if (up) return { date: up.date, title: `Next: ${up.title}`, text: `${fmtDate(up.date)} · press Next moment to play on to it`, next: true };
    return { date: iso, title: "The quarter in review", text: "Every outcome of the replay is in.", next: true };
  }, [meta, dayIdx, moment, tour, tourDay]);

  const nextMoment = () => {
    const later = tour.map((_, k) => k).filter((k) => tourDay[k] > dayIdx || (tourDay[k] === dayIdx && moment !== null && k > moment));
    if (!later.length) { setDayIdx(0); setMoment(0); setPlaying(false); return; }
    setMoment(later[0]); setDayIdx(tourDay[later[0]]); setPlaying(false);
  };
  const prevMoment = () => {
    const earlier = tour.map((_, k) => k).filter((k) => tourDay[k] < dayIdx || (tourDay[k] === dayIdx && moment !== null && k < moment));
    const k = earlier.length ? earlier[earlier.length - 1] : 0;
    setMoment(k); setDayIdx(Math.max(0, tourDay[k] ?? 0)); setPlaying(false);
  };

  const pickIdx = (idx: number) => {
    if (!topo || idx < 0) return;
    setSelId(topo.drive_id[idx]);
    setDrawer(true);
  };
  const pickId = (id: string) => { setSelId(id); setDrawer(true); };

  if (err) return <div className="fatal">Could not load the replay: {err}</div>;
  if (!meta || !topo || !costs) return <div className="loading"><div className="spinner" />Loading the recorded replay…</div>;

  const k = day?.kpis ?? {};
  const prev = day?.prev_kpis ?? null;
  const unpl = day?.unplanned ?? 0;
  const delta = (key: string) => (prev ? n(k[key]) - n(prev[key]) : n(k[key]));
  const savings = timeline?.savings[dayIdx] ?? 0;
  const reactiveCost = timeline?.reactive[dayIdx] ?? 0;

  const kpiCards = baseline
    ? [
        { l: "Failures prevented", v: "0", c: "#0aac23" },
        { l: "Unplanned failures", v: n(k.failures).toLocaleString(), c: "#dc3c3d", d: delta("failures") },
        { l: "Cost so far", v: money(reactiveCost), c: "#e76624" },
        { l: "Failures caught early", v: "0%", c: "#338ced" },
        { l: "Average warning", v: "—", c: "#338ced" },
        { l: "Human approvals", v: "0", c: "#9887ef" },
      ]
    : [
        { l: "Failures prevented", v: n(k.prevented).toLocaleString(), c: "#0aac23", d: delta("prevented") },
        { l: "Unplanned failures", v: unpl.toLocaleString(), c: "#dc3c3d", d: prev ? unpl - (n(prev.surprise) + n(prev.warned_failure) + n(prev.late_failure)) : unpl },
        { l: "Net savings vs reactive", v: money(savings), c: savings >= 0 ? "#0aac23" : "#f18a59" },
        { l: "Failures caught early", v: n(k.failures) ? `${((100 * n(k.prevented)) / n(k.failures)).toFixed(0)}%` : "—", c: "#338ced" },
        { l: "Average warning", v: k.avg_lead_days == null ? "—" : `${n(k.avg_lead_days).toFixed(1)} days`, c: "#338ced" },
        { l: "Human approvals", v: n(k.reviews_approved).toLocaleString(), c: "#9887ef", s: n(k.reviews_pending) ? `${k.reviews_pending} waiting` : undefined },
      ];

  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <div className="logo">◆</div>
          <div>
            <div className="title">Self-healing storage <span className="muted">· {meta.title}</span></div>
            <div className="subtitle">
              {meta.sample
                ? `${meta.n_drives.toLocaleString()} made-up drives from the repo's test fixture · same engine, same code paths as the real replay`
                : `${meta.n_drives.toLocaleString()} drives · every failure real · every action the agent's own decision`}
            </div>
          </div>
          {meta.sample && <span className="sample" title={`scorer ${meta.scorer}, ${meta.n_drives} drives: the unit-test fixture, not the real Q3 recording`}>SAMPLE DATA</span>}
        </div>
        <nav className="tabs">
          {(["fleet", "pipeline", "results"] as View[]).map((v) => (
            <button key={v} className={view === v ? "on" : ""} onClick={() => setView(v)}>
              {v === "fleet" ? "Fleet" : v === "pipeline" ? "Pipeline" : "Results"}
            </button>
          ))}
        </nav>
        <div className="clock">
          <div className="clock-d">{fmtDate(meta.dates[dayIdx], { weekday: "short", month: "short", day: "numeric", year: "numeric" })}</div>
          <div className="muted small">day {dayIdx + 1} of {nDays}</div>
        </div>
      </header>

      <section className="controls">
        <button className="primary play" onClick={() => { if (dayIdx >= nDays - 1) setDayIdx(0); setPlaying((p) => !p); }}>
          {playing ? "❚❚ Pause" : "▶ Play"}
        </button>
        <button onClick={() => setDayIdx((i) => Math.max(0, i - 1))} title="Previous day (←)">◀ Day</button>
        <button onClick={() => setDayIdx((i) => Math.min(nDays - 1, i + 1))} title="Next day (→)">Day ▶</button>
        <button onClick={prevMoment} title="Previous story moment">⏮ Moment</button>
        <button onClick={nextMoment} title="Next story moment">Moment ⏭</button>
        <div className="speed">
          {SPEEDS.map((s) => <button key={s} className={speed === s ? "on" : ""} onClick={() => setSpeed(s)}>{s}×</button>)}
        </div>
        <div className="scrub">
          <input type="range" min={0} max={nDays - 1} value={dayIdx} onChange={(e) => { setDayIdx(Number(e.target.value)); setPlaying(false); }} />
          <div className="ticks">
            {tour.map((m, i) => (
              <span key={i} className="tick" style={{ left: `${(100 * Math.max(0, tourDay[i])) / Math.max(1, nDays - 1)}%` }} title={`${fmtDate(m.date)}: ${m.title}`} onClick={() => { setMoment(i); setDayIdx(tourDay[i]); setPlaying(false); }} />
            ))}
          </div>
          <div className="scrub-l"><span>{fmtDate(meta.dates[0])}</span><span>{fmtDate(meta.dates[nDays - 1])}</span></div>
        </div>
        <label className="toggle" title="Show the same fleet and the same failures with no prediction: every failure is replaced after it happens">
          <input type="checkbox" checked={baseline} onChange={(e) => setBaseline(e.target.checked)} />
          <span className="sw" /> Replace on failure (no prediction)
        </label>
      </section>

      {caption && (
        <div className={`story ${caption.next ? "next" : ""}`} key={caption.title + caption.date}>
          <b>{caption.title}</b> <span>{caption.text}</span>
        </div>
      )}

      <section className={`kpis ${baseline ? "baseline" : ""}`}>
        {kpiCards.map((c) => (
          <div className="kpi" key={c.l}>
            <div className="kpi-v" style={{ color: c.c }}>{c.v}</div>
            <div className="kpi-l">{c.l}</div>
            {"d" in c && c.d ? <div className="kpi-d">+{c.d} today</div> : null}
            {"s" in c && c.s ? <div className="kpi-d muted">{c.s}</div> : null}
          </div>
        ))}
      </section>

      <main className={`main view-${view} ${drawer && drive ? "with-drawer" : ""}`}>
        <div className="content">
          {view === "fleet" && (
            <div className="fleet-grid">
              <div className="panel map-panel">
                <FleetMap meta={meta} topo={topo} states={states} day={day} baseline={baseline} selected={drive ? drive.drive.drive_idx : null} onSelect={pickIdx} maxHeight={460} focusMaxHeight={760} />
                <div className="legend">
                  {(baseline ? [{ label: "Serving", color: meta.state_colors.healthy }, { label: "Failed (unplanned)", color: meta.state_colors.surprise }] : meta.legend).map((l) => (
                    <span className="chip" key={l.label}><span className="dot" style={{ background: l.color }} />{l.label}</span>
                  ))}
                  {!baseline && <span className="chip"><span className="dot glow" />Risk rising, not yet acted on</span>}
                  {!baseline && <span className="chip"><span className="ring" />Event today</span>}
                </div>
              </div>
              <div className="panel feed-panel">
                <Feed day={day} onPick={pickIdx} baseline={baseline} />
              </div>
            </div>
          )}
          {view === "pipeline" && (
            <PipelineView meta={meta} day={day} model={model} guard={guard} results={results} drive={drive} playing={playing}
              onPickDrive={pickId} onClearDrive={() => { setSelId(null); setDrawer(false); }} />
          )}
          {view === "results" && (
            <ResultsView meta={meta} results={results} timeline={timeline} dayIdx={dayIdx} baseline={baseline} costs={costs} setCosts={setCosts} />
          )}
        </div>
        {drawer && drive && (
          <DriveDrawer meta={meta} d={drive} onClose={() => { setDrawer(false); setSelId(null); }} onTrace={() => setView("pipeline")} />
        )}
      </main>

      <footer className="foot-note">
        {meta.sample && <b className="sample-note">SAMPLE DATA: this is the repo's unit-test recording ({meta.n_drives} made-up drives, {nDays} days), not the real Q3 replay. None of these numbers are results. </b>}
        {!meta.sample && <>Replay of real Backblaze drive telemetry, {fmtDate(meta.dates[0])} – {fmtDate(meta.dates[nDays - 1], { month: "short", day: "numeric", year: "numeric" })}, scored day by day by the frozen model ({meta.scorer}). Failures land on their real dates; the agent's actions are simulated; datacenter, vault and pod are Backblaze's own layout; costs are illustrative assumptions (configs/demo.yaml). </>}Every figure is computed by the replay engine's own code (src/dashboards/demo/components.py, src/simulator/replay.py) from the recording in <code>{meta.bundle_dir}</code>{meta.git_sha ? ` (recorded at ${meta.git_sha.slice(0, 7)})` : ""}.
      </footer>

      <div className="toasts">
        {toasts.map((t) => <div className="toast" key={t.id}>{t.icon} {t.text}</div>)}
      </div>
    </div>
  );
}
