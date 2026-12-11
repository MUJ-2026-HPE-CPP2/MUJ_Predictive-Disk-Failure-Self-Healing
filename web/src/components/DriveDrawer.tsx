import type { DriveDetail, Meta } from "../types";
import { LineChart } from "./charts";

export default function DriveDrawer({ meta, d, onClose, onTrace }: { meta: Meta; d: DriveDetail | null; onClose: () => void; onTrace: () => void }) {
  if (!d) return null;
  const series = d.series;
  const dates = series.map((s) => String(s.date));
  const scores = series.map((s) => Number(s.p_fail ?? 0));
  const upto = Math.max(0, dates.findIndex((x) => x > d.date) === -1 ? dates.length - 1 : dates.findIndex((x) => x > d.date) - 1);
  return (
    <aside className="drawer">
      <div className="drawer-h">
        <div>
          <div className="muted small">Drive</div>
          <div className="drawer-id"><span className="dot" style={{ background: meta.state_colors[d.state] }} />{d.drive.drive_id}</div>
        </div>
        <button className="x" onClick={onClose}>✕</button>
      </div>
      <div className="drawer-b">
        <table className="kv">
          <tbody>
            <tr><td>Model</td><td>{d.drive.drive_model ?? "—"}{d.drive.capacity_gb ? ` · ${(d.drive.capacity_gb / 1000).toFixed(0)} TB` : ""}</td></tr>
            <tr><td>Where</td><td>{d.drive.datacenter} · vault {d.drive.vault} · pod {d.drive.pod} · slot {d.drive.slot}</td></tr>
            <tr><td>State on {d.date}</td><td>{d.state_label}</td></tr>
            <tr><td>Risk score</td><td>{d.score != null ? `${d.score.toFixed(3)} · ${d.level}` : "below the watch line"}</td></tr>
          </tbody>
        </table>
        <button className="primary wide" onClick={onTrace}>Trace through the pipeline →</button>
        {series.length > 1 && (
          <>
            <h4>Risk score, day by day <span className="muted">(spotlight drive)</span></h4>
            <LineChart dates={dates} upto={upto} height={140} fmt={(v) => v.toFixed(2)} series={[{ name: "risk", color: "#ffc94d", values: scores }]} />
          </>
        )}
        <h4>History up to {d.date}</h4>
        <div className="hist">
          {d.history.length === 0 && <div className="muted small">No events for this drive yet.</div>}
          {d.history.map((h, k) => {
            const st = meta.event_style[h.kind];
            return (
              <div className="hrow" key={k} style={{ borderLeftColor: st?.color }}>
                <span className="hd">{h.date.slice(5)}</span>
                <span>{st?.icon} <b>{st?.headline ?? h.kind}</b>{h.p_fail != null ? ` · risk ${h.p_fail.toFixed(3)}` : ""}{h.lead_days != null && h.kind === "prevented" ? ` · ${h.lead_days} days of warning` : ""}</span>
                {h.detail && <span className="muted small">{h.detail}</span>}
              </div>
            );
          })}
        </div>
      </div>
    </aside>
  );
}
