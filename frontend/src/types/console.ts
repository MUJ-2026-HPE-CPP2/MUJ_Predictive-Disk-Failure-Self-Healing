/**
 * TypeScript contracts aligned with the Python backend (`data_contracts/schemas.py`,
 * `src/api/store.py`, `src/api/main.py`, `src/reliability/analytics.py`,
 * `src/simulator/fleet.py`, `src/simulator/topology.py`, and `configs/guardrails.yaml`).
 */

export type ActionTier =
  | "monitor"
  | "warn"
  | "cordon"
  | "migrate"
  | "drain"
  | "human_review";

export type FeatureMaturity = "WARMUP" | "MATURE" | "STALE" | "DECOMMISSIONED";

export type DriveState =
  | "HEALTHY"
  | "DEGRADED"
  | "PREDICTED_FAILURE"
  | "CORDONED"
  | "MIGRATED"
  | "DRAINED"
  | "REPLACED"
  | "RECOVERED"
  | "FAILED";

export type GuardrailSeverity = "hard" | "soft" | "none";

export type ActionStatus = "pending" | "approved" | "rejected" | "expired";

export type ResumeState = "none" | "pending_resume" | "resumed" | "failed";

export interface GuardrailViolation {
  rule_id: string;
  severity: GuardrailSeverity | string;
  message?: string;
  action_id?: string;
}

export interface GuardrailResult {
  action_id?: string;
  evaluated_at?: string;
  passed: boolean;
  violations: GuardrailViolation[];
  final_action?: ActionTier | string;
  evaluation_latency_ms?: number;
}

export interface ExecutionResult {
  action_id: string;
  drive_id: string;
  proposed_action: ActionTier | string;
  success: boolean;
  compensating_action_triggered?: boolean;
  error?: string | null;
}

export interface ValidationResult {
  data_integrity_ok: boolean;
  service_continuity_ok: boolean;
  quorum_ok: boolean;
}

export interface PendingAction {
  action_id: string;
  drive_id: string;
  proposed_action: ActionTier | string;
  p_fail: number;
  guardrail_violations: GuardrailViolation[];
  fleet_snapshot_id: string;
  created_at: string;
  thread_id: string;
  status: ActionStatus | string;
  operator_id?: string | null;
  reason_code?: string | null;
  comment?: string | null;
  decided_at?: string | null;
  is_critical: boolean;
  guardrail_passed: boolean;
  resume_state: ResumeState | string;
  resume_error?: string | null;
  // Optional Phase 1 demo fixture display fields
  datacenter?: string;
  vault?: string;
  pod?: number;
  drive_model?: string;
  capacity_gb?: number;
  sla_remaining_minutes?: number;
}

export interface ActionDecisionRequest {
  operator_id: string;
  reason_code: string;
  comment?: string | null;
}

export interface ActionDecisionResponse {
  decision: PendingAction;
  resume_outcome: Record<string, unknown>;
}

export interface DecisionAuditRecord {
  decision_id?: string;
  action_id: string;
  drive_id?: string;
  date?: string;
  horizon_days?: number;
  timestamp?: string;
  proposed_action?: ActionTier | string;
  human_review_required?: boolean;
  human_decision?: string | null;
  override_reason_code?: string | null;
  execution_result?: ExecutionResult | null;
  validation_result?: ValidationResult | null;
  trust_score_provisional?: number | null;
  trust_score_final?: number | null;
  trust_resolved_at?: string | null;
  safety_violation?: boolean;
  guardrail_severity?: GuardrailSeverity | string;
  cycle_duration_seconds?: number;
  guardrail_result?: GuardrailResult | null;
  post_action_guardrail_result?: GuardrailResult | null;
  feature_explanations?: string[];
  // Optional Phase 1 demo fixture display fields
  operator_id?: string | null;
  datacenter?: string;
}

export interface TrustTrendPoint {
  action_id: string | null;
  timestamp: string | null;
  trust_score_provisional: number;
  trust_score_final: number | null;
}

/** Exact column names returned by `src/reliability/analytics.py::failure_rate_by_model_family`. */
export interface ModelFamilyFailureRate {
  model_family: string;
  drive_day_count: number;
  failure_count: number;
  failure_rate: number;
}

/** Shape of items in `GET /api/v1/fleet/state` and `GET /api/v1/predictions/latest`. */
export interface LiveFleetDrive {
  drive_id: string;
  p_fail: number;
  feature_confidence?: number;
  feature_maturity?: FeatureMaturity | string;
  stale_telemetry?: boolean;
  state?: DriveState | string;
  node_id?: string;
  replication_group_id?: string;
  as_of?: string;
  [key: string]: unknown;
}

export interface FleetStateResponse {
  fleet_snapshot_id: string;
  drives: LiveFleetDrive[];
}

export interface RunCycleRequest {
  thread_id?: string;
}

export interface RunCycleResponse {
  status: "completed" | "pending_review" | string;
  action_id?: string;
  cycle_duration_seconds: number;
  state: Record<string, unknown>;
}

export interface SmartCounters {
  reallocated_sector_count: number;
  current_pending_sector_count: number;
  offline_uncorrectable: number;
  reported_uncorrectable_errors: number;
  command_timeout: number;
  temperature_celsius: number;
}

export interface DriveTelemetryPoint {
  date: string;
  p_fail: number;
  feature_confidence: number;
  smart: SmartCounters;
}

/** Rich drive record used in Phase 1 demonstration fixtures. */
export interface DriveRecord {
  drive_id: string;
  drive_model: string;
  model_family: string;
  manufacturer: string;
  capacity_gb: number;
  drive_type: "HDD" | "SSD" | "UNKNOWN";
  state: DriveState;
  p_fail: number;
  recommended_tier: ActionTier;
  feature_confidence: number;
  feature_maturity: FeatureMaturity;
  stale_telemetry: boolean;
  days_since_last_telemetry: number;
  active_history_days: number;
  datacenter: string;
  vault: string;
  pod: number;
  slot: number;
  node_id: string;
  replication_group_id: string;
  tome_healthy_drives: number;
  tome_total_drives: number;
  tome_min_healthy: number;
  is_last_healthy_node_in_domain: boolean;
  quorum_ok_after_action: boolean;
  last_reported_at: string;
  smart: SmartCounters;
  top_contributing_features: string[];
  trajectory: DriveTelemetryPoint[];
}

export interface GuardrailRuleSpec {
  id: string;
  type: "prediction" | "hard_pre_action" | "soft_pre_action" | "operational" | "post_action";
  severity: "hard" | "soft";
  description: string;
  limit_label?: string;
}

export interface PodSummary {
  node_id: string;
  pod: number;
  total_drives: number;
  healthy_drives: number;
  at_risk_drives: number;
  protected_drives: number;
  failed_drives: number;
  is_last_healthy_node: boolean;
}

export interface VaultSummary {
  vault_id: string;
  failure_domain: string;
  pods_count: number;
  total_drives: number;
  at_risk_drives: number;
  active_drains: number;
  tomes_at_quorum_risk: number;
  pods: PodSummary[];
}

export interface DatacenterSummary {
  datacenter: string;
  region: string;
  total_drives: number;
  healthy_drives: number;
  warn_drives: number;
  protected_drives: number;
  review_drives: number;
  failed_drives: number;
  vaults: VaultSummary[];
}
