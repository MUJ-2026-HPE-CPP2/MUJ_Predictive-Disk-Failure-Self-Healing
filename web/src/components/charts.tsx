import { money } from "../api";

type Series = { name: string; color: string; values: number[]; dashed?: boolean };

export function LineChart({
  dates, series, upto, height = 180, fmt = money, zero = true,
}: { dates: string[]; series: Series[]; upto: number; height?: number; fmt?: (v: number) => string; zero?: boolean }) {
  const W = 560, H = height, L = 56, R = 12, T = 12, B = 24;
  const all = series.flatMap((s) => s.values);
  let lo = Math.min(...all, zero ? 0 : Infinity), hi = Math.max(...all, 1);
  if (lo === hi) hi = lo + 1;
  const pad = (hi - lo) * 0.08; hi += pad; if (lo < 0) lo -= pad;
  const n = Math.max(1, dates.length - 1);
  const X = (i: number) => L + ((W - L - R) * i) / n;
  const Y = (v: number) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const ticks = [lo, (lo + hi) / 2, hi];
  const lab = (i: number) => dates[i]?.slice(5).replace("-", "/");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" preserveAspectRatio="none">
      {ticks.map((t, k) => (
        <g key={k}>
          <line x1={L} x2={W - R} y1={Y(t)} y2={Y(t)} stroke="#222b3a" />
          <text x={L - 6} y={Y(t) + 4} textAnchor="end" className="ax">{fmt(t)}</text>
        </g>
      ))}
      {lo < 0 && <line x1={L} x2={W - R} y1={Y(0)} y2={Y(0)} stroke="#3a4558" strokeDasharray="3 3" />}
      {[0, Math.floor(n / 2), n].map((i) => (
        <text key={i} x={X(i)} y={H - 6} textAnchor={i === 0 ? "start" : i === n ? "end" : "middle"} className="ax">{lab(i)}</text>
      ))}
      {series.map((s) => {
        const pts = s.values.slice(0, upto + 1).map((v, i) => `${X(i)},${Y(v)}`).join(" ");
        const ghost = s.values.map((v, i) => `${X(i)},${Y(v)}`).join(" ");
        return (
          <g key={s.name}>
            <polyline points={ghost} fill="none" stroke={s.color} strokeOpacity={0.15} strokeWidth={1.5} strokeDasharray={s.dashed ? "4 3" : undefined} />
            <polyline points={pts} fill="none" stroke={s.color} strokeWidth={2.2} strokeDasharray={s.dashed ? "5 3" : undefined} />
            {upto < s.values.length && <circle cx={X(upto)} cy={Y(s.values[upto])} r={3.5} fill={s.color} />}
          </g>
        );
      })}
      <line x1={X(upto)} x2={X(upto)} y1={T} y2={H - B} stroke="#5b6573" strokeDasharray="2 3" />
    </svg>
  );
}

export function Donut({ parts, size = 150 }: { parts: { label: string; value: number; color: string }[]; size?: number }) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  const r = size / 2 - 8, cx = size / 2, cy = size / 2, w = 18;
  let acc = 0;
  const arcs = total
    ? parts.filter((p) => p.value > 0).map((p) => {
        const a0 = (acc / total) * Math.PI * 2 - Math.PI / 2;
        acc += p.value;
        const a1 = (acc / total) * Math.PI * 2 - Math.PI / 2;
        const large = a1 - a0 > Math.PI ? 1 : 0;
        const full = p.value === total;
        const d = full
          ? `M ${cx} ${cy - r} A ${r} ${r} 0 1 1 ${cx - 0.01} ${cy - r}`
          : `M ${cx + r * Math.cos(a0)} ${cy + r * Math.sin(a0)} A ${r} ${r} 0 ${large} 1 ${cx + r * Math.cos(a1)} ${cy + r * Math.sin(a1)}`;
        return <path key={p.label} d={d} stroke={p.color} strokeWidth={w} fill="none" className="arc"><title>{`${p.label}: ${p.value}`}</title></path>;
      })
    : [<circle key="e" cx={cx} cy={cy} r={r} stroke="#222b3a" strokeWidth={w} fill="none" />];
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
      {arcs}
      <text x={cx} y={cy - 2} textAnchor="middle" className="donut-n">{total.toLocaleString()}</text>
      <text x={cx} y={cy + 15} textAnchor="middle" className="donut-l">failures</text>
    </svg>
  );
}

export function Bars({ items }: { items: { label: string; value: number; color: string }[] }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div className="bars">
      {items.map((i) => (
        <div className="bar-row" key={i.label}>
          <span className="bar-l">{i.label}</span>
          <span className="bar-t"><span style={{ width: `${(100 * i.value) / max}%`, background: i.color }} /></span>
          <span className="bar-v">{i.value.toLocaleString()}</span>
        </div>
      ))}
    </div>
  );
}
