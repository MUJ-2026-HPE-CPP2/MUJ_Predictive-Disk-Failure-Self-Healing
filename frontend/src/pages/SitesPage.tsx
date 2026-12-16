import { Server } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { DataModeStatusBanner } from "../components/DataModeStatusBanner";
import { StateBanner } from "../components/StateBanner";
import { driveStateBadge, StatusBadge, tierBadge } from "../components/StatusBadge";
import { useDataMode } from "../context/DataModeContext";
import { DEMO_DRIVES, DEMO_SITES } from "../fixtures/demoData";

export function SitesPage() {
  const { mode, setMode, liveSnapshot } = useDataMode();
  const [selectedDc, setSelectedDc] = useState<string>(DEMO_SITES[0].datacenter);

  if (mode === "live_api") {
    const liveDrives = liveSnapshot?.fleetState?.drives ?? liveSnapshot?.predictions ?? [];
    const drivesWithNodes = liveDrives.filter((d) => Boolean(d.node_id || d.replication_group_id));

    return (
      <>
        <DataModeStatusBanner />

        <StateBanner
          variant="empty"
          title="Site & Topology Endpoints Not Exposed by Current FastAPI Backend"
          description="The existing FastAPI service (`src/api/main.py`) does not expose datacenter, vault, pod, or 17+3 tome topology endpoints, and its default demo fleet (`src/agent/demo.py`) has no node/site attributes. To inspect the modeled topology UI, explicitly switch to Demo Fixtures."
          action={
            <button type="button" className="btn btn-primary" onClick={() => setMode("demo_fixture")}>
              Preview Topology in Demo Fixtures
            </button>
          }
        />

        {drivesWithNodes.length > 0 ? (
          <section className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Node / Replication Group Fields From Live Fleet State</h2>
                <p className="panel-subtitle">Reported directly by `/api/v1/fleet/state`.</p>
              </div>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Drive ID</th>
                    <th>Node ID</th>
                    <th>Replication Group</th>
                    <th>State</th>
                  </tr>
                </thead>
                <tbody>
                  {drivesWithNodes.map((d) => (
                    <tr key={d.drive_id}>
                      <td className="mono">
                        <Link to={`/drives/${encodeURIComponent(d.drive_id)}`} className="btn-link">
                          {d.drive_id}
                        </Link>
                      </td>
                      <td className="mono">{String(d.node_id ?? "—")}</td>
                      <td className="mono">{String(d.replication_group_id ?? "—")}</td>
                      <td>{d.state ? driveStateBadge(d.state) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        ) : null}
      </>
    );
  }

  const activeDc = DEMO_SITES.find((dc) => dc.datacenter === selectedDc) ?? DEMO_SITES[0];
  const dcDrives = DEMO_DRIVES.filter((d) => d.datacenter === activeDc.datacenter);

  return (
    <>
      <DataModeStatusBanner />

      <section className="grid-3">
        {DEMO_SITES.map((dc) => {
          const isSelected = dc.datacenter === activeDc.datacenter;
          return (
            <button
              key={dc.datacenter}
              type="button"
              onClick={() => setSelectedDc(dc.datacenter)}
              className="panel"
              style={{
                textAlign: "left",
                cursor: "pointer",
                borderColor: isSelected ? "var(--hpe-green)" : undefined,
                background: isSelected ? "rgba(1, 169, 130, 0.08)" : undefined,
              }}
            >
              <div className="panel-header" style={{ marginBottom: 8 }}>
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <Server size={16} color="#01a982" />
                    <span className="mono" style={{ fontSize: 15, fontWeight: 700 }}>
                      {dc.datacenter}
                    </span>
                  </div>
                  <div className="panel-subtitle">{dc.region}</div>
                </div>
                <StatusBadge
                  tone={dc.review_drives > 0 || dc.failed_drives > 0 ? "watch" : "hpe"}
                  label={`${dc.total_drives.toLocaleString()} drives`}
                />
              </div>
              <div style={{ display: "flex", gap: 12, fontSize: 12, color: "var(--text-secondary)", flexWrap: "wrap" }}>
                <span>Protected: <strong className="mono">{dc.protected_drives}</strong></span>
                <span>Review: <strong className="mono">{dc.review_drives}</strong></span>
                <span>Warn: <strong className="mono">{dc.warn_drives}</strong></span>
                <span>Failed: <strong className="mono">{dc.failed_drives}</strong></span>
              </div>
            </button>
          );
        })}
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              Vault Failure Domains & Pod Layout — <span className="mono">{activeDc.datacenter}</span> (Demo)
            </h2>
            <p className="panel-subtitle">
              Each vault is a failure domain (`HARD_NO_LAST_NODE`); each slot across 20 pods forms a tome (`HARD_QUORUM`).
            </p>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {activeDc.vaults.map((vault) => (
            <div
              key={vault.vault_id}
              style={{
                background: "var(--bg-surface)",
                border: "1px solid var(--border-subtle)",
                borderRadius: "var(--radius-md)",
                padding: 14,
              }}
            >
              <div className="toolbar" style={{ marginBottom: 12 }}>
                <div className="toolbar-group">
                  <span className="mono" style={{ fontSize: 14, fontWeight: 700 }}>
                    {vault.failure_domain}
                  </span>
                  <StatusBadge tone="muted" label={`${vault.pods_count} pods · ${vault.total_drives} slots`} />
                  {vault.active_drains > 0 ? (
                    <StatusBadge tone="protected" label={`${vault.active_drains} active drain`} />
                  ) : null}
                  {vault.tomes_at_quorum_risk > 0 ? (
                    <StatusBadge
                      tone="critical"
                      label={`${vault.tomes_at_quorum_risk} tome at quorum floor`}
                    />
                  ) : (
                    <StatusBadge tone="good" label="Quorum healthy" />
                  )}
                </div>
                <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                  At risk: {vault.at_risk_drives}
                </span>
              </div>

              <div className="pod-grid">
                {vault.pods.map((pod) => (
                  <div
                    key={pod.node_id}
                    className={`pod-tile ${
                      pod.failed_drives > 0
                        ? "has-failed"
                        : pod.at_risk_drives > 0
                          ? "has-risk"
                          : ""
                    }`}
                  >
                    <div className="mono" style={{ fontSize: 12.5, fontWeight: 600 }}>
                      pod{String(pod.pod).padStart(2, "0")}
                    </div>
                    <div style={{ fontSize: 11.5, color: "var(--text-secondary)", marginTop: 4 }}>
                      Healthy: <span className="mono">{pod.healthy_drives}/{pod.total_drives}</span>
                    </div>
                    <div style={{ display: "flex", gap: 6, marginTop: 6, flexWrap: "wrap" }}>
                      {pod.at_risk_drives > 0 ? (
                        <StatusBadge tone="watch" label={`${pod.at_risk_drives} risk`} />
                      ) : null}
                      {pod.protected_drives > 0 ? (
                        <StatusBadge tone="protected" label={`${pod.protected_drives} protected`} />
                      ) : null}
                      {pod.failed_drives > 0 ? (
                        <StatusBadge tone="critical" label={`${pod.failed_drives} failed`} />
                      ) : null}
                      {pod.at_risk_drives === 0 &&
                      pod.protected_drives === 0 &&
                      pod.failed_drives === 0 ? (
                        <StatusBadge tone="good" label="Nominal" />
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Sample Drives in {activeDc.datacenter} (Demo)</h2>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Drive ID</th>
                <th>Vault / Pod / Slot</th>
                <th>Replication Group (Tome)</th>
                <th>Tome Health</th>
                <th>State</th>
                <th>p_fail</th>
                <th>Tier</th>
              </tr>
            </thead>
            <tbody>
              {dcDrives.map((d) => (
                <tr key={d.drive_id}>
                  <td className="mono">
                    <Link to={`/drives/${encodeURIComponent(d.drive_id)}`} className="btn-link">
                      {d.drive_id}
                    </Link>
                  </td>
                  <td className="mono" style={{ fontSize: 12 }}>
                    {d.vault} / pod{String(d.pod).padStart(2, "0")} / slot{String(d.slot).padStart(2, "0")}
                  </td>
                  <td className="mono" style={{ fontSize: 12 }}>{d.replication_group_id}</td>
                  <td className="mono" style={{ fontSize: 12 }}>
                    {d.tome_healthy_drives}/{d.tome_total_drives} (min {d.tome_min_healthy})
                  </td>
                  <td>{driveStateBadge(d.state)}</td>
                  <td className="mono">{d.p_fail.toFixed(3)}</td>
                  <td>{tierBadge(d.recommended_tier)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
