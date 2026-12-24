export type InvestigationStatus =
  | "SUPPORTED_HYPOTHESIS"
  | "LOW_CONFIDENCE"
  | "CONFLICTING_EVIDENCE"
  | "INSUFFICIENT_EVIDENCE"
  | "DATA_QUALITY_FAILURE"
  | "REQUIRES_HUMAN_REVIEW";

export interface IncidentItem {
  incident_id: string;
  source_dataset: string;
  source_case_id: string;
  system_id: string;
  environment: string;
  fault_type: string | null;
  ground_truth_service_id: string | null;
  available_modalities: string[];
  status: string;
  metadata_json: Record<string, unknown>;
  created_at_utc: string;
}

export interface EvidenceItem {
  evidence_id: string;
  incident_id: string;
  evidence_type: string;
  source_uri: string;
  exact_locator: string;
  service_ids: string[];
  summary: string;
  structured_facts: Record<string, unknown>;
  retrieval_method: string;
  retrieval_rank: number | null;
  relevance_score: number | null;
  trust_level: string;
  redacted: boolean;
  integrity_sha256: string | null;
}

export interface VerifiedClaim {
  claim_id: string;
  claim_text: string;
  claim_kind: "observation" | "model_prediction" | "derived_calculation" | "interpretation";
  cited_evidence_ids: string[];
  resolved_evidence_ids: string[];
  unresolved_evidence_ids: string[];
  contradicting_evidence_ids: string[];
  supported: boolean;
  issues: string[];
}

export interface RankedCandidate {
  rank: number;
  service_id: string;
  score: number;
  score_is_probability: boolean;
  model_id: string;
}

export interface DependencyEdge {
  caller_service_id: string;
  callee_service_id: string;
  edge_semantics: string;
  normal_call_count: number;
  faulty_call_count: number;
  source_ref: string;
}

export interface NodeTiming {
  node: string;
  duration_ms: number;
  status: string;
}

export interface InvestigationReport {
  investigation_id: string;
  incident_id: string;
  system_id: string;
  environment: string;
  time_window_start_utc: string | null;
  time_window_end_utc: string | null;
  summary: string;
  status: InvestigationStatus;
  abstention_reason: string | null;
  human_review_status: string;
  human_review_notes?: string;
  data_availability: string[];
  data_quality_warnings: string[];
  ranked_candidates: RankedCandidate[];
  timeline_events: Array<{
    ts_utc: string | null;
    kind: string;
    service_id?: string;
    score?: number;
    summary: string;
  }>;
  dependency_edges: DependencyEdge[];
  evidence_items: EvidenceItem[];
  historical_matches: EvidenceItem[];
  runbook_references: EvidenceItem[];
  verified_claims: VerifiedClaim[];
  sufficiency: {
    status: InvestigationStatus;
    top_candidate_service_id: string | null;
    top_candidate_score: number | null;
    margin_over_second: number | null;
    modalities_present: string[];
    supporting_signal_count: number;
    contradiction_count: number;
    reasons: string[];
  };
  read_only_next_checks: string[];
  provider_name: string;
  model_id: string;
  graph_version: string;
  created_at_utc: string;
  node_timings: NodeTiming[];
  errors: string[];
  warnings: string[];
}

export interface InvestigationSummary {
  investigation_id: string;
  incident_id: string;
  status: InvestigationStatus;
  top_candidate_service_id: string | null;
  top_candidate_score: number | null;
  graph_version: string;
  model_id: string;
  created_at_utc: string;
}

export interface SystemStatus {
  status: string;
  timestamp_utc: string;
  incidents_indexed: number;
  investigations_stored: number;
  feedback_entries: number;
  runbook_chunks: number;
  historical_chunks: number;
  postmortem_chunks?: number;
  prod_ranker_loaded?: boolean;
  prod_ranker_version?: string;
  multimodal_features_loaded: boolean;
  experiments_available: number;
  remote_llm_enabled: boolean;
  auth_mode: string;
  role: string;
}

export interface ExperimentIndexItem {
  model_id: string;
  path: string;
  sha256: string;
  generated_at_utc: string | null;
  dataset: string | null;
  incident_count: number | null;
  runtime_seconds?: number | null;
}