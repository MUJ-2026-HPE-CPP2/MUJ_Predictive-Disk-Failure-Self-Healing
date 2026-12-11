export type Costs = {
  currency: string;
  failure_cost: number;
  p_save: number;
  action_cost: Record<"warn" | "cordon" | "migrate" | "drain", number>;
};

export type Tour = { date: string; title: string; text: string };

export type Meta = {
  title: string;
  created: string;
  git_sha: string | null;
  scorer: string;
  model_dir: string;
  sample: boolean;
  bundle_dir: string;
  scores_available: boolean;
  dates: string[];
  thresholds: Record<string, number>;
  settings: Record<string, unknown>;
  costs: Costs;
  state_codes: Record<string, number>;
  state_labels: Record<string, string>;
  state_colors: Record<string, string>;
  risk_levels: Record<string, string>;
  risk_ramp: Record<string, string>;
  event_style: Record<string, { icon: string; headline: string; color: string }>;
  legend: { label: string; color: string }[];
  tour: Tour[];
  spotlights: { drive_id: string; reason: string; date: string }[];
  summary: Record<string, number>;
  n_drives: number;
};

export type Topology = {
  n: number;
  datacenters: { name: string; drives: number; vaults: string[] }[];
  vaults: string[];
  models: string[];
  drive_id: string[];
  dc: number[];
  vault: number[];
  pod: number[];
  slot: number[];
  model: number[];
  capacity_tb: (number | null)[];
  pods_per_vault: number;
  slots_per_pod: number;
};

export type FeedItem = {
  icon: string;
  headline: string;
  color: string;
  drive: string;
  date: string;
  meta: string;
  detail: string;
  kind: string;
  drive_idx: number;
  rules: string | null;
};

export type Kpis = Record<string, number | null | string>;

export type Day = {
  index: number;
  date: string;
  kpis: Kpis;
  prev_kpis: Kpis | null;
  unplanned: number;
  risk: [number, number, number | null][];
  feed: FeedItem[];
  warns: number;
  event_counts: Record<string, number>;
  rings: { drive_idx: number; color: string }[];
  toasts: { icon: string; text: string }[];
  failure_mix: Record<string, number>;
  failed_so_far: number[];
};

export type Timeline = {
  dates: string[];
  reactive: number[];
  agent: number[];
  savings: number[];
  prevented: number[];
  unplanned: number[];
  false_alarm: number[];
  failures: number[];
  risk_by_level: Record<string, number[]>;
};

export type Results = {
  index: number;
  date: string;
  agent: Record<string, number | null>;
  reactive: Record<string, number>;
  breakdown: {
    failures: number;
    prevented: number;
    unplanned: number;
    false_alarms: number;
    actions: Record<string, number>;
    action_spend: Record<string, number>;
    reactive: number;
    residual: number;
    unplanned_cost: number;
    agent: number;
    savings: number;
    failure_cost: number;
    p_save: number;
  };
  failure_mix: Record<string, number>;
  costs: Costs;
  guardrail_stops: Record<string, number>;
};

export type ModelCard = {
  name: string;
  folder: string;
  horizon_days: number;
  windows: Record<string, string>;
  features: number;
  stage1: { kind: string; trees: number; candidate_threshold: number; candidate_recall: number | null };
  stage2: { kind: string; weight: number; trees: number | null }[];
  validation_drive_ap: number | null;
  tiers: Record<string, number>;
  top_features: { name: string; share: number; label: string }[];
};

export type SmartAttr = { name: string; smart_id: number | null; label: string };

export type ModelInfo = {
  card: ModelCard | null;
  card_source: string;
  smart: {
    error_counters: SmartAttr[];
    context: SmartAttr[];
    windows_days: number[];
    context_delta_windows_days: number[];
    source: string;
  };
  thresholds: Record<string, number>;
  thresholds_source: string;
};

export type Guardrails = {
  rules: { id: string; type: string; severity: string; description: string; params: Record<string, unknown> }[];
  stops_so_far: Record<string, number>;
  source: string;
};

export type PipelineStep = {
  key: string;
  status: string;
  text: string;
  data?: Record<string, number | null> | null;
  source?: string | null;
  score?: number | null;
  bucket?: number;
  events?: Record<string, unknown>[];
};

export type DriveDetail = {
  drive: {
    drive_id: string;
    drive_idx: number;
    datacenter: string;
    vault: string;
    pod: number;
    slot: number;
    drive_model: string | null;
    capacity_gb: number | null;
  };
  date: string;
  state: string;
  state_label: string;
  score: number | null;
  bucket: number;
  level: string;
  smart: Record<string, number | null> | null;
  today: Record<string, unknown>[];
  history: { date: string; kind: string; tier: string | null; p_fail: number | null; lead_days: number | null; rules: string | null; detail: string | null }[];
  pipeline: PipelineStep[];
  series: Record<string, number | string | null>[];
};
