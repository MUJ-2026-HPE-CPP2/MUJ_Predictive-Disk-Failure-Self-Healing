import type { Day } from "../types";

export default function Feed({ day, onPick, baseline }: { day: Day | null; onPick: (idx: number) => void; baseline: boolean }) {
  if (!day) return null;
  const items = baseline
    ? day.feed.filter((f) => ["prevented", "surprise", "warned_failure", "late_failure"].includes(f.kind)).map((f) => ({
        ...f, icon: "⚠️", headline: "Unplanned failure", color: "#dc3c3d", detail: "no prediction: the drive is replaced after it fails",
      }))
    : day.feed;
  return (
    <div className="feed">
      <div className="panel-h">
        <span>What happened on {new Date(day.date + "T00:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" })}</span>
        <span className="muted">{items.length} event{items.length === 1 ? "" : "s"}</span>
      </div>
      <div className="feed-list">
        {!baseline && day.warns > 0 && (
          <div className="card warn">
            <div className="hd"><span>👁️ <b>{day.warns.toLocaleString()} drive{day.warns === 1 ? "" : "s"} put on watch</b></span></div>
            <div className="meta">Risk is up but below the action line: watched, not touched.</div>
          </div>
        )}
        {items.map((it, k) => (
          <button className="card" key={`${it.kind}-${it.drive}-${k}`} style={{ borderLeftColor: it.color, animationDelay: `${Math.min(k, 12) * 40}ms` }} onClick={() => onPick(it.drive_idx)}>
            <div className="hd">
              <span>{it.icon} <b>{it.headline}</b> <code>{it.drive}</code></span>
              {it.rules && <span className="rule">{it.rules}</span>}
            </div>
            <div className="meta">{it.meta}</div>
            {it.detail && <div className="detail">{it.detail}</div>}
          </button>
        ))}
        {items.length === 0 && (baseline || day.warns === 0) && <div className="meta empty">Nothing happened today.</div>}
      </div>
    </div>
  );
}
