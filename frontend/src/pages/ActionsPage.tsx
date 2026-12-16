import { RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { DataModeStatusBanner } from "../components/DataModeStatusBanner";
import { MetricCard } from "../components/MetricCard";
import { StateBanner } from "../components/StateBanner";
import {
  actionStatusBadge,
  resumeStateBadge,
  severityBadge,
  StatusBadge,
  tierBadge,
} from "../components/StatusBadge";
import { useDataMode } from "../context/DataModeContext";
import { DEMO_ACTIONS } from "../fixtures/demoData";
import { ApiError } from "../services/api";
import type { ActionStatus, ActionTier } from "../types/console";

export function ActionsPage() {
  const {
    mode,
    liveSnapshot,
    apiReachable,
    failedResumes,
    mutatingActionIds,
    submitRetryResume,
  } = useDataMode();
  const [statusFilter, setStatusFilter] = useState<ActionStatus | "ALL">("ALL");
  const [tierFilter, setTierFilter] = useState<ActionTier | "ALL">("ALL");
  const [search, setSearch] = useState("");
  const [manualRetryId, setManualRetryId] = useState("");
  const [retryFeedback, setRetryFeedback] = useState<{
    kind: "success" | "error";
    title: string;
    detail: string;
  } | null>(null);

  const filteredDemo = useMemo(() => {
    const q = search.trim().toLowerCase();
    return DEMO_ACTIONS.filter((a) => {
      if (statusFilter !== "ALL" && a.status !== statusFilter) return false;
      if (tierFilter !== "ALL" && a.proposed_action !== tierFilter) return false;
      if (!q) return true;
      return (
        a.action_id.toLowerCase().includes(q) ||
        a.drive_id.toLowerCase().includes(q) ||
        a.thread_id.toLowerCase().includes(q) ||
        (a.operator_id ?? "").toLowerCase().includes(q)
      );
    });
  }, [statusFilter, tierFilter, search]);

  const handleRetryResume = async (actionId: string) => {
    const clean = actionId.trim();
    if (!clean) return;
    setRetryFeedback(null);
    try {
      const res = await submitRetryResume(clean);
      setRetryFeedback({
        kind: "success",
        title: `Resume Completed (${clean})`,
        detail: `Action status: ${res.decision.status}, resume_state: ${res.decision.resume_state}.`,
      });
      setManualRetryId("");
    } catch (err) {
      const detail =
        err instanceof ApiError
          ? `HTTP ${err.status}: ${err.detail}`
          : err instanceof Error
            ? err.message
            : "Retry failed.";
      setRetryFeedback({
        kind: "error",
        title: `Retry Resume Failed (${clean})`,
        detail,
      });
    }
  };

  if (mode === "demo_fixture") {
    const counts = {
      total: DEMO_ACTIONS.length,
      pending: DEMO_ACTIONS.filter((a) => a.status === "pending").length,
      approved: DEMO_ACTIONS.filter((a) => a.status === "approved").length,
      expiredOrRejected: DEMO_ACTIONS.filter(
        (a) => a.status === "expired" || a.status === "rejected"
      ).length,
    };

    return (
      <>
        <DataModeStatusBanner />

        <section className="grid-4">
          <MetricCard label="Total Recorded Actions" value={counts.total} />
          <MetricCard label="Pending Review" value={counts.pending} accent="warning" />
          <MetricCard label="Approved & Resumed" value={counts.approved} accent="hpe" />
          <MetricCard label="Rejected / SLA Expired" value={counts.expiredOrRejected} />
        </section>

        <section className="panel">
          <div className="toolbar" style={{ marginBottom: 14 }}>
            <div className="toolbar-group">
              {(["ALL", "pending", "approved", "rejected", "expired"] as const).map((status) => (
                <button
                  key={status}
                  type="button"
                  className={`btn ${statusFilter === status ? "btn-primary" : ""}`}
                  onClick={() => setStatusFilter(status)}
                >
                  {status === "ALL" ? "All" : status.charAt(0).toUpperCase() + status.slice(1)}
                </button>
              ))}
            </div>

            <div className="toolbar-group">
              <input
                type="search"
                className="input"
                placeholder="Search action, drive, thread, operator..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                aria-label="Search actions"
              />
              <select
                className="select"
                value={tierFilter}
                onChange={(e) => setTierFilter(e.target.value as ActionTier | "ALL")}
                aria-label="Filter by proposed tier"
              >
                <option value="ALL">All Tiers</option>
                <option value="drain">Drain</option>
                <option value="migrate">Migrate</option>
                <option value="cordon">Cordon</option>
                <option value="warn">Warn</option>
              </select>
            </div>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Action ID</th>
                  <th>Drive</th>
                  <th>Proposed</th>
                  <th>p_fail</th>
                  <th>Status</th>
                  <th>Resume State</th>
                  <th>Guardrail Checks</th>
                  <th>Operator / Reason</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {filteredDemo.map((a) => (
                  <tr key={a.action_id}>
                    <td>
                      <div className="mono" style={{ fontSize: 12 }}>{a.action_id}</div>
                      <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>{a.thread_id}</div>
                    </td>
                    <td>
                      <Link to={`/drives/${encodeURIComponent(a.drive_id)}`} className="btn-link mono">
                        {a.drive_id}
                      </Link>
                    </td>
                    <td>{tierBadge(a.proposed_action)}</td>
                    <td className="mono">{a.p_fail.toFixed(3)}</td>
                    <td>{actionStatusBadge(a.status)}</td>
                    <td>{resumeStateBadge(a.resume_state)}</td>
                    <td>
                      {a.guardrail_violations.length === 0 ? (
                        <span style={{ fontSize: 12, color: "#42d75a" }}>Passed</span>
                      ) : (
                        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                          {a.guardrail_violations.map((v, idx) => (
                            <div key={`${a.action_id}-${v.rule_id}-${idx}`} style={{ display: "flex", gap: 6 }}>
                              {severityBadge(v.severity)}
                              <span className="mono" style={{ fontSize: 11.5 }}>{v.rule_id}</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {a.operator_id ? (
                        <>
                          <div className="mono">{a.operator_id}</div>
                          <div style={{ color: "var(--text-secondary)" }}>{a.reason_code}</div>
                        </>
                      ) : (
                        <Link to="/approvals" className="btn-link">Review →</Link>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                      {a.created_at.replace("T", " ").slice(0, 16)}Z
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </>
    );
  }

  // Live API mode: pending actions from `/api/v1/actions/pending`, completed/decided from `/api/v1/audit/decisions`
  const pending = liveSnapshot?.pendingActions ?? [];
  const decisions = liveSnapshot?.decisions ?? [];

  return (
    <>
      <DataModeStatusBanner />

      {retryFeedback ? (
        <StateBanner
          variant={retryFeedback.kind === "error" ? "error" : "demo"}
          title={retryFeedback.title}
          description={retryFeedback.detail}
          action={
            <button type="button" className="btn" onClick={() => setRetryFeedback(null)}>
              Dismiss
            </button>
          }
        />
      ) : null}

      <section className="grid-4">
        <MetricCard label="Pending Approval Queue" value={pending.length} accent="warning" />
        <MetricCard label="Completed / Audited Decisions" value={decisions.length} accent="hpe" />
        <MetricCard
          label="Executed Actions"
          value={decisions.filter((d) => d.execution_result?.success).length}
        />
        <MetricCard
          label="Failed Resumes Tracked"
          value={failedResumes.length}
          accent={failedResumes.length > 0 ? "critical" : "default"}
        />
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Pending Actions (`/api/v1/actions/pending`)</h2>
            <p className="panel-subtitle">Actions currently interrupted at LangGraph `human_review`.</p>
          </div>
          <Link to="/approvals" className="btn btn-primary">
            Open Approvals Queue
          </Link>
        </div>

        {pending.length === 0 ? (
          <StateBanner
            variant="empty"
            title="No pending actions"
            description="No LangGraph threads are currently awaiting human approval."
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Action ID</th>
                  <th>Drive</th>
                  <th>Proposed</th>
                  <th>p_fail</th>
                  <th>Status</th>
                  <th>Resume State</th>
                  <th>Guardrail Violations</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {pending.map((a) => (
                  <tr key={a.action_id}>
                    <td>
                      <div className="mono" style={{ fontSize: 12 }}>{a.action_id}</div>
                      <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>{a.thread_id}</div>
                    </td>
                    <td className="mono">
                      <Link to={`/drives/${encodeURIComponent(a.drive_id)}`} className="btn-link">
                        {a.drive_id}
                      </Link>
                    </td>
                    <td>{tierBadge(a.proposed_action)}</td>
                    <td className="mono">{a.p_fail.toFixed(3)}</td>
                    <td>{actionStatusBadge(a.status)}</td>
                    <td>{resumeStateBadge(a.resume_state)}</td>
                    <td>
                      {a.guardrail_violations.length === 0 ? (
                        <span style={{ color: "#42d75a", fontSize: 12 }}>Passed</span>
                      ) : (
                        a.guardrail_violations.map((v, idx) => (
                          <div key={`${a.action_id}-${v.rule_id}-${idx}`} style={{ display: "flex", gap: 6, marginBottom: 2 }}>
                            {severityBadge(v.severity)}
                            <span className="mono" style={{ fontSize: 11.5 }}>{v.rule_id}</span>
                          </div>
                        ))
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                      {a.created_at}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Retry Failed Resume (`POST /api/v1/actions/{"{action_id}"}/retry-resume`)</h2>
            <p className="panel-subtitle">
              If an approval or rejection returned HTTP 502, the decision is persisted in SQLite and can be safely resumed here.
            </p>
          </div>
          <div className="toolbar-group">
            <input
              type="text"
              className="input mono"
              placeholder="Action ID (from 502 error)"
              value={manualRetryId}
              onChange={(e) => setManualRetryId(e.target.value)}
              disabled={!apiReachable}
            />
            <button
              type="button"
              className="btn"
              disabled={!apiReachable || !manualRetryId.trim() || Boolean(mutatingActionIds[manualRetryId.trim()])}
              onClick={() => void handleRetryResume(manualRetryId)}
            >
              <RotateCcw size={14} /> Retry Resume
            </button>
          </div>
        </div>

        {failedResumes.length > 0 ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {failedResumes.map((item) => (
              <div key={item.actionId} className="toolbar" style={{ padding: "8px 10px", background: "var(--bg-surface)", borderRadius: "var(--radius-sm)", border: "1px solid var(--border-subtle)" }}>
                <div>
                  <span className="mono" style={{ fontWeight: 600 }}>{item.actionId}</span>
                  <span style={{ marginLeft: 10, fontSize: 12, color: "#f27475" }}>{item.error}</span>
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!apiReachable || Boolean(mutatingActionIds[item.actionId])}
                  onClick={() => void handleRetryResume(item.actionId)}
                >
                  <RotateCcw size={13} />
                  {mutatingActionIds[item.actionId] ? "Retrying..." : "Retry Now"}
                </button>
              </div>
            ))}
          </div>
        ) : (
          <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
            No 502 resume failures observed in this session.
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Decided & Completed Actions (`/api/v1/audit/decisions`)</h2>
            <p className="panel-subtitle">
              Note: FastAPI does not expose a separate non-pending `actions` list; completed, approved, and rejected outcomes appear in the audit decisions stream.
            </p>
          </div>
        </div>

        {decisions.length === 0 ? (
          <StateBanner
            variant="empty"
            title="No audited actions yet"
            description="Completed cycles and resolved human reviews will appear here."
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Action ID</th>
                  <th>Drive</th>
                  <th>Proposed</th>
                  <th>Human Decision</th>
                  <th>Execution</th>
                  <th>Reason Code</th>
                  <th>Timestamp</th>
                </tr>
              </thead>
              <tbody>
                {decisions.map((d, idx) => (
                  <tr key={`${d.decision_id ?? d.action_id}-${idx}`}>
                    <td className="mono" style={{ fontSize: 12 }}>{d.action_id}</td>
                    <td className="mono">
                      {d.drive_id ? (
                        <Link to={`/drives/${encodeURIComponent(d.drive_id)}`} className="btn-link">
                          {d.drive_id}
                        </Link>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td>{d.proposed_action ? tierBadge(d.proposed_action) : "—"}</td>
                    <td>
                      <StatusBadge tone="muted" label={String(d.human_decision ?? "not_required")} />
                    </td>
                    <td>
                      {d.execution_result ? (
                        <StatusBadge
                          tone={d.execution_result.success ? "good" : "critical"}
                          label={d.execution_result.success ? "Executed" : "Failed"}
                        />
                      ) : (
                        <StatusBadge tone="muted" label="Not Executed" />
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>
                      {d.override_reason_code ?? "—"}
                    </td>
                    <td className="mono" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                      {d.timestamp ?? "—"}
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
