/**
 * FastAPI service client for `src/api/main.py` via Vite's `/api` proxy -> `http://127.0.0.1:8000`.
 *
 * Read-only connectivity and snapshot fetching NEVER call `POST /api/v1/agent/run-cycle`.
 * Mutations (`runCycle`, `approveAction`, `rejectAction`, `retryResume`) are only invoked
 * on deliberate user interactions.
 */

import type {
  ActionDecisionRequest,
  ActionDecisionResponse,
  DecisionAuditRecord,
  FleetStateResponse,
  GuardrailViolation,
  LiveFleetDrive,
  ModelFamilyFailureRate,
  PendingAction,
  RunCycleRequest,
  RunCycleResponse,
  TrustTrendPoint,
} from "../types/console";

export type DataSourceMode = "live_api" | "demo_fixture";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Network request failed";
    throw new ApiError(0, `Cannot reach local FastAPI backend (${message}).`);
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status} ${response.statusText}`.trim();
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") {
        detail = payload.detail;
      } else if (Array.isArray(payload.detail)) {
        detail = payload.detail
          .map((item) =>
            typeof item === "object" && item !== null && "msg" in item
              ? String((item as { msg: unknown }).msg)
              : JSON.stringify(item)
          )
          .join("; ");
      }
    } catch {
      // keep status text fallback
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export interface LiveApiSnapshot {
  fleetState: FleetStateResponse | null;
  fleetNotReportedReason: string | null;
  predictions: LiveFleetDrive[];
  pendingActions: PendingAction[];
  decisions: DecisionAuditRecord[];
  trustTrend: TrustTrendPoint[];
  guardrailViolations: GuardrailViolation[];
  horizonDays: number | null;
  modelFamilyFailureRates: ModelFamilyFailureRate[];
}

export const consoleApi = {
  runCycle(body: RunCycleRequest = { thread_id: "default-fleet" }): Promise<RunCycleResponse> {
    return requestJson<RunCycleResponse>("/api/v1/agent/run-cycle", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  getFleetState(): Promise<FleetStateResponse> {
    return requestJson<FleetStateResponse>("/api/v1/fleet/state");
  },

  /**
   * Mirrors `src/dashboards/app.py::_get("/api/v1/fleet/state", empty_on_404=True)`:
   * `404` means the backend is healthy and reachable, just no cycle has run yet.
   */
  async getFleetStateOrEmpty(): Promise<{
    fleetState: FleetStateResponse | null;
    notReportedReason: string | null;
  }> {
    try {
      const fleetState = await consoleApi.getFleetState();
      return { fleetState, notReportedReason: null };
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        return { fleetState: null, notReportedReason: err.detail };
      }
      throw err;
    }
  },

  getLatestPredictions(): Promise<{ predictions: LiveFleetDrive[] }> {
    return requestJson("/api/v1/predictions/latest");
  },

  getPendingActions(): Promise<{ actions: PendingAction[] }> {
    return requestJson("/api/v1/actions/pending");
  },

  approveAction(actionId: string, body: ActionDecisionRequest): Promise<ActionDecisionResponse> {
    return requestJson<ActionDecisionResponse>(
      `/api/v1/actions/${encodeURIComponent(actionId)}/approve`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    );
  },

  rejectAction(actionId: string, body: ActionDecisionRequest): Promise<ActionDecisionResponse> {
    return requestJson<ActionDecisionResponse>(
      `/api/v1/actions/${encodeURIComponent(actionId)}/reject`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    );
  },

  retryResume(actionId: string): Promise<ActionDecisionResponse> {
    return requestJson<ActionDecisionResponse>(
      `/api/v1/actions/${encodeURIComponent(actionId)}/retry-resume`,
      {
        method: "POST",
      }
    );
  },

  getAuditDecisions(): Promise<{ decisions: DecisionAuditRecord[] }> {
    return requestJson("/api/v1/audit/decisions");
  },

  getAuditExportUrl(format: "csv" | "parquet" = "csv"): string {
    return `${API_BASE}/api/v1/audit/decisions/export?format=${format}`;
  },

  getFailureRateByModelFamily(horizonDays?: number): Promise<{
    horizon_days: number;
    failure_rate_by_model_family: ModelFamilyFailureRate[];
  }> {
    const query = horizonDays !== undefined ? `?horizon_days=${horizonDays}` : "";
    return requestJson(`/api/v1/analytics/failure-rate-by-model-family${query}`);
  },

  getTrustTrend(): Promise<{ trust_trend: TrustTrendPoint[] }> {
    return requestJson("/api/v1/reliability/trust-trend");
  },

  getGuardrailViolations(): Promise<{ violations: GuardrailViolation[] }> {
    return requestJson("/api/v1/guardrails/violations");
  },

  /**
   * Safe, strictly read-only snapshot across all GET endpoints.
   * Never calls `POST /api/v1/agent/run-cycle`.
   */
  async fetchReadOnlySnapshot(): Promise<LiveApiSnapshot> {
    const [
      fleetRes,
      predictionsRes,
      pendingRes,
      decisionsRes,
      trustRes,
      violationsRes,
      familyRes,
    ] = await Promise.all([
      consoleApi.getFleetStateOrEmpty(),
      consoleApi.getLatestPredictions(),
      consoleApi.getPendingActions(),
      consoleApi.getAuditDecisions(),
      consoleApi.getTrustTrend(),
      consoleApi.getGuardrailViolations(),
      consoleApi.getFailureRateByModelFamily(),
    ]);

    return {
      fleetState: fleetRes.fleetState,
      fleetNotReportedReason: fleetRes.notReportedReason,
      predictions: predictionsRes.predictions ?? [],
      pendingActions: pendingRes.actions ?? [],
      decisions: decisionsRes.decisions ?? [],
      trustTrend: trustRes.trust_trend ?? [],
      guardrailViolations: violationsRes.violations ?? [],
      horizonDays: familyRes.horizon_days ?? null,
      modelFamilyFailureRates: familyRes.failure_rate_by_model_family ?? [],
    };
  },
};
