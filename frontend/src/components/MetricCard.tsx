import type { ReactNode } from "react";

interface MetricCardProps {
  label: string;
  value: string | number;
  hint?: string;
  icon?: ReactNode;
  accent?: "default" | "hpe" | "warning" | "critical";
}

export function MetricCard({ label, value, hint, icon, accent = "default" }: MetricCardProps) {
  const borderColor =
    accent === "hpe"
      ? "var(--hpe-green-border)"
      : accent === "warning"
        ? "rgba(210, 142, 5, 0.4)"
        : accent === "critical"
          ? "rgba(220, 60, 61, 0.45)"
          : undefined;

  return (
    <div className="metric-card" style={borderColor ? { borderColor } : undefined}>
      <div className="metric-label">
        <span>{label}</span>
        {icon}
      </div>
      <div className="metric-value mono">{value}</div>
      {hint ? <div className="metric-hint">{hint}</div> : null}
    </div>
  );
}
