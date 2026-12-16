import { HardDrive } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { DriveTrajectoryChart } from "../components/Charts";
import { DataModeStatusBanner } from "../components/DataModeStatusBanner";
import { MetricCard } from "../components/MetricCard";
import { StateBanner } from "../components/StateBanner";
import {
  actionStatusBadge,
  driveStateBadge,
  StatusBadge,
  tierBadge,
} from "../components/StatusBadge";
import { useDataMode } from "../context/DataModeContext";
import {
  DEMO_ACTIONS,
  DEMO_DECISIONS,
  DEMO_DRIVES,
  DEMO_METADATA,
  getDemoDriveById,
} from "../fixtures/demoData";

export function DriveDetailsPage() {
  const { driveId } = useParams<{ driveId: string }>();
  const navigate = useNavigate();
  const { mode, liveSnapshot } = useDataMode();

  if (mode === "live_api") {
    const liveDrives = liveSnapshot?.fleetState?.drives ?? liveSnapshot?.predictions ?? [];
    const resolvedId = driveId
      ? decodeURIComponent(driveId)
      : (liveDrives[0]?.drive_id ?? "D-1042");

    const liveDrive =
      liveDrives.find((d) => d.drive_id === resolvedId) ??
      liveSnapshot?.predictions.find((d) => d.drive_id === resolvedId);

    const driveActions = (liveSnapshot?.pendingActions ?? []).filter(
      (a) => a.drive_id === resolvedId
    );
    const driveDecisions = (liveSnapshot?.decisions ?? []).filter(
      (d) => d.drive_id === resolvedId
    );

    return (
      <>
        <DataModeStatusBanner />

        {!liveDrive && driveActions.length === 0 && driveDecisions.length === 0 ? (
          <StateBanner
            variant="empty"
            title={`No live backend records found for "${resolvedId}"`}
            description="Either no agent cycle has run yet, or this drive ID is not in the backend's current snapshot or SQLite audit history."
            action={
              <div className="toolbar-group">
                {liveDrives.map((d) => (
                  <Link
                    key={d.drive_id}
                    to={`/drives/${encodeURIComponent(d.drive_id)}`}
                    className="btn btn-primary"
                  >
                    Inspect {d.drive_id}
                  </Link>
                ))}
                <Link to="/drive-logs" className="btn">
                  Back to Drive Logs
                </Link>
              </div>
            }
          />
        ) : (
          <>
            <section className="panel">
              <div className="toolbar">
                <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                  <HardDrive size={22} color="#01a982" />
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <span className="mono" style={{ fontSize: 18, fontWeight: 700 }}>
                        {resolvedId}
                      </span>
                      {liveDrive?.state ? driveStateBadge(liveDrive.state) : null}
                      {liveDrive?.stale_telemetry !== undefined ? (
                        liveDrive.stale_telemetry ? (
                          <StatusBadge tone="watch" label="Telemetry Stale" />
                        ) : (
                          <StatusBadge tone="hpe" label="Telemetry Fresh" />
                        )
                      ) : null}
                    </div>
                    <div style={{ fontSize: 12.5, color: "var(--text-secondary)", marginTop: 4 }}>
                      Live API data from `/api/v1/fleet/state`, `/api/v1/actions/pending`, and `/api/v1/audit/decisions`.
                    </div>
                  </div>
                </div>

                {liveDrives.length > 0 ? (
                  <select
                    className="select mono"
                    value={resolvedId}
                    onChange={(e) => navigate(`/drives/${encodeURIComponent(e.target.value)}`)}
                    aria-label="Select live drive"
                  >
                    {liveDrives.map((item) => (
                      <option key={item.drive_id} value={item.drive_id}>
                        {item.drive_id} (p_fail={typeof item.p_fail === "number" ? item.p_fail.toFixed(2) : "—"})
                      </option>
                    ))}
                  </select>
                ) : null}
              </div>
            </section>

            <section className="grid-4">
              <MetricCard
                label="Latest p_fail"
                value={typeof liveDrive?.p_fail === "number" ? liveDrive.p_fail.toFixed(3) : "—"}
                hint="From latest prediction summary"
                accent={
                  typeof liveDrive?.p_fail === "number" && liveDrive.p_fail >= 0.857
                    ? "critical"
                    : "default"
                }
              />
              <MetricCard
                label="Feature Confidence"
                value={
                  typeof liveDrive?.feature_confidence === "number"
                    ? liveDrive.feature_confidence.toFixed(2)
                    : "—"
                }
                hint={`Maturity: ${String(liveDrive?.feature_maturity ?? "Unknown")}`}
              />
              <MetricCard
                label="Pending Reviews"
                value={driveActions.length}
                hint="Currently awaiting approval"
                accent={driveActions.length > 0 ? "warning" : "default"}
              />
              <MetricCard
                label="Audited Decisions"
                value={driveDecisions.length}
                hint="Recorded in SQLite audit trail"
                accent="hpe"
              />
            </section>

            <StateBanner
              variant="demo"
              title="Unavailable Backend Telemetry Fields"
              description="Multi-day SMART counter time-series (`smart_5`, `smart_197`), hardware model strings, and 17+3 tome quorum metrics are not exposed by the existing FastAPI endpoints and are therefore omitted in Live API mode."
            />

            <section className="panel">
              <div className="panel-header">
                <div>
                  <h2 className="panel-title">Live Action & Decision Timeline ({resolvedId})</h2>
                  <p className="panel-subtitle">
                    Combined from `/api/v1/actions/pending` and `/api/v1/audit/decisions`.
                  </p>
                </div>
              </div>

              {driveActions.length === 0 && driveDecisions.length === 0 ? (
                <StateBanner
                  variant="empty"
                  title="No pending actions or audited decisions for this drive"
                  description="Run an agent cycle from Operations or inspect another drive ID."
                />
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Timestamp</th>
                        <th>Record ID</th>
                        <th>Tier</th>
                        <th>Status / Trust</th>
                        <th>Details</th>
                      </tr>
                    </thead>
                    <tbody>
                      {driveActions.map((act) => (
                        <tr key={act.action_id}>
                          <td className="mono" style={{ fontSize: 12 }}>{act.created_at}</td>
                          <td className="mono" style={{ fontSize: 12 }}>{act.action_id}</td>
                          <td>{tierBadge(act.proposed_action)}</td>
                          <td>{actionStatusBadge(act.status)}</td>
                          <td style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                            {act.guardrail_violations.map((v) => v.rule_id).join(", ") || "Pending review"}
                          </td>
                        </tr>
                      ))}
                      {driveDecisions.map((dec, idx) => (
                        <tr key={`${dec.decision_id ?? dec.action_id}-${idx}`}>
                          <td className="mono" style={{ fontSize: 12 }}>{dec.timestamp ?? "—"}</td>
                          <td className="mono" style={{ fontSize: 12 }}>{dec.decision_id ?? dec.action_id}</td>
                          <td>{dec.proposed_action ? tierBadge(dec.proposed_action) : "—"}</td>
                          <td>
                            {dec.trust_score_provisional !== null &&
                            dec.trust_score_provisional !== undefined ? (
                              <StatusBadge
                                tone="hpe"
                                label={`Trust ${dec.trust_score_provisional.toFixed(2)}`}
                              />
                            ) : (
                              "—"
                            )}
                          </td>
                          <td style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                            {dec.feature_explanations?.join(" ") || "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </>
    );
  }

  // Demo Fixture mode
  const resolvedId = driveId ? decodeURIComponent(driveId) : DEMO_DRIVES[0].drive_id;
  const drive = getDemoDriveById(resolvedId);

  if (!drive) {
    return (
      <>
        <DataModeStatusBanner />
        <StateBanner
          variant="empty"
          title={`Drive "${resolvedId}" not found in Demo Fixtures`}
          description="Select one of the demonstration fixture drives below."
          action={
            <div className="toolbar-group">
              {DEMO_DRIVES.slice(0, 4).map((sample) => (
                <Link
                  key={sample.drive_id}
                  to={`/drives/${encodeURIComponent(sample.drive_id)}`}
                  className="btn"
                >
                  {sample.drive_id}
                </Link>
              ))}
            </div>
          }
        />
      </>
    );
  }

  const driveActions = DEMO_ACTIONS.filter((a) => a.drive_id === drive.drive_id);
  const driveDecisions = DEMO_DECISIONS.filter((d) => d.drive_id === drive.drive_id);

  return (
    <>
      <DataModeStatusBanner />

      <section className="panel">
        <div className="toolbar">
          <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <HardDrive size={22} color="#01a982" />
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <span className="mono" style={{ fontSize: 18, fontWeight: 700 }}>
                  {drive.drive_id}
                </span>
                {driveStateBadge(drive.state)}
                {tierBadge(drive.recommended_tier)}
                {drive.stale_telemetry ? (
                  <StatusBadge
                    tone="watch"
                    label={`Stale (${drive.days_since_last_telemetry}d gap)`}
                  />
                ) : (
                  <StatusBadge tone="hpe" label="Telemetry Fresh" />
                )}
              </div>
              <div style={{ fontSize: 12.5, color: "var(--text-secondary)", marginTop: 4 }}>
                {drive.manufacturer} {drive.drive_model} ({drive.model_family}) ·{" "}
                {(drive.capacity_gb / 1000).toFixed(1)} TB {drive.drive_type} ·{" "}
                <span className="mono">{drive.node_id}</span> · slot{" "}
                <span className="mono">{drive.slot}</span>
              </div>
            </div>
          </div>

          <select
            className="select mono"
            value={drive.drive_id}
            onChange={(e) => navigate(`/drives/${encodeURIComponent(e.target.value)}`)}
            aria-label="Select drive"
          >
            {DEMO_DRIVES.map((item) => (
              <option key={item.drive_id} value={item.drive_id}>
                {item.drive_id} ({item.recommended_tier})
              </option>
            ))}
          </select>
        </div>
      </section>

      <section className="grid-4">
        <MetricCard
          label="30-Day Failure Risk (p_fail)"
          value={drive.p_fail.toFixed(3)}
          hint={`Recommended tier: ${drive.recommended_tier}`}
          accent={drive.p_fail >= 0.857 ? "critical" : drive.p_fail >= 0.734 ? "warning" : "default"}
        />
        <MetricCard
          label="Feature Confidence"
          value={drive.feature_confidence.toFixed(2)}
          hint={`Maturity: ${drive.feature_maturity} (${drive.active_history_days}d history)`}
          accent={drive.feature_confidence < 0.8 ? "warning" : "hpe"}
        />
        <MetricCard
          label="Tome Quorum Status"
          value={`${drive.tome_healthy_drives} / ${drive.tome_total_drives}`}
          hint={`Min required: ${drive.tome_min_healthy}`}
          accent={drive.quorum_ok_after_action ? "hpe" : "critical"}
        />
        <MetricCard
          label="Temperature / Timeouts"
          value={`${drive.smart.temperature_celsius}°C`}
          hint={`Command timeouts: ${drive.smart.command_timeout}`}
        />
      </section>

      <section className="grid-ops">
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Risk & Confidence Trajectory (Demo)</h2>
              <p className="panel-subtitle">Daily p_fail against tier thresholds.</p>
            </div>
          </div>
          <DriveTrajectoryChart
            trajectory={drive.trajectory}
            thresholds={DEMO_METADATA.actionThresholds}
          />
        </div>

        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">SMART Counters & Risk Drivers (Demo)</h2>
            </div>
          </div>

          <div className="grid-2" style={{ gap: 10, marginBottom: 14 }}>
            <div style={{ background: "var(--bg-surface)", padding: 10, borderRadius: "var(--radius-sm)", border: "1px solid var(--border-subtle)" }}>
              <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>SMART 5 · Reallocated</div>
              <div className="mono" style={{ fontSize: 17, fontWeight: 700 }}>
                {drive.smart.reallocated_sector_count}
              </div>
            </div>
            <div style={{ background: "var(--bg-surface)", padding: 10, borderRadius: "var(--radius-sm)", border: "1px solid var(--border-subtle)" }}>
              <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>SMART 197 · Pending</div>
              <div className="mono" style={{ fontSize: 17, fontWeight: 700 }}>
                {drive.smart.current_pending_sector_count}
              </div>
            </div>
            <div style={{ background: "var(--bg-surface)", padding: 10, borderRadius: "var(--radius-sm)", border: "1px solid var(--border-subtle)" }}>
              <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>SMART 198 · Offline Uncorr.</div>
              <div className="mono" style={{ fontSize: 17, fontWeight: 700 }}>
                {drive.smart.offline_uncorrectable}
              </div>
            </div>
            <div style={{ background: "var(--bg-surface)", padding: 10, borderRadius: "var(--radius-sm)", border: "1px solid var(--border-subtle)" }}>
              <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>SMART 187 · Uncorrectable</div>
              <div className="mono" style={{ fontSize: 17, fontWeight: 700 }}>
                {drive.smart.reported_uncorrectable_errors}
              </div>
            </div>
          </div>

          <ul style={{ margin: 0, paddingLeft: 18, color: "var(--text-secondary)", fontSize: 12.5 }}>
            {drive.top_contributing_features.map((feat) => (
              <li key={feat} className="mono" style={{ marginBottom: 4 }}>
                {feat}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Decision & Action Timeline (Demo)</h2>
          </div>
        </div>

        {driveActions.length === 0 && driveDecisions.length === 0 ? (
          <StateBanner
            variant="empty"
            title="No actions or audit records for this drive"
            description="No action was proposed in the demonstration fixture."
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>ID</th>
                  <th>Tier</th>
                  <th>Status / Trust</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {driveActions.map((act) => (
                  <tr key={act.action_id}>
                    <td className="mono" style={{ fontSize: 12 }}>{act.created_at}</td>
                    <td className="mono" style={{ fontSize: 12 }}>{act.action_id}</td>
                    <td>{tierBadge(act.proposed_action)}</td>
                    <td>{actionStatusBadge(act.status)}</td>
                    <td style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                      {act.guardrail_violations.map((v) => v.rule_id).join(", ") || act.comment || "Passed"}
                    </td>
                  </tr>
                ))}
                {driveDecisions.map((dec) => (
                  <tr key={dec.decision_id}>
                    <td className="mono" style={{ fontSize: 12 }}>{dec.timestamp}</td>
                    <td className="mono" style={{ fontSize: 12 }}>{dec.decision_id}</td>
                    <td>{dec.proposed_action ? tierBadge(dec.proposed_action) : "—"}</td>
                    <td>
                      <StatusBadge
                        tone="hpe"
                        label={`Trust ${(dec.trust_score_provisional ?? 0).toFixed(2)}`}
                      />
                    </td>
                    <td style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                      {dec.feature_explanations?.join(" ") ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
