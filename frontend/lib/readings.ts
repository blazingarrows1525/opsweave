/** The inputs of the ranker in plain words. Their definitions are in `src/opsweave/{metrics,logs,traces,fusion}`. */
const READINGS: Record<string, string> = {
  cusum_max: "Largest lasting shift in a metric",
  cusum_mean: "Average lasting shift of its metrics",
  ewma_max: "Largest smoothed jump in a metric",
  ewma_mean: "Average smoothed jump of its metrics",
  robust_z_max: "Highest peak in a metric",
  robust_z_mean: "Average peak of its metrics",
  robust_z_faulty_mean_max: "Highest average level after the alert",
  iforest_score: "How odd its metrics look together",
  faulty_tp_rate: "Share of unusual readings after the alert",
  normal_fp_rate: "Share of unusual readings before the alert",
  min_detection_delay_s: "Seconds until the first unusual reading",
  has_detection: "Has an unusual reading",
  has_metrics: "Has metrics",
  has_logs: "Has logs",
  has_traces: "Has traces",
  missing_ratio_mean: "Share of missing readings",
  n_metrics: "Number of metrics",
  rz_cpu: "Peak in processor use",
  rz_mem: "Peak in memory use",
  rz_load: "Peak in load",
  rz_error: "Peak in errors",
  rz_workload: "Peak in the number of requests",
  rz_latency: "Peak in response time",
  rz_latency_50: "Peak in the typical response time",
  rz_latency_90: "Peak in slow response times",

  log_entropy_delta: "Change in the variety of messages",
  log_err_fault_rate: "Share of error lines after the alert",
  log_err_norm_rate: "Share of error lines before the alert",
  log_err_rate_delta: "Rise in error lines",
  log_fault_count: "Log lines after the alert",
  log_norm_count: "Log lines before the alert",
  log_template_jsd: "Change in the kinds of messages",
  log_unique_unseen_templates: "Kinds of messages never seen before",
  log_unseen_template_ratio: "Share of messages never seen before",
  log_vol_log_ratio: "Change in the amount of logs",
  log_peer_drop_frac: "Share of its logs lost, beyond the usual loss",
  log_excess_drop_log: "Drop in its logs, beyond the usual drop",
  log_drop_z: "How unlikely the drop in its logs is",

  trace_error_rate_delta: "Rise in failed requests",
  trace_error_rate_faulty: "Share of failed requests after the alert",
  trace_error_rate_norm: "Share of failed requests before the alert",
  trace_fault_spans: "Requests after the alert",
  trace_norm_spans: "Requests before the alert",
  trace_leaf_error_ratio: "Share of errors that start in it",
  trace_p95_log_ratio: "Slowdown of its slowest requests",
  trace_self_p95_log_ratio: "Slowdown of its own work",
  trace_self_rz_peak: "Peak in the time of its own work",
  trace_peer_drop_frac: "Share of its requests lost, beyond the usual loss",
  trace_excess_drop_log: "Drop in its requests, beyond the usual drop",
  trace_drop_z: "How unlikely the drop in its requests is",
  trace_slowest_span_share: "How often it was the slowest part of a request",

  topo_in_degree: "Services that call it",
  topo_out_degree: "Services it calls",
  topo_down_cusum_max: "Largest shift in the services it calls",
  topo_down_self_rz_max: "Peak in the work of the services it calls",
  topo_down_log_jsd_max: "Change in the messages of the services it calls",
  topo_cusum_excess_over_down: "Its shift compared with the services it calls",
  topo_self_rz_excess_over_down: "Its work compared with the services it calls",
  topo_edge_in_p95_log_ratio: "Slowdown of calls to it",
  topo_edge_out_p95_log_ratio: "Slowdown of its calls to others",
  topo_edge_in_minus_out_lr: "Slowdown of calls to it compared with its own calls",
  topo_edge_in_err_delta: "Rise in failed calls to it",
  topo_edge_out_err_delta: "Rise in its failed calls to others",
};

/** The same reading, compared with the other services of the incident. */
const COMPARED: Record<string, string> = {
  _rel_max: "compared with the strongest service",
  _rel_z: "compared with the average service",
  _rank_pct: "rank among all services",
};

/** `cusum_max_rel_z` as `Largest lasting shift in a metric, compared with the average service`. */
export function readingName(input: string): string {
  if (READINGS[input]) return READINGS[input];
  const suffix = Object.keys(COMPARED).find((s) => input.endsWith(s));
  const base = suffix && READINGS[input.slice(0, -suffix.length)];
  return base ? `${base}, ${COMPARED[suffix]}` : input;
}
