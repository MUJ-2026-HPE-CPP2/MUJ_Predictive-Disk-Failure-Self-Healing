import { useState } from "react";
import { DEMO_ACTIONS, DEMO_DECISIONS, DEMO_DRIVES, DEMO_METADATA } from "../fixtures/demoData";
import { StatusBadge } from "./StatusBadge";

interface WorkflowStage {
  id: string;
  step: string;
  name: string;
  summary: string;
  detail: string;
  moduleRef: string;
  metric: string;
}

interface MapekWorkflowProps {
  mode: "live_api" | "demo_fixture";
  driveCount?: number;
  flaggedCount?: number;
  pendingCount?: number;
  executedCount?: number;
  warnThreshold?: number;
}

export function MapekWorkflow({
  mode,
  driveCount,
  flaggedCount,
  pendingCount,
  executedCount,
  warnThreshold = DEMO_METADATA.actionThresholds.warn,
}: MapekWorkflowProps) {
  const resolvedDriveCount = driveCount ?? (mode === "demo_fixture" ? DEMO_DRIVES.length : 0);
  const resolvedFlagged =
    flaggedCount ??
    (mode === "demo_fixture"
      ? DEMO_DRIVES.filter((d) => d.p_fail >= warnThreshold).length
      : 0);
  const resolvedPending =
    pendingCount ??
    (mode === "demo_fixture" ? DEMO_ACTIONS.filter((a) => a.status === "pending").length : 0);
  const resolvedExecuted =
    executedCount ??
    (mode === "demo_fixture" ? DEMO_DECISIONS.filter((d) => d.execution_result?.success).length : 0);

  const stages: WorkflowStage[] = [
    {
      id: "monitor",
      step: "01 · MONITOR",
      name: "Fleet Telemetry",
      summary: `${resolvedDriveCount} reported drives`,
      detail:
        "Ingests fleet snapshot (`fleet_state_provider`) into lean LangGraph AgentState references.",
      moduleRef: "src/agent/nodes.py :: make_monitor_node",
      metric: mode === "demo_fixture" ? "Demo fixture" : "GET /api/v1/fleet/state",
    },
    {
      id: "analyze",
      step: "02 · ANALYZE",
      name: "Failure Scoring",
      summary: `${resolvedFlagged} above watch`,
      detail:
        "Evaluates 30-day failure probability (p_fail), feature confidence, and telemetry maturity.",
      moduleRef: "src/agent/nodes.py :: make_analyze_node",
      metric: `Watch ref ${warnThreshold.toFixed(2)}`,
    },
    {
      id: "plan",
      step: "03 · PLAN",
      name: "Tier & Hysteresis",
      summary: "Graduated action tier",
      detail:
        "Maps p_fail + feature confidence to monitor / warn / cordon / migrate / drain with hysteresis and cooldown.",
      moduleRef: "src/agent/nodes.py :: make_plan_node",
      metric: "Trained thresholds",
    },
    {
      id: "guardrails",
      step: "04 · GUARDRAILS",
      name: "11 Safety Rules",
      summary: `${resolvedPending} pending review`,
      detail:
        "Evaluates hard pre-action rules (quorum, last healthy node, max concurrent drains, confidence, freshness) and soft rules.",
      moduleRef: "src/guardrails/rules.py",
      metric: "configs/guardrails.yaml",
    },
    {
      id: "human_review",
      step: "05 · HITL / EXEC",
      name: "Review or Execute",
      summary: `${resolvedExecuted} executed`,
      detail:
        "Blocked or uncertain actions pause via LangGraph interrupt() for human approval; safe actions execute.",
      moduleRef: "src/agent/nodes.py :: make_human_review_node",
      metric: "POST /actions/{id}/approve|reject",
    },
    {
      id: "validate",
      step: "06 · VALIDATE",
      name: "Reliability Audit",
      summary: "Trust & veto check",
      detail:
        "Verifies post-action data integrity, service continuity, and quorum, then writes provisional trust score to SQLite.",
      moduleRef: "src/reliability/audit.py",
      metric: "GET /api/v1/audit/decisions",
    },
  ];

  const [selectedId, setSelectedId] = useState<string>("guardrails");
  const selected = stages.find((s) => s.id === selectedId) ?? stages[0];

  return (
    <div>
      <div className="mapek-flow" role="tablist" aria-label="MAPE-K Pipeline Stages">
        {stages.map((stage) => (
          <button
            key={stage.id}
            type="button"
            role="tab"
            aria-selected={stage.id === selected.id}
            className={`mapek-stage ${stage.id === selected.id ? "selected" : ""}`}
            onClick={() => setSelectedId(stage.id)}
          >
            <div className="mapek-step-num">{stage.step}</div>
            <div className="mapek-stage-name">{stage.name}</div>
            <div className="mapek-stage-meta">{stage.summary}</div>
          </button>
        ))}
      </div>

      <div className="mapek-detail-box">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
            <strong style={{ fontSize: 13.5 }}>{selected.name}</strong>
            <StatusBadge tone="hpe" label={selected.metric} />
          </div>
          <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>{selected.detail}</div>
        </div>
        <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
          {selected.moduleRef}
        </div>
      </div>
    </div>
  );
}
