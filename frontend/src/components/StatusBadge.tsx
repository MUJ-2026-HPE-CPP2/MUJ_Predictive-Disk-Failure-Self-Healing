import type { ActionStatus, ActionTier, DriveState, GuardrailSeverity, ResumeState } from "../types/console";

type BadgeTone =
  | "good"
  | "hpe"
  | "protected"
  | "watch"
  | "review"
  | "serious"
  | "critical"
  | "muted";

interface BadgeProps {
  tone: BadgeTone;
  label: string;
}

export function StatusBadge({ tone, label }: BadgeProps) {
  return <span className={`badge badge-${tone}`}>{label}</span>;
}

export function tierBadge(tier: ActionTier | string) {
  const map: Record<string, { tone: BadgeTone; label: string }> = {
    monitor: { tone: "muted", label: "Monitor" },
    warn: { tone: "watch", label: "Warn" },
    cordon: { tone: "protected", label: "Cordon" },
    migrate: { tone: "protected", label: "Migrate" },
    drain: { tone: "critical", label: "Drain" },
    human_review: { tone: "review", label: "Human Review" },
  };
  const cfg = map[tier] ?? { tone: "muted" as BadgeTone, label: String(tier) };
  return <StatusBadge tone={cfg.tone} label={cfg.label} />;
}

export function driveStateBadge(state: DriveState | string) {
  const map: Record<string, { tone: BadgeTone; label: string }> = {
    HEALTHY: { tone: "good", label: "Healthy" },
    DEGRADED: { tone: "watch", label: "Degraded" },
    PREDICTED_FAILURE: { tone: "serious", label: "Predicted Failure" },
    CORDONED: { tone: "protected", label: "Cordoned" },
    MIGRATED: { tone: "protected", label: "Migrated" },
    DRAINED: { tone: "protected", label: "Drained" },
    REPLACED: { tone: "hpe", label: "Replaced" },
    RECOVERED: { tone: "good", label: "Recovered" },
    FAILED: { tone: "critical", label: "Failed" },
  };
  const cfg = map[state] ?? { tone: "muted" as BadgeTone, label: String(state) };
  return <StatusBadge tone={cfg.tone} label={cfg.label} />;
}

export function actionStatusBadge(status: ActionStatus | string) {
  const map: Record<string, { tone: BadgeTone; label: string }> = {
    pending: { tone: "review", label: "Pending Review" },
    approved: { tone: "good", label: "Approved" },
    rejected: { tone: "critical", label: "Rejected" },
    expired: { tone: "watch", label: "SLA Expired" },
  };
  const cfg = map[status] ?? { tone: "muted" as BadgeTone, label: String(status) };
  return <StatusBadge tone={cfg.tone} label={cfg.label} />;
}

export function resumeStateBadge(resumeState: ResumeState | string) {
  const map: Record<string, { tone: BadgeTone; label: string }> = {
    none: { tone: "muted", label: "Not Started" },
    pending_resume: { tone: "watch", label: "Pending Resume" },
    resumed: { tone: "hpe", label: "Resumed" },
    failed: { tone: "critical", label: "Resume Failed" },
  };
  const cfg = map[resumeState] ?? { tone: "muted" as BadgeTone, label: String(resumeState) };
  return <StatusBadge tone={cfg.tone} label={cfg.label} />;
}

export function severityBadge(severity: GuardrailSeverity | string) {
  if (severity === "hard") {
    return <StatusBadge tone="critical" label="HARD" />;
  }
  if (severity === "soft") {
    return <StatusBadge tone="watch" label="SOFT" />;
  }
  return <StatusBadge tone="good" label="NONE" />;
}
