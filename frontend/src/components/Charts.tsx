import type { DriveTelemetryPoint, TrustTrendPoint } from "../types/console";

export function RiskDistributionChart({ drives }: { drives: Array<{ p_fail: number }> }) {
  if (drives.length === 0) {
    return (
      <div style={{ color: "var(--text-secondary)", fontSize: 12.5 }}>
        No scored drives available in the current snapshot.
      </div>
    );
  }

  const buckets = [
    { label: "Drain (>=0.935)", count: drives.filter((d) => d.p_fail >= 0.935).length, color: "#dc3c3d" },
    { label: "Migrate (0.857–0.934)", count: drives.filter((d) => d.p_fail >= 0.857 && d.p_fail < 0.935).length, color: "#f18a59" },
    { label: "Cordon (0.734–0.856)", count: drives.filter((d) => d.p_fail >= 0.734 && d.p_fail < 0.857).length, color: "#338ced" },
    { label: "Warn (0.530–0.733)", count: drives.filter((d) => d.p_fail >= 0.53 && d.p_fail < 0.734).length, color: "#d28e05" },
    { label: "Monitor (<0.530)", count: drives.filter((d) => d.p_fail < 0.53).length, color: "#01a982" },
  ];
  const maxCount = Math.max(1, ...buckets.map((b) => b.count));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {buckets.map((b) => (
        <div key={b.label} style={{ display: "grid", gridTemplateColumns: "155px 1fr 34px", alignItems: "center", gap: 10 }}>
          <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>{b.label}</span>
          <div style={{ height: 10, borderRadius: 5, background: "var(--bg-surface)", border: "1px solid var(--border-subtle)", overflow: "hidden" }}>
            <div
              style={{
                width: `${(b.count / maxCount) * 100}%`,
                height: "100%",
                background: b.color,
                borderRadius: 4,
              }}
            />
          </div>
          <span className="mono" style={{ fontSize: 12, textAlign: "right" }}>
            {b.count}
          </span>
        </div>
      ))}
    </div>
  );
}

export function TrustTrendChart({ points }: { points: TrustTrendPoint[] }) {
  if (points.length === 0) {
    return (
      <div style={{ color: "var(--text-secondary)", fontSize: 12.5 }}>
        No trust score history recorded yet.
      </div>
    );
  }

  const width = 560;
  const height = 180;
  const padX = 36;
  const padY = 20;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;

  const toX = (idx: number) =>
    points.length === 1 ? padX + innerW / 2 : padX + (idx / (points.length - 1)) * innerW;
  const toY = (val: number) => padY + (1 - Math.max(0, Math.min(1, val))) * innerH;

  const provLine = points.map((p, i) => `${toX(i)},${toY(p.trust_score_provisional)}`).join(" ");
  const finalPoints = points
    .map((p, i) => ({ x: toX(i), val: p.trust_score_final }))
    .filter((item): item is { x: number; val: number } => item.val !== null && item.val !== undefined);

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", height: 185, display: "block" }}>
        {[0, 0.5, 1].map((tick) => {
          const y = toY(tick);
          return (
            <g key={tick}>
              <line x1={padX} y1={y} x2={width - padX} y2={y} stroke="#252e3a" strokeDasharray="3 3" />
              <text x={4} y={y + 4} fill="#6c7785" fontSize="10" fontFamily="monospace">
                {tick.toFixed(1)}
              </text>
            </g>
          );
        })}

        <polyline fill="none" stroke="#338ced" strokeWidth="2.2" points={provLine} />

        {finalPoints.length > 1 ? (
          <polyline
            fill="none"
            stroke="#01a982"
            strokeWidth="2.2"
            strokeDasharray="5 3"
            points={finalPoints.map((p) => `${p.x},${toY(p.val)}`).join(" ")}
          />
        ) : null}

        {points.map((p, i) => (
          <g key={`${p.action_id ?? "pt"}-${i}`}>
            <circle cx={toX(i)} cy={toY(p.trust_score_provisional)} r="4" fill="#338ced" />
            {p.trust_score_final !== null && p.trust_score_final !== undefined ? (
              <circle cx={toX(i)} cy={toY(p.trust_score_final)} r="4" fill="#01a982" />
            ) : null}
            <text
              x={toX(i)}
              y={height - 4}
              textAnchor="middle"
              fill="#9aa4af"
              fontSize="10"
              fontFamily="monospace"
            >
              {(p.action_id ?? `#${i + 1}`).slice(-4)}
            </text>
          </g>
        ))}
      </svg>

      <div style={{ display: "flex", gap: 16, fontSize: 12, color: "var(--text-secondary)", marginTop: 6 }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span style={{ width: 12, height: 2, background: "#338ced", display: "inline-block" }} />
          Provisional Trust
        </span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span style={{ width: 12, height: 2, background: "#01a982", display: "inline-block" }} />
          Final Resolved Trust
        </span>
      </div>
    </div>
  );
}

