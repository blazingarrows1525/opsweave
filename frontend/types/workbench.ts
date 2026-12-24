/** What the backend sends for `/diff`, `/verify` and `/doctor`, and the bundled examples of the Evidence Gate page. */

export type Mode = "balanced" | "strict";

export interface MetricDelta {
  service: string;
  metric: string;
  before_median: number;
  after_median: number;
  ratio: number | null;
  delta: number;
  exceedance_rate: number;
  max_robust_z: number;
  before_points: number;
  after_points: number;
}

export interface ServiceFacts {
  service: string;
  regressed: boolean;
  /** Every sign that crossed its limit, such as `trace_p95_ratio:3.31x>=2.35x`. */
  reasons: string[];
  metric_exceedance_rate: number;
  log_before_count: number;
  log_after_count: number;
  log_err_before: number;
  log_err_after: number;
  log_err_delta: number;
  log_template_jsd: number;
  log_peer_drop_frac: number;
  trace_before_count: number;
  trace_after_count: number;
  trace_p50_before_ms: number | null;
  trace_p50_after_ms: number | null;
  trace_p95_before_ms: number | null;
  trace_p95_after_ms: number | null;
  trace_p95_ratio: number | null;
  trace_err_before: number;
  trace_err_after: number;
  trace_err_delta: number;
  trace_peer_drop_frac: number;
  hard_silent: boolean;
  metrics: MetricDelta[];
}

export interface DiffEvidence {
  evidence_id: string;
  service: string;
  modality: "metrics" | "logs" | "traces" | "silence";
  summary: string;
  sha256: string;
}

export interface DiffReport {
  system_id: string;
  verdict: "PASS" | "REGRESS" | "WAIT";
  verdict_reasons: string[];
  baseline_duration_s: number | null;
  after_duration_s: number | null;
  hard_silent_service: string | null;
  disagreements: string[];
  warnings: string[];
  services: ServiceFacts[];
  evidence: DiffEvidence[];
  is_causal: false;
  /** Missing in answers from backends that do not know the setting yet. */
  mode?: Mode;
}

export type FindingKind =
  | "NUMERIC_CONTRADICTION"
  | "UNSUPPORTED_NUMBER"
  | "CAUSAL_OVERCLAIM"
  | "SILENT_SERVICE_BLIND_SPOT"
  | "SIGNAL_DISAGREEMENT"
  | "SHORT_BASELINE_CONTEXT";

export interface ClaimFinding {
  kind: FindingKind;
  severity: "HIGH" | "MEDIUM" | "INFO";
  /** Counted from 1; `null` when the finding is about the whole draft. */
  line: number | null;
  service: string | null;
  excerpt: string;
  message: string;
  observed_values: number[];
}

export interface VerifyReport {
  verdict: "PASS" | "NEEDS_REVISION" | "BLOCKED";
  services_checked: string[];
  claims_checked: number;
  findings: ClaimFinding[];
  diff_verdict: DiffReport["verdict"];
  hard_silent_service: string | null;
  is_causal: false;
}

export interface DoctorFinding {
  check: string;
  severity: "CRITICAL" | "WARN" | "INFO";
  target: string;
  summary: string;
  remediation: string;
}

export interface DoctorReport {
  system_id: string;
  verdict: "HEALTHY" | "WARNINGS" | "CRITICAL";
  health_score: number;
  modalities_present: string[];
  services_audited: string[];
  duration_by_modality_s: Record<string, number>;
  findings: DoctorFinding[];
}

export interface Limits {
  exceedance: number;
  log_shift: number;
  p95_ratio: number;
  trace_errors: number;
  log_errors: number;
  calls_lost: number;
}

export interface Example {
  id: string;
  name: string;
  line: string;
  /** A wrong draft, the same with its numbers corrected, and one worded with care. */
  drafts: [string, string, string];
  reports: Record<Mode, DiffReport>;
}

export interface PastIncident {
  incident_id: string;
  title: string;
  service: string;
  fix: string;
  summary: string;
  symptoms: string[];
  /** The Markdown file that `opsweave remember` writes. */
  file: string;
}

/** `public/demo/workbench.json`, written by `scripts/export_workbench_demo.py`. */
export interface Workbench {
  thresholds: Record<Mode, Limits>;
  examples: Example[];
  checkups: Array<{ id: string; name: string; line: string; report: DoctorReport }>;
  memory: {
    records: PastIncident[];
    queries: Array<{ id: string; name: string; symptoms: string[]; matches: Array<{ incident_id: string; score: number; shared_symptoms: string[] }> }>;
    measured: { n: number; faults: number; hit_at_1: number; hit_at_3: number; random_at_1: number; random_at_3: number };
  };
  commands: Record<"diff" | "diff_files" | "verify" | "doctor" | "remember" | "similar" | "calibrate" | "calibrated" | "mcp", string>;
}
