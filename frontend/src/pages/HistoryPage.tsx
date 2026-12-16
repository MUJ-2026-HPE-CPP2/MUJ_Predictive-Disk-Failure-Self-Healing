import { Download } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { TrustTrendChart } from "../components/Charts";
import { DataModeStatusBanner } from "../components/DataModeStatusBanner";
import { StateBanner } from "../components/StateBanner";
import { severityBadge, StatusBadge, tierBadge } from "../components/StatusBadge";
import { useDataMode } from "../context/DataModeContext";
import {
  DEMO_DECISIONS,
  DEMO_FAMILY_FAILURE_RATES,
  DEMO_GUARDRAIL_VIOLATIONS,
  DEMO_TRUST_TREND,
  GUARDRAIL_RULES,
} from "../fixtures/demoData";
import { consoleApi } from "../services/api";

export function HistoryPage() {
  const { mode, liveSnapshot, apiReachable } = useDataMode();
  const [exportNotice, setExportNotice] = useState<string | null>(null);

  const decisions =
    mode === "demo_fixture" ? DEMO_DECISIONS : (liveSnapshot?.decisions ?? []);
  const trustTrend =
    mode === "demo_fixture" ? DEMO_TRUST_TREND : (liveSnapshot?.trustTrend ?? []);
  const violations =
    mode === "demo_fixture" ? DEMO_GUARDRAIL_VIOLATIONS : (liveSnapshot?.guardrailViolations ?? []);
  const familyRates =
    mode === "demo_fixture"
      ? DEMO_FAMILY_FAILURE_RATES
      : (liveSnapshot?.modelFamilyFailureRates ?? []);

  return (
    <>
      <DataModeStatusBanner />

      {exportNotice ? (
        <StateBanner
          variant="demo"
          title="Export Preview (Demo Mode)"
          description={exportNotice}
          action={
            <button type="button" className="btn" onClick={() => setExportNotice(null)}>
              Dismiss
            </button>
          }
        />
      ) : null}

      <section className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Reliability Trust Trend</h2>
              <p className="panel-subtitle">
                {mode === "live_api"
                  ? "Live `/api/v1/reliability/trust-trend`."
                  : "Demo fixture trust trajectory."}
              </p>
            </div>
          </div>
          <TrustTrendChart points={trustTrend} />
        </div>

        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">
                Failure Rate by Model Family
                {mode === "live_api" && liveSnapshot?.horizonDays
                  ? ` (${liveSnapshot.horizonDays}d)`
                  : ""}
              </h2>
              <p className="panel-subtitle">
                {mode === "live_api"
                  ? "DuckDB query over gold features/labels (`/api/v1/analytics/failure-rate-by-model-family`)."
                  : "Demo fixture model-family table."}
              </p>
            </div>
          </div>

          {familyRates.length === 0 ? (
            <StateBanner
              variant="empty"
              title="No model-family analytics available"
              description="DuckDB returns [] until `data/gold/features/part.parquet` and `data/gold/labels/part.parquet` are built (`make build-features` and `make build-labels`)."
            />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Model Family</th>
                    <th>Drive-Days</th>
                    <th>Failures</th>
                    <th>Failure Rate</th>
                  </tr>
                </thead>
                <tbody>
                  {familyRates.map((row) => (
                    <tr key={row.model_family}>
                      <td>{row.model_family}</td>
                      <td className="mono">{row.drive_day_count.toLocaleString()}</td>
                      <td className="mono">{row.failure_count.toLocaleString()}</td>
                      <td className="mono">{(row.failure_rate * 100).toFixed(3)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Decision Audit Trail</h2>
            <p className="panel-subtitle">
              {mode === "live_api"
                ? "From `/api/v1/audit/decisions` with SQLite trust resolutions."
                : "Demo fixture decision records."}
            </p>
          </div>
          <div className="toolbar-group">
            {mode === "live_api" && apiReachable ? (
              <>
                <a
                  href={consoleApi.getAuditExportUrl("csv")}
                  download="audit_decisions.csv"
                  className="btn"
                >
                  <Download size={14} /> Export CSV
                </a>
                <a
                  href={consoleApi.getAuditExportUrl("parquet")}
                  download="audit_decisions.parquet"
                  className="btn"
                >
                  <Download size={14} /> Export Parquet
                </a>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="btn"
                  disabled={mode === "live_api"}
                  onClick={() =>
                    setExportNotice(
                      "Switch to Live API mode with the backend running to download /api/v1/audit/decisions/export?format=csv."
                    )
                  }
                >
                  <Download size={14} /> Export CSV
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={mode === "live_api"}
                  onClick={() =>
                    setExportNotice(
                      "Switch to Live API mode with the backend running to download /api/v1/audit/decisions/export?format=parquet."
                    )
                  }
                >
                  <Download size={14} /> Export Parquet
                </button>
              </>
            )}
          </div>
        </div>

        {decisions.length === 0 ? (
          <StateBanner
            variant="empty"
            title="No audit decisions recorded yet"
            description="Decisions appear after at least one MAPE-K cycle completes (`POST /api/v1/agent/run-cycle`)."
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Drive</th>
                  <th>Action</th>
                  <th>Human Review</th>
                  <th>Trust (Prov / Final)</th>
                  <th>Post-Action Validation</th>
                  <th>Explanation</th>
                </tr>
              </thead>
              <tbody>
                {decisions.map((dec, idx) => (
                  <tr key={`${dec.decision_id ?? dec.action_id}-${idx}`}>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {dec.timestamp ?? "—"}
                    </td>
                    <td className="mono">
                      {dec.drive_id ? (
                        <Link to={`/drives/${encodeURIComponent(dec.drive_id)}`} className="btn-link">
                          {dec.drive_id}
                        </Link>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td>
                      {dec.proposed_action
                        ? tierBadge(dec.execution_result?.proposed_action ?? dec.proposed_action)
                        : "—"}
                    </td>
                    <td style={{ fontSize: 12 }}>
                      <div className="mono">{dec.human_decision ?? "not_required"}</div>
                      {dec.override_reason_code ? (
                        <div style={{ color: "var(--text-secondary)" }}>
                          {dec.override_reason_code}
                        </div>
                      ) : null}
                    </td>
                    <td className="mono">
                      {dec.trust_score_provisional !== null &&
                      dec.trust_score_provisional !== undefined
                        ? dec.trust_score_provisional.toFixed(2)
                        : "—"}{" "}
                      /{" "}
                      {dec.trust_score_final !== null && dec.trust_score_final !== undefined
                        ? dec.trust_score_final.toFixed(2)
                        : "pending"}
                    </td>
                    <td>
                      {dec.validation_result ? (
                        <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                          <StatusBadge
                            tone={dec.validation_result.data_integrity_ok ? "good" : "critical"}
                            label="Integrity"
                          />
                          <StatusBadge
                            tone={dec.validation_result.quorum_ok ? "good" : "critical"}
                            label="Quorum"
                          />
                        </div>
                      ) : (
                        <StatusBadge tone="muted" label="Not executed" />
                      )}
                    </td>
                    <td style={{ fontSize: 12, color: "var(--text-secondary)", maxWidth: 340 }}>
                      {dec.feature_explanations?.length
                        ? dec.feature_explanations.join(" ")
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Recorded Guardrail Violations</h2>
              <p className="panel-subtitle">From `/api/v1/guardrails/violations`.</p>
            </div>
          </div>

          {violations.length === 0 ? (
            <StateBanner
              variant="empty"
              title="No guardrail violations recorded"
              description="Pre-action and post-action rule violations will appear here when triggered."
            />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Action</th>
                    <th>Rule</th>
                    <th>Severity</th>
                    <th>Message</th>
                  </tr>
                </thead>
                <tbody>
                  {violations.map((v, idx) => (
                    <tr key={`${v.action_id ?? "act"}-${v.rule_id}-${idx}`}>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {v.action_id ?? "—"}
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {v.rule_id}
                      </td>
                      <td>{severityBadge(v.severity)}</td>
                      <td style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                        {v.message ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Configured Guardrail Policy (`configs/guardrails.yaml`)</h2>
              <p className="panel-subtitle">Static rule specification reference.</p>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Rule ID</th>
                  <th>Severity</th>
                  <th>Description</th>
                </tr>
              </thead>
              <tbody>
                {GUARDRAIL_RULES.map((rule) => (
                  <tr key={rule.id}>
                    <td className="mono" style={{ fontSize: 12 }}>
                      {rule.id}
                    </td>
                    <td>{severityBadge(rule.severity)}</td>
                    <td style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                      {rule.description}
                      {rule.limit_label ? (
                        <span className="mono" style={{ marginLeft: 6, color: "var(--text-primary)" }}>
                          [{rule.limit_label}]
                        </span>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </>
  );
}