export function DriveTrajectoryChart({
  trajectory,
  thresholds,
}: {
  trajectory: DriveTelemetryPoint[];
  thresholds: { warn: number; cordon: number; migrate: number; drain: number };
}) {
  if (trajectory.length === 0) {
    return (
      <div style={{ color: "var(--text-secondary)", fontSize: 12.5 }}>
        No multi-day trajectory points available.
      </div>
    );
  }

  const width = 640;
  const height = 210;
  const padX = 40;
  const padY = 18;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2 - 14;

  const toX = (i: number) =>
    trajectory.length === 1 ? padX + innerW / 2 : padX + (i / (trajectory.length - 1)) * innerW;
  const toY = (v: number) => padY + (1 - Math.max(0, Math.min(1, v))) * innerH;

  const pFailPath = trajectory.map((pt, i) => `${toX(i)},${toY(pt.p_fail)}`).join(" ");
  const confPath = trajectory.map((pt, i) => `${toX(i)},${toY(pt.feature_confidence)}`).join(" ");

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", height: 215, display: "block" }}>
        {[
          { label: "drain", val: thresholds.drain, color: "#dc3c3d" },
          { label: "migrate", val: thresholds.migrate, color: "#f18a59" },
          { label: "cordon", val: thresholds.cordon, color: "#338ced" },
          { label: "warn", val: thresholds.warn, color: "#d28e05" },
        ].map((line) => (
          <g key={line.label}>
            <line
              x1={padX}
              y1={toY(line.val)}
              x2={width - padX}
              y2={toY(line.val)}
              stroke={line.color}
              strokeOpacity="0.45"
              strokeDasharray="4 4"
            />
            <text x={width - padX + 4} y={toY(line.val) + 3} fill={line.color} fontSize="9.5" fontFamily="monospace">
              {line.label}
            </text>
          </g>
        ))}

        {[0, 0.5, 1].map((tick) => (
          <text key={tick} x={6} y={toY(tick) + 3} fill="#6c7785" fontSize="10" fontFamily="monospace">
            {tick.toFixed(1)}
          </text>
        ))}

        <polyline fill="none" stroke="#01a982" strokeWidth="1.8" strokeDasharray="4 3" points={confPath} />
        <polyline fill="none" stroke="#f18a59" strokeWidth="2.5" points={pFailPath} />

        {trajectory.map((pt, i) => (
          <g key={pt.date}>
            <circle cx={toX(i)} cy={toY(pt.p_fail)} r="4" fill="#f18a59" />
            <circle cx={toX(i)} cy={toY(pt.feature_confidence)} r="3.2" fill="#01a982" />
            <text
              x={toX(i)}
              y={height - 4}
              textAnchor="middle"
              fill="#9aa4af"
              fontSize="10"
              fontFamily="monospace"
            >
              {pt.date.slice(5)}
            </text>
          </g>
        ))}
      </svg>

      <div style={{ display: "flex", gap: 18, fontSize: 12, color: "var(--text-secondary)", marginTop: 6 }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span style={{ width: 12, height: 2, background: "#f18a59", display: "inline-block" }} />
          p_fail (30-day risk)
        </span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span style={{ width: 12, height: 2, background: "#01a982", display: "inline-block" }} />
          Feature Confidence
        </span>
      </div>
    </div>
  );
}
