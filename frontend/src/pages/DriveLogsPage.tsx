import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { DataModeStatusBanner } from "../components/DataModeStatusBanner";
import { StateBanner } from "../components/StateBanner";
import { driveStateBadge, StatusBadge, tierBadge } from "../components/StatusBadge";
import { useDataMode } from "../context/DataModeContext";
import { DEMO_DRIVES } from "../fixtures/demoData";
import type { ActionTier, DriveState, FeatureMaturity } from "../types/console";

export function DriveLogsPage() {
  const { mode, liveSnapshot } = useDataMode();
  const [query, setQuery] = useState("");
  const [stateFilter, setStateFilter] = useState<DriveState | "ALL">("ALL");
  const [tierFilter, setTierFilter] = useState<ActionTier | "ALL">("ALL");
  const [maturityFilter, setMaturityFilter] = useState<FeatureMaturity | "ALL">("ALL");
  const [staleOnly, setStaleOnly] = useState(false);

  const filteredDemoDrives = useMemo(() => {
    const q = query.trim().toLowerCase();
    return DEMO_DRIVES.filter((d) => {
      if (stateFilter !== "ALL" && d.state !== stateFilter) return false;
      if (tierFilter !== "ALL" && d.recommended_tier !== tierFilter) return false;
      if (maturityFilter !== "ALL" && d.feature_maturity !== maturityFilter) return false;
      if (staleOnly && !d.stale_telemetry) return false;
      if (!q) return true;
      return (
        d.drive_id.toLowerCase().includes(q) ||
        d.drive_model.toLowerCase().includes(q) ||
        d.model_family.toLowerCase().includes(q) ||
        d.node_id.toLowerCase().includes(q) ||
        d.datacenter.toLowerCase().includes(q)
      );
    }).sort((a, b) => b.p_fail - a.p_fail);
  }, [query, stateFilter, tierFilter, maturityFilter, staleOnly]);

  const liveDrives = useMemo(() => {
    const base = liveSnapshot?.predictions?.length
      ? liveSnapshot.predictions
      : (liveSnapshot?.fleetState?.drives ?? []);
    const q = query.trim().toLowerCase();
    return base
      .filter((d) => {
        if (maturityFilter !== "ALL" && d.feature_maturity !== maturityFilter) return false;
        if (staleOnly && !d.stale_telemetry) return false;
        if (!q) return true;
        return (
          d.drive_id.toLowerCase().includes(q) ||
          String(d.node_id ?? "").toLowerCase().includes(q)
        );
      })
      .sort((a, b) => Number(b.p_fail ?? 0) - Number(a.p_fail ?? 0));
  }, [liveSnapshot, query, maturityFilter, staleOnly]);

  const resetFilters = () => {
    setQuery("");
    setStateFilter("ALL");
    setTierFilter("ALL");
    setMaturityFilter("ALL");
    setStaleOnly(false);
  };

  if (mode === "demo_fixture") {
    return (
      <>
        <DataModeStatusBanner />
        <section className="panel">
          <div className="toolbar" style={{ marginBottom: 14 }}>
            <div className="toolbar-group">
              <input
                type="search"
                className="input"
                style={{ minWidth: 250 }}
                placeholder="Search drive ID, model, family, or node..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                aria-label="Search drive logs"
              />
              <select
                className="select"
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value as DriveState | "ALL")}
                aria-label="Filter by drive state"
              >
                <option value="ALL">All States</option>
                <option value="HEALTHY">Healthy</option>
                <option value="DEGRADED">Degraded</option>
                <option value="PREDICTED_FAILURE">Predicted Failure</option>
                <option value="CORDONED">Cordoned</option>
                <option value="MIGRATED">Migrated</option>
                <option value="DRAINED">Drained</option>
                <option value="FAILED">Failed</option>
              </select>
              <select
                className="select"
                value={tierFilter}
                onChange={(e) => setTierFilter(e.target.value as ActionTier | "ALL")}
                aria-label="Filter by recommended tier"
              >
                <option value="ALL">All Tiers</option>
                <option value="drain">Drain</option>
                <option value="migrate">Migrate</option>
                <option value="cordon">Cordon</option>
                <option value="warn">Warn</option>
                <option value="monitor">Monitor</option>
              </select>
              <select
                className="select"
                value={maturityFilter}
                onChange={(e) => setMaturityFilter(e.target.value as FeatureMaturity | "ALL")}
                aria-label="Filter by feature maturity"
              >
                <option value="ALL">All Maturities</option>
                <option value="MATURE">MATURE</option>
                <option value="STALE">STALE</option>
                <option value="WARMUP">WARMUP</option>
                <option value="DECOMMISSIONED">DECOMMISSIONED</option>
              </select>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, color: "var(--text-secondary)" }}>
                <input
                  type="checkbox"
                  checked={staleOnly}
                  onChange={(e) => setStaleOnly(e.target.checked)}
                />
                Stale telemetry only
              </label>
            </div>
            <div className="toolbar-group">
              <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                {filteredDemoDrives.length} / {DEMO_DRIVES.length} drives
              </span>
              <button type="button" className="btn" onClick={resetFilters}>
                Reset
              </button>
            </div>
          </div>

          {filteredDemoDrives.length === 0 ? (
            <StateBanner
              variant="empty"
              title="No drive logs match the current filters"
              description="Adjust your search query or filters to inspect sample drives."
              action={
                <button type="button" className="btn btn-primary" onClick={resetFilters}>
                  Clear All Filters
                </button>
              }
            />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Drive ID</th>
                    <th>Model / Capacity</th>
                    <th>Location</th>
                    <th>State</th>
                    <th>p_fail</th>
                    <th>Tier</th>
                    <th>Confidence / Maturity</th>
                    <th>SMART 5 / 197 / 198</th>
                    <th>Last Telemetry</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredDemoDrives.map((d) => (
                    <tr key={d.drive_id}>
                      <td className="mono">
                        <Link to={`/drives/${encodeURIComponent(d.drive_id)}`} className="btn-link">
                          {d.drive_id}
                        </Link>
                      </td>
                      <td>
                        <div style={{ fontWeight: 500 }}>{d.drive_model}</div>
                        <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                          {d.model_family} · {(d.capacity_gb / 1000).toFixed(1)} TB {d.drive_type}
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {d.node_id} · s{String(d.slot).padStart(2, "0")}
                      </td>
                      <td>{driveStateBadge(d.state)}</td>
                      <td className="mono" style={{ fontWeight: 600 }}>
                        {d.p_fail.toFixed(3)}
                      </td>
                      <td>{tierBadge(d.recommended_tier)}</td>
                      <td>
                        <div className="mono" style={{ fontSize: 12 }}>
                          {d.feature_confidence.toFixed(2)}
                        </div>
                        <div style={{ marginTop: 2 }}>
                          {d.stale_telemetry ? (
                            <StatusBadge tone="watch" label={`STALE (${d.days_since_last_telemetry}d)`} />
                          ) : (
                            <StatusBadge tone="muted" label={d.feature_maturity} />
                          )}
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {d.smart.reallocated_sector_count} / {d.smart.current_pending_sector_count} /{" "}
                        {d.smart.offline_uncorrectable}
                      </td>
                      <td className="mono" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                        {d.last_reported_at.replace("T", " ").slice(0, 16)}Z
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

  return (
    <>
      <DataModeStatusBanner />

      <StateBanner
        variant="demo"
        title="Backend Scope Note: Latest Prediction Snapshot Only"
        description="FastAPI `/api/v1/predictions/latest` and `/api/v1/fleet/state` return the latest cycle's drive risk fields (`drive_id`, `p_fail`, `feature_confidence`, `feature_maturity`, `stale_telemetry`). Raw daily SMART counters and multi-day telemetry tables live in Parquet/DuckDB and are not exposed by an HTTP endpoint yet."
      />

      <section className="panel">
        <div className="toolbar" style={{ marginBottom: 14 }}>
          <div className="toolbar-group">
            <input
              type="search"
              className="input"
              style={{ minWidth: 240 }}
              placeholder="Search live drive ID or node..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Search live drive logs"
            />
            <select
              className="select"
              value={maturityFilter}
              onChange={(e) => setMaturityFilter(e.target.value as FeatureMaturity | "ALL")}
              aria-label="Filter by feature maturity"
            >
              <option value="ALL">All Maturities</option>
              <option value="MATURE">MATURE</option>
              <option value="STALE">STALE</option>
              <option value="WARMUP">WARMUP</option>
              <option value="DECOMMISSIONED">DECOMMISSIONED</option>
            </select>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, color: "var(--text-secondary)" }}>
              <input
                type="checkbox"
                checked={staleOnly}
                onChange={(e) => setStaleOnly(e.target.checked)}
              />
              Stale telemetry only
            </label>
          </div>
          <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
            {liveDrives.length} drive(s)
          </span>
        </div>

        {liveDrives.length === 0 ? (
          <StateBanner
            variant="empty"
            title="No predictions reported in live backend yet"
            description={
              liveSnapshot?.fleetNotReportedReason ??
              "Trigger a cycle from the Operations page (or `POST /api/v1/agent/run-cycle`) to populate `/api/v1/predictions/latest` and `/api/v1/fleet/state`."
            }
            action={
              <Link to="/" className="btn btn-primary">
                Go to Operations
              </Link>
            }
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Drive ID</th>
                  <th>p_fail</th>
                  <th>Feature Confidence</th>
                  <th>Feature Maturity</th>
                  <th>Stale Telemetry</th>
                  <th>Node / State (if reported)</th>
                </tr>
              </thead>
              <tbody>
                {liveDrives.map((d) => (
                  <tr key={d.drive_id}>
                    <td className="mono">
                      <Link to={`/drives/${encodeURIComponent(d.drive_id)}`} className="btn-link">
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
                      <StatusBadge tone="muted" label={String(d.feature_maturity ?? "UNKNOWN")} />
                    </td>
                    <td>
                      {d.stale_telemetry ? (
                        <StatusBadge tone="watch" label="Stale" />
                      ) : (
                        <StatusBadge tone="hpe" label="Fresh" />
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                      {d.node_id ? String(d.node_id) : "—"}
                      {d.state ? ` · ${String(d.state)}` : ""}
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
