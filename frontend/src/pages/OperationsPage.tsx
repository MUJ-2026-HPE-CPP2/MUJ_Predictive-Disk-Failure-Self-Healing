import { AlertTriangle, CheckCircle2, HardDrive, Play, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { RiskDistributionChart } from "../components/Charts";
import { DataModeStatusBanner } from "../components/DataModeStatusBanner";
import { MapekWorkflow } from "../components/MapekWorkflow";
import { MetricCard } from "../components/MetricCard";
import { StateBanner } from "../components/StateBanner";
import { actionStatusBadge, driveStateBadge, StatusBadge, tierBadge } from "../components/StatusBadge";
import { useDataMode } from "../context/DataModeContext";
import {
  DEMO_ACTIONS,
  DEMO_DRIVES,
  DEMO_METADATA,
  DEMO_SITES,
} from "../fixtures/demoData";
import { ApiError } from "../services/api";

export function OperationsPage() {
  const { mode, liveSnapshot, apiReachable, cycleRunning, runAgentCycle, lastFetchedAt } =
    useDataMode();
  const [threadId, setThreadId] = useState("default-fleet");
  const [cycleNotice, setCycleNotice] = useState<{
    kind: "success" | "error";
    title: string;
    detail: string;
  } | null>(null);

  const handleRunCycle = async () => {
    setCycleNotice(null);
    try {
      const outcome = await runAgentCycle(threadId);
      setCycleNotice({
        kind: "success",
        title: `Cycle Completed (${outcome.status})`,
        detail:
          outcome.status === "pending_review"
            ? `Action ${outcome.action_id ?? ""} paused for human review (${outcome.cycle_duration_seconds.toFixed(2)}s). Inspect the Approvals queue.`
            : `MAPE-K cycle completed in ${outcome.cycle_duration_seconds.toFixed(2)}s and was recorded to the audit store.`,
      });
    } catch (err) {
      const detail =
        err instanceof ApiError
          ? `HTTP ${err.status}: ${err.detail}`
          : err instanceof Error
            ? err.message
            : "Cycle execution failed.";
      setCycleNotice({
        kind: "error",
        title: "Run Cycle Failed",
        detail,
      });
    }
  };

  if (mode === "demo_fixture") {
    const totalSiteDrives = DEMO_SITES.reduce((acc, dc) => acc + dc.total_drives, 0);
    const atRiskDrives = DEMO_DRIVES.filter(
      (d) => d.p_fail >= DEMO_METADATA.actionThresholds.warn
    );
    const pendingReviews = DEMO_ACTIONS.filter((a) => a.status === "pending");
    const failedDrives = DEMO_DRIVES.filter((d) => d.state === "FAILED").length;
    const topRiskDrives = [...DEMO_DRIVES].sort((a, b) => b.p_fail - a.p_fail).slice(0, 6);

    return (
      <>
        <DataModeStatusBanner />

        <section className="grid-4" aria-label="Fleet Health Summary (Demo)">
          <MetricCard
            label="Modeled Site Capacity (Demo)"
            value={totalSiteDrives.toLocaleString()}
            hint={`${DEMO_SITES.length} datacenters · ${DEMO_DRIVES.length} sample drives`}
            icon={<HardDrive size={16} color="#01a982" />}
            accent="hpe"
          />
          <MetricCard
            label="Drives Above Watch Line"
            value={atRiskDrives.length}
            hint={`p_fail >= ${DEMO_METADATA.actionThresholds.warn.toFixed(2)} (${failedDrives} failed)`}
            icon={<AlertTriangle size={16} color="#d28e05" />}
            accent="warning"
          />
          <MetricCard
            label="Pending Human Approvals"
            value={pendingReviews.length}
            hint={`${pendingReviews.filter((a) => a.is_critical).length} critical (1h SLA)`}
            icon={<ShieldAlert size={16} color="#9887ef" />}
            accent={pendingReviews.length > 0 ? "critical" : "default"}
          />
          <MetricCard
            label="Guardrail Drain Budget (Demo)"
            value={`${DEMO_METADATA.guardrailLimits.activeDrains} / ${DEMO_METADATA.guardrailLimits.maxConcurrentDrains}`}
            hint={`${DEMO_METADATA.guardrailLimits.actionsLastHour} / ${DEMO_METADATA.guardrailLimits.maxActionsPerHour} hourly actions`}
            icon={<CheckCircle2 size={16} color="#338ced" />}
          />
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">MAPE-K Autonomous Loop & Guardrail Pipeline</h2>
              <p className="panel-subtitle">Demo fixture counts across the 6 pipeline stages.</p>
            </div>
          </div>
          <MapekWorkflow mode="demo_fixture" />
        </section>

        <section className="grid-ops">
          <div className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Highest-Risk Sample Drives (Demo)</h2>
                <p className="panel-subtitle">Sorted by 30-day predicted failure probability.</p>
              </div>
              <Link to="/drive-logs" className="btn-link">
                View all Drive Logs →
              </Link>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Drive ID</th>
                    <th>Site / Node</th>
                    <th>State</th>
                    <th>p_fail</th>
                    <th>Tier</th>
                    <th>Confidence</th>
                  </tr>
                </thead>
                <tbody>
                  {topRiskDrives.map((drive) => (
                    <tr key={drive.drive_id}>
                      <td className="mono">
                        <Link
                          to={`/drives/${encodeURIComponent(drive.drive_id)}`}
                          className="btn-link"
                        >
                          {drive.drive_id}
                        </Link>
                      </td>
                      <td className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                        {drive.node_id}
                      </td>
                      <td>{driveStateBadge(drive.state)}</td>
                      <td className="mono">{drive.p_fail.toFixed(3)}</td>
                      <td>{tierBadge(drive.recommended_tier)}</td>
                      <td className="mono">{drive.feature_confidence.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Risk Tier Distribution (Demo)</h2>
                <p className="panel-subtitle">Reference cutoffs from chronological 30-day model.</p>
              </div>
            </div>
            <RiskDistributionChart drives={DEMO_DRIVES} />
          </div>
        </section>
      </>
    );
  }

  // Live API mode
  const liveDrives = liveSnapshot?.fleetState?.drives ?? liveSnapshot?.predictions ?? [];
  const pendingActions = liveSnapshot?.pendingActions ?? [];
  const decisions = liveSnapshot?.decisions ?? [];
  const violations = liveSnapshot?.guardrailViolations ?? [];
  const atRiskLive = liveDrives.filter(
    (d) => typeof d.p_fail === "number" && d.p_fail >= DEMO_METADATA.actionThresholds.warn
  );
  const executedLive = decisions.filter((d) => d.execution_result?.success).length;

  return (
    <>
      <DataModeStatusBanner />

      {cycleNotice ? (
        <StateBanner
          variant={cycleNotice.kind === "error" ? "error" : "demo"}
          title={cycleNotice.title}
          description={cycleNotice.detail}
          action={
            <button type="button" className="btn" onClick={() => setCycleNotice(null)}>
              Dismiss
            </button>
          }
        />
      ) : null}

      <section className="grid-4" aria-label="Live Backend Health Summary">
        <MetricCard
          label="Reported Fleet Drives"
          value={liveSnapshot?.fleetState ? liveDrives.length : "—"}
          hint={
            liveSnapshot?.fleetState
              ? `Snapshot ${liveSnapshot.fleetState.fleet_snapshot_id}`
              : liveSnapshot?.fleetNotReportedReason ?? "Awaiting first agent cycle"
          }
          icon={<HardDrive size={16} color="#01a982" />}
          accent="hpe"
        />
        <MetricCard
          label="Elevated Risk (>= 0.53)"
          value={liveDrives.length ? atRiskLive.length : "—"}
          hint="Drives above reference warn cutoff in latest cycle"
          icon={<AlertTriangle size={16} color="#d28e05" />}
          accent={atRiskLive.length > 0 ? "warning" : "default"}
        />
        <MetricCard
          label="Pending Human Approvals"
          value={pendingActions.length}
          hint={`${pendingActions.filter((a) => a.is_critical).length} critical (1h SLA)`}
          icon={<ShieldAlert size={16} color="#9887ef" />}
          accent={pendingActions.length > 0 ? "critical" : "default"}
        />
        <MetricCard
          label="Audited Decisions"
          value={decisions.length}
          hint={`${violations.length} guardrail violation event(s) logged`}
          icon={<CheckCircle2 size={16} color="#338ced" />}
        />
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Manual Agent Cycle Control (`POST /api/v1/agent/run-cycle`)</h2>
            <p className="panel-subtitle">
              Never triggered automatically. Click below to run one deliberate MAPE-K cycle on the
              backend orchestrator.
            </p>
          </div>

          <div className="toolbar-group">
            <input
              type="text"
              className="input mono"
              style={{ width: 170 }}
              value={threadId}
              onChange={(e) => setThreadId(e.target.value)}
              placeholder="thread_id"
              aria-label="LangGraph thread ID"
              disabled={!apiReachable || cycleRunning}
            />
            <button
              type="button"
              className="btn btn-primary"
              disabled={!apiReachable || cycleRunning}
              onClick={() => void handleRunCycle()}
            >
              <Play size={14} />
              {cycleRunning ? "Running Cycle..." : "Run Agent Cycle"}
            </button>
          </div>
        </div>

        <MapekWorkflow
          mode="live_api"
          driveCount={liveDrives.length}
          flaggedCount={atRiskLive.length}
          pendingCount={pendingActions.length}
          executedCount={executedLive}
        />
      </section>

      <section className="grid-ops">
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Latest Fleet Predictions (`/api/v1/fleet/state`)</h2>
              <p className="panel-subtitle">
                {lastFetchedAt
                  ? `Last synced ${lastFetchedAt.replace("T", " ").slice(0, 19)}Z`
                  : "Waiting for backend response"}
              </p>
            </div>
            <Link to="/drive-logs" className="btn-link">
              Open Drive Logs →
            </Link>
          </div>

          {!liveSnapshot?.fleetState ? (
            <StateBanner
              variant="empty"
              title="No fleet state reported yet"
              description={
                liveSnapshot?.fleetNotReportedReason ??
                "The FastAPI store holds no fleet state until an agent cycle runs. Use 'Run Agent Cycle' above when ready."
              }
            />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Drive ID</th>
                    <th>p_fail</th>
                    <th>Confidence</th>
                    <th>Maturity</th>
                    <th>Telemetry</th>
                    <th>State (if reported)</th>
                  </tr>
                </thead>
                <tbody>
                  {[...liveDrives]
                    .sort((a, b) => Number(b.p_fail ?? 0) - Number(a.p_fail ?? 0))
                    .map((d) => (
                      <tr key={d.drive_id}>
                        <td className="mono">
                          <Link
                            to={`/drives/${encodeURIComponent(d.drive_id)}`}
                            className="btn-link"
                          >
                            {d.drive_id}
                          </Link>
                        </td>
                        <td className="mono" style={{ fontWeight: 600 }}>
                          {typeof d.p_fail === "number" ? d.p_fail.toFixed(3) : "—"}
                        </td>
                        <td className="mono">
                          {typeof d.feature_confidence === "number"
                            ? d.feature_confidence.toFixed(2)
                            : "—"}
                        </td>
                        <td>
                          <StatusBadge
                            tone="muted"
                            label={String(d.feature_maturity ?? "UNKNOWN")}
                          />
                        </td>
                        <td>
                          {d.stale_telemetry ? (
                            <StatusBadge tone="watch" label="Stale" />
                          ) : (
                            <StatusBadge tone="hpe" label="Fresh" />
                          )}
                        </td>
                        <td>{d.state ? driveStateBadge(d.state) : <span style={{ color: "var(--text-muted)" }}>—</span>}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Risk Distribution (Live Cycle)</h2>
                <p className="panel-subtitle">Computed from `/api/v1/predictions/latest`.</p>
              </div>
            </div>
            <RiskDistributionChart drives={liveDrives} />
          </div>

          <div className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Pending Approvals Summary</h2>
                <p className="panel-subtitle">From `/api/v1/actions/pending`.</p>
              </div>
              <Link to="/approvals" className="btn-link">
                Review Queue →
              </Link>
            </div>
            {pendingActions.length === 0 ? (
              <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                No actions currently awaiting human review.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {pendingActions.slice(0, 4).map((a) => (
                  <div key={a.action_id} className="toolbar" style={{ fontSize: 12.5 }}>
                    <span className="mono">
                      {a.drive_id} · {a.proposed_action}
                    </span>
                    {actionStatusBadge(a.status)}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </section>
    </>
  );
}
