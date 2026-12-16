import { RotateCcw, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { DataModeStatusBanner } from "../components/DataModeStatusBanner";
import { StateBanner } from "../components/StateBanner";
import { actionStatusBadge, severityBadge, StatusBadge, tierBadge } from "../components/StatusBadge";
import { useDataMode } from "../context/DataModeContext";
import { DEMO_ACTIONS } from "../fixtures/demoData";
import { ApiError } from "../services/api";

interface DraftDecision {
  operatorId: string;
  reasonCode: string;
  comment: string;
}

const PRESET_REASON_CODES = [
  "CONFIRMED_TRAJECTORY",
  "QUORUM_VERIFIED_OVERRIDE",
  "FALSE_POSITIVE",
  "TELEMETRY_STALE_HOLD",
  "MAINTENANCE_DEFER",
];

export function ApprovalsPage() {
  const {
    mode,
    liveSnapshot,
    apiReachable,
    mutatingActionIds,
    submitApprovalDecision,
    submitRetryResume,
  } = useDataMode();

  const pendingActions =
    mode === "demo_fixture"
      ? DEMO_ACTIONS.filter((a) => a.status === "pending")
      : (liveSnapshot?.pendingActions ?? []);

  const [drafts, setDrafts] = useState<Record<string, DraftDecision>>({});
  const [feedback, setFeedback] = useState<{
    variant: "demo" | "error";
    title: string;
    message: string;
    retryActionId?: string;
  } | null>(null);

  const getDraft = (actionId: string): DraftDecision =>
    drafts[actionId] ?? {
      operatorId: "",
      reasonCode: "CONFIRMED_TRAJECTORY",
      comment: "",
    };

  const updateDraft = (actionId: string, patch: Partial<DraftDecision>) => {
    setDrafts((prev) => ({
      ...prev,
      [actionId]: {
        ...getDraft(actionId),
        ...patch,
      },
    }));
  };

  const handleDecisionClick = async (actionId: string, approve: boolean) => {
    const draft = getDraft(actionId);
    const operatorId = draft.operatorId.trim();
    const reasonCode = draft.reasonCode.trim();
    const comment = draft.comment.trim();

    if (!operatorId || !reasonCode) {
      setFeedback({
        variant: "error",
        title: "Validation Error",
        message:
          "Both Operator ID and Reason Code are required (`ActionDecisionRequest` enforces min_length=1).",
      });
      return;
    }

    if (mode === "demo_fixture") {
      setFeedback({
        variant: "error",
        title: `Demo Fixture Preview Only (${actionId})`,
        message:
          "You are in Demo Fixture mode. Switch to Live API mode to submit approvals or rejections to FastAPI.",
      });
      return;
    }

    setFeedback(null);
    try {
      const response = await submitApprovalDecision(actionId, approve, {
        operator_id: operatorId,
        reason_code: reasonCode,
        comment: comment ? comment : null,
      });
      setFeedback({
        variant: "demo",
        title: `Decision Recorded: ${response.decision.status.toUpperCase()} (${actionId})`,
        message: `Operator ${response.decision.operator_id ?? operatorId} recorded ${response.decision.reason_code ?? reasonCode}. Resume outcome: ${String(response.resume_outcome?.status ?? "completed")}.`,
      });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 502) {
          setFeedback({
            variant: "error",
            title: `Decision Saved, Resume Failed (HTTP 502 · ${actionId})`,
            message: `${err.detail} Use Retry Resume to finish resuming the paused LangGraph thread.`,
            retryActionId: actionId,
          });
          return;
        }
        if (err.status === 409) {
          setFeedback({
            variant: "error",
            title: `Action Conflict (HTTP 409 · ${actionId})`,
            message: `${err.detail} Another operator or the SLA timeout sweep already decided this action.`,
          });
          return;
        }
        setFeedback({
          variant: "error",
          title: `Decision Rejected by API (HTTP ${err.status})`,
          message: err.detail,
        });
        return;
      }

      setFeedback({
        variant: "error",
        title: "Request Failed",
        message: err instanceof Error ? err.message : "Unknown error submitting decision.",
      });
    }
  };

  const handleRetry = async (actionId: string) => {
    setFeedback(null);
    try {
      const response = await submitRetryResume(actionId);
      setFeedback({
        variant: "demo",
        title: `Retry Resume Succeeded (${actionId})`,
        message: `LangGraph thread resumed (${String(response.resume_outcome?.status ?? "resumed")}).`,
      });
    } catch (err) {
      setFeedback({
        variant: "error",
        title: `Retry Resume Failed (${actionId})`,
        message: err instanceof ApiError ? `HTTP ${err.status}: ${err.detail}` : String(err),
        retryActionId: actionId,
      });
    }
  };

  return (
    <>
      <DataModeStatusBanner />

      {feedback ? (
        <StateBanner
          variant={feedback.variant}
          title={feedback.title}
          description={feedback.message}
          action={
            <div className="toolbar-group">
              {feedback.retryActionId ? (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={Boolean(mutatingActionIds[feedback.retryActionId])}
                  onClick={() => void handleRetry(feedback.retryActionId!)}
                >
                  <RotateCcw size={14} /> Retry Resume
                </button>
              ) : null}
              <button type="button" className="btn" onClick={() => setFeedback(null)}>
                Dismiss
              </button>
            </div>
          }
        />
      ) : null}

      {pendingActions.length === 0 ? (
        <StateBanner
          variant="empty"
          title="No actions pending human review"
          description={
            mode === "live_api"
              ? "GET /api/v1/actions/pending returned 0 items. If you have not run a cycle yet, trigger one manually from Operations."
              : "All demonstration approvals are clear."
          }
          action={
            mode === "live_api" ? (
              <Link to="/" className="btn btn-primary">
                Go to Operations
              </Link>
            ) : undefined
          }
        />
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {pendingActions.map((action) => {
            const draft = getDraft(action.action_id);
            const isBusy = Boolean(mutatingActionIds[action.action_id]);

            return (
              <section key={action.action_id} className="panel">
                <div className="panel-header">
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                      <ShieldAlert size={17} color="#9887ef" />
                      <Link
                        to={`/drives/${encodeURIComponent(action.drive_id)}`}
                        className="btn-link mono"
                        style={{ fontSize: 15 }}
                      >
                        {action.drive_id}
                      </Link>
                      {tierBadge(action.proposed_action)}
                      {actionStatusBadge(action.status)}
                      {action.is_critical ? (
                        <StatusBadge
                          tone="critical"
                          label={
                            action.sla_remaining_minutes !== undefined
                              ? `Critical 1h SLA · ~${action.sla_remaining_minutes}m left`
                              : "Critical 1h SLA"
                          }
                        />
                      ) : (
                        <StatusBadge tone="watch" label="Standard 24h SLA" />
                      )}
                    </div>
                    <p className="panel-subtitle" style={{ marginTop: 6 }}>
                      Action <span className="mono">{action.action_id}</span> · Thread{" "}
                      <span className="mono">{action.thread_id || "—"}</span> · Snapshot{" "}
                      <span className="mono">{action.fleet_snapshot_id || "—"}</span> ·{" "}
                      <span className="mono">p_fail={action.p_fail.toFixed(3)}</span>
                    </p>
                  </div>

                  <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                    Created {action.created_at}
                  </span>
                </div>

                <div className="grid-2">
                  <div
                    style={{
                      background: "var(--bg-surface)",
                      border: "1px solid var(--border-subtle)",
                      borderRadius: "var(--radius-md)",
                      padding: 14,
                    }}
                  >
                    <div style={{ fontSize: 12.5, fontWeight: 600, marginBottom: 10 }}>
                      Guardrail Violations
                    </div>
                    {action.guardrail_violations.length === 0 ? (
                      <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                        No pre-action rule violations listed; action escalated directly to human review.
                      </div>
                    ) : (
                      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                        {action.guardrail_violations.map((v, idx) => (
                          <div
                            key={`${action.action_id}-${v.rule_id}-${idx}`}
                            style={{
                              padding: "9px 10px",
                              borderRadius: "var(--radius-sm)",
                              background: "var(--bg-panel)",
                              border: "1px solid var(--border-subtle)",
                            }}
                          >
                            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
                              {severityBadge(v.severity)}
                              <span className="mono" style={{ fontSize: 12.5, fontWeight: 600 }}>
                                {v.rule_id}
                              </span>
                            </div>
                            <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                              {v.message ?? "Blocked by guardrail evaluation."}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div
                    style={{
                      background: "var(--bg-surface)",
                      border: "1px solid var(--border-subtle)",
                      borderRadius: "var(--radius-md)",
                      padding: 14,
                      display: "flex",
                      flexDirection: "column",
                      gap: 10,
                    }}
                  >
                    <div style={{ fontSize: 12.5, fontWeight: 600 }}>
                      {mode === "live_api"
                        ? "Operator Decision (`ActionDecisionRequest`)"
                        : "Operator Decision (Demo Preview Only)"}
                    </div>

                    <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12 }}>
                      <span style={{ color: "var(--text-secondary)" }}>
                        Operator ID <span style={{ color: "#f27475" }}>*</span>
                      </span>
                      <input
                        type="text"
                        className="input"
                        placeholder="e.g. sre-oncall-01"
                        value={draft.operatorId}
                        disabled={isBusy}
                        onChange={(e) =>
                          updateDraft(action.action_id, { operatorId: e.target.value })
                        }
                      />
                    </label>

                    <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12 }}>
                      <span style={{ color: "var(--text-secondary)" }}>
                        Reason Code <span style={{ color: "#f27475" }}>*</span>
                      </span>
                      <select
                        className="select"
                        value={draft.reasonCode}
                        disabled={isBusy}
                        onChange={(e) =>
                          updateDraft(action.action_id, { reasonCode: e.target.value })
                        }
                      >
                        {PRESET_REASON_CODES.map((code) => (
                          <option key={code} value={code}>
                            {code}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12 }}>
                      <span style={{ color: "var(--text-secondary)" }}>Comment (optional)</span>
                      <textarea
                        rows={2}
                        className="textarea"
                        placeholder="Optional operator comment persisted to SQLite audit trail..."
                        value={draft.comment}
                        disabled={isBusy}
                        onChange={(e) => updateDraft(action.action_id, { comment: e.target.value })}
                      />
                    </label>

                    <div className="toolbar-group" style={{ marginTop: 4 }}>
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={isBusy || (mode === "live_api" && !apiReachable)}
                        onClick={() => void handleDecisionClick(action.action_id, true)}
                      >
                        {isBusy ? "Submitting..." : mode === "live_api" ? "Approve & Resume" : "Approve (Demo)"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger"
                        disabled={isBusy || (mode === "live_api" && !apiReachable)}
                        onClick={() => void handleDecisionClick(action.action_id, false)}
                      >
                        {isBusy ? "Submitting..." : mode === "live_api" ? "Reject" : "Reject (Demo)"}
                      </button>
                    </div>
                  </div>
                </div>
              </section>
            );
          })}
        </div>
      )}
    </>
  );
}
