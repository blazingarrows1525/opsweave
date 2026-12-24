import { words } from "@/lib/format";
import uploads from "@/public/demo/upload_facts.json";
import type { InvestigationReport } from "@/types/api";

/** The reasons and warnings the backend sends as codes, in plain words. They are made in `src/opsweave/{verification,agents,llm}`. */
const PLAIN: Array<[RegExp, (...found: string[]) => string]> = [
  // why it holds back
  [/^top_score_below_threshold:([\d.]+)<([\d.]+)$/, (score, needed) => `The first service scores ${two(score)} and needs ${two(needed)}.`],
  [/^margin_below_threshold:([\d.]+)<([\d.]+)$/, (lead, needed) => `The first service leads the second by only ${two(lead)} and needs a lead of ${two(needed)}.`],
  [/^quiet_metrics_calibrated_score_below_threshold:([\d.]+)<=([\d.]+)$/, (score, needed) => `The metrics look as they do in healthy systems. The first service then needs more than ${two(needed)} and scores ${two(score)}.`],
  [/^metrics_within_healthy_range:[\d.]+<=[\d.]+$/, () => "The metrics look as they do in healthy systems."],
  [/^contradictions=(\d+)$/, (n) => (n === "1" ? "One finding contradicts the others." : `${n} findings contradict each other.`)],
  [/^critical_data_quality_failure$/, () => "The data is missing or too damaged to analyse."],
  [/^missing_candidates_or_insufficient_modalities$/, () => "There are too few signals to compare the services."],
  [/^workflow_aborted_before_gate$/, () => "The analysis stopped before the evidence was weighed."],
  [/^rejected_by_analyst$/, () => "A person rejected the answer."],
  // what to know about the data
  [/^metrics_within_healthy_range:.*:conclusion_rests_on_logs_and_traces$/, () => "The metrics look as they do in healthy systems, so the answer rests on the logs and traces."],
  [/^no_telemetry_modalities_available$/, () => "No metrics, logs or traces could be read."],
  [/^high_missing_ratio:([\d.]+)$/, (share) => `${Math.round(Number(share) * 100)}% of the metric readings are missing.`],
  [/^incident_exceedance_unavailable:/, () => "The metrics could not be compared with healthy systems, so a false alarm is more likely."],
  [/^ollama_output_safety_fallback:/, () => "The language model suggested something unsafe. Its text was dropped and the standard text is shown."],
  [/^ollama_unavailable_fallback:/, () => "The language model could not be reached, so the standard text is shown."],
];

const two = (n: string) => Number(n).toFixed(2);

function plain(code: string): string {
  for (const [pattern, say] of PLAIN) {
    const found = pattern.exec(code);
    if (found) return say(...found.slice(1));
  }
  return words(code);
}

const SECOND_CHECK = "decoupled_confidence_gate:";

/** `abstention_reason` as sentences. The backend joins several reasons with a semicolon. */
export function holdsBack(reason: string): string[] {
  return reason.split("; ").map((code) =>
    code.startsWith(SECOND_CHECK) ? `A second model, which only judges how sure the answer is, was not convinced. ${plain(code.slice(SECOND_CHECK.length))}` : plain(code),
  );
}

const SHORT_BASELINE = /^short_baseline_warning:baseline_s=([\d.]+)</;

/** What the backend noticed about the data of a report. `baseline` is in seconds, and only there when it was short. */
export function dataNotes(report: InvestigationReport): { disagreements: string[]; baseline?: number; notes: string[] } {
  const all = [...new Set([...report.warnings, ...report.data_quality_warnings])];
  const short = all.map((w) => SHORT_BASELINE.exec(w)).find(Boolean);
  return {
    disagreements: all.filter((w) => w.includes("ADR-0012")),
    baseline: short ? Number(short[1]) : undefined,
    notes: all.filter((w) => !w.includes("ADR-0012") && !SHORT_BASELINE.test(w)).map(plain),
  };
}

/** `105` as `1 minute 45 seconds`. */
export function duration(seconds: number): string {
  const total = Math.round(seconds);
  const part = (n: number, unit: string) => (n ? `${n} ${unit}${n === 1 ? "" : "s"}` : "");
  return [part(Math.floor(total / 60), "minute"), part(total % 60, "second")].filter(Boolean).join(" ") || "no time at all";
}

/** How often uploads of healthy systems were blamed in tests. The two figures come from different systems, so they do not show the effect of time alone. */
export const UPLOAD_ALARMS =
  `In tests on healthy systems, OpsWeave wrongly blamed a service in ${uploads.long.blamed} of ${uploads.long.windows} recordings with ${uploads.long.minutes} minutes before the alert, ` +
  `and in ${uploads.short.blamed} of ${uploads.short.windows} recordings of other systems with only ${uploads.short.minutes} minutes.`;
