/** The three kinds of telemetry, always in this order and always in these colours. */
export const SIGNALS = [
  { id: "metrics", name: "Metrics", color: "#22d8cc" },
  { id: "logs", name: "Logs", color: "#b9e53c" },
  { id: "traces", name: "Traces", color: "#b77cff" },
] as const;

export type Signal = (typeof SIGNALS)[number]["id"];

/** Which signal an event or evidence kind such as `metrics_anomaly` or `log_anomaly` belongs to. */
export function signalOf(kind: string): Signal | null {
  const k = kind.toLowerCase();
  if (k.includes("metric")) return "metrics";
  if (k.includes("log")) return "logs";
  if (k.includes("trace") || k.includes("span")) return "traces";
  return null;
}

/**
 * The strongest finding of 95 out of 100 healthy periods stays below these scores (measured in
 * `exp_contradiction_calibration_v1` on RE2, 95% quantile). Metric scores grow with the length of the
 * period that is looked at, so no such limit fits every incident.
 */
const HEALTHY: Record<Signal, number> = { metrics: 0, logs: 0.2238, traces: 0.3777 };

/** Whether a finding is stronger than what healthy systems show too. */
export const standsOut = (signal: Signal, score: number) => Math.abs(score) > HEALTHY[signal];

/**
 * What a finding means, in plain words. Metrics are scored by how far they left their normal level
 * (CUSUM), logs by the share of error lines that came on top or by how much their messages changed,
 * traces by the logarithm of how much slower the 95th percentile became.
 */
export function plainFinding(signal: Signal, score: number, summary: string): string {
  if (signal === "metrics") return `Left its normal level, change score ${Math.round(score).toLocaleString("en-GB")}`;
  if (signal === "traces") {
    const times = Math.exp(score);
    if (times > 0.95 && times < 1.05) return "Slow requests take as long as before";
    return `Slow requests take ${times.toFixed(1)} times as long as before`;
  }
  const changed = /JSD=([\d.]+)/.exec(summary);
  const errors = /delta=([+-]?[\d.]+)/.exec(summary);
  const points = errors ? Number(errors[1]) * 100 : 0;
  const parts = [
    changed && (Number(changed[1]) < 0.01 ? "Messages hardly changed" : `Messages changed by ${Number(changed[1]).toFixed(2)} on a scale from 0 to 1`),
    (points > 0 || !changed) && errors && `${changed ? "error" : "Error"} lines up by ${points.toFixed(points < 10 ? 1 : 0)} percentage points`,
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(", ") : summary;
}
