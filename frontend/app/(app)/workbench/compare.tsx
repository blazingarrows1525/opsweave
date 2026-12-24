"use client";

import { useState } from "react";
import { CopyButton, Snippet } from "@/components/copy";
import type { Face } from "@/components/drum";
import { Ledger, Meter, type Column } from "@/components/ledger";
import { Choice, Plate, StateBanner } from "@/components/ui";
import { count, percent, words } from "@/lib/format";
import { POLICY, TESTED_ON, useAnswer, useCalibration, type Fired, type Source } from "@/lib/workbench";
import type { DiffEvidence, DiffReport, Limits, MetricDelta, Mode, ServiceFacts, Workbench } from "@/types/workbench";
import { Answered, SourcePicker, VerdictBar } from "./parts";

const FACES: readonly [Face, Face, Face] = [
  { id: "REGRESS", name: "Regressed", tone: "bad" },
  { id: "WAIT", name: "Wait", tone: "warn" },
  { id: "PASS", name: "Pass", tone: "ok" },
];
const MODES = [
  { id: "balanced", name: "Balanced" },
  { id: "strict", name: "Strict" },
] as const;

const times = (v: number, digits = 2) => `${v.toFixed(digits)}x`;
const points = (share: number) => `${share >= 0 ? "+" : ""}${(share * 100).toFixed(1)} points`;
const number = (v: number) => {
  const digits = Math.abs(v) < 1000 ? 2 : 0;
  return v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
};

/** The signs the backend found in a service, by the first word it gives them. */
function signs(s: ServiceFacts, limits: Limits): string[] {
  const text: Record<string, string> = {
    metric_exceedance: `${percent(s.metric_exceedance_rate, 0)} of its readings are out of their usual range. The limit is ${percent(limits.exceedance, 0)}.`,
    log_error_rate_delta: `Errors in its logs went from ${percent(s.log_err_before, 0)} to ${percent(s.log_err_after, 0)} of all lines. The limit is ${points(limits.log_errors)}.`,
    log_template_shift_jsd: `Its log lines read differently than before: a shift of ${s.log_template_jsd.toFixed(2)}. The limit is ${limits.log_shift.toFixed(2)}.`,
    trace_p95_ratio: `Its slowest calls take ${times(s.trace_p95_ratio ?? 1)} as long. The limit is ${times(limits.p95_ratio)}.`,
    trace_error_rate_delta: `Failed calls went from ${percent(s.trace_err_before, 0)} to ${percent(s.trace_err_after, 0)}. The limit is ${points(limits.trace_errors)}.`,
    hard_silent_service_span_drop: `It went silent: ${count(s.trace_before_count, "call")} before, ${s.trace_after_count} after, while the others carried on.`,
  };
  return s.reasons.map((r) => text[r.split(/[:>]/)[0]] ?? r);
}

function state(s: ServiceFacts): { name: string; tone: string; rank: number } {
  if (s.hard_silent) return { name: "Went silent", tone: "chip-bad", rank: 3 };
  if (s.regressed) return { name: "Regressed", tone: "chip-bad", rank: 2 };
  if (s.reasons.length > 0) return { name: "One sign only", tone: "chip-warn", rank: 1 };
  return { name: "As before", tone: "chip-ok", rank: 0 };
}

/** The columns with the limits of the chosen setting drawn into them. */
function serviceColumns(limits: Limits, services: ServiceFacts[]): Array<Column<ServiceFacts>> {
  const slowest = Math.max(limits.p95_ratio * 1.3, ...services.map((s) => s.trace_p95_ratio ?? 0));
  const errors = Math.max(limits.log_errors * 3, ...services.map((s) => s.log_err_delta));
  // the backend does not judge fewer lines or calls than these
  const lines = (s: ServiceFacts, n: number) => Math.min(s.log_before_count, s.log_after_count) >= n;
  const p95 = (s: ServiceFacts) => (Math.min(s.trace_before_count, s.trace_after_count) >= 15 ? s.trace_p95_ratio : null);
  const wording = (s: ServiceFacts) => (lines(s, 30) ? s.log_template_jsd : null);
  const failing = (s: ServiceFacts) => (s.log_after_count >= 15 ? s.log_err_delta : null);
  const readings = (s: ServiceFacts) => (s.metrics.length > 0 ? s.metric_exceedance_rate : null);
  const lost = (s: ServiceFacts) => (s.trace_before_count > 0 ? s.trace_peer_drop_frac : null);
  return [
    { id: "service", name: "Service", value: (s) => s.service, show: (s) => s.service },
    { id: "state", name: "Verdict", value: (s) => state(s).rank, show: (s) => <span className={`chip ${state(s).tone}`}>{state(s).name}</span> },
    { id: "metrics", name: "Readings out of range", value: readings, show: (s) => <Meter value={readings(s)} text={percent(s.metric_exceedance_rate, 0)} max={1} limit={limits.exceedance} /> },
    { id: "errors", name: "More errors in logs", value: failing, show: (s) => <Meter value={failing(s)} text={points(s.log_err_delta)} max={errors} limit={limits.log_errors} none="too few lines" /> },
    { id: "wording", name: "Logs read differently", value: wording, show: (s) => <Meter value={wording(s)} text={s.log_template_jsd.toFixed(2)} max={1} limit={limits.log_shift} none="too few lines" /> },
    { id: "slowest", name: "Slowest calls (p95)", value: p95, show: (s) => <Meter value={p95(s)} text={times(s.trace_p95_ratio ?? 0)} max={slowest} limit={limits.p95_ratio} none="too few calls" /> },
    { id: "lost", name: "Calls missing", value: lost, show: (s) => <Meter value={lost(s)} text={percent(s.trace_peer_drop_frac, 0)} max={1} limit={limits.calls_lost} none="no calls" /> },
  ];
}

const METRICS: ReadonlyArray<Column<MetricDelta>> = [
  { id: "metric", name: "Service and metric", value: (m) => `${m.service} ${words(m.metric)}`, show: (m) => (<><span>{m.service}</span> <span className="font-normal text-ops-text">{words(m.metric).toLowerCase()}</span></>) },
  { id: "before", name: "Before", value: (m) => m.before_median, show: (m) => number(m.before_median) },
  { id: "after", name: "After", value: (m) => m.after_median, show: (m) => number(m.after_median) },
  { id: "ratio", name: "After against before", value: (m) => m.ratio, show: (m) => (m.ratio === null ? <span className="text-ops-muted">was zero</span> : times(m.ratio)) },
  { id: "out", name: "Readings out of range", value: (m) => m.exceedance_rate, show: (m) => <Meter value={m.exceedance_rate} text={percent(m.exceedance_rate, 0)} max={1} /> },
  { id: "jump", name: "Largest jump, in usual spreads", value: (m) => m.max_robust_z, show: (m) => m.max_robust_z.toFixed(1) },
];

const KINDS: Record<DiffEvidence["modality"], string> = { metrics: "Metrics", logs: "Logs", traces: "Traces", silence: "Silence" };

/** Under a row of the table: what was found in the service, and the records behind it. */
function Behind({ service, evidence, limits, needed }: { service: ServiceFacts; evidence: DiffEvidence[]; limits: Limits; needed: number }) {
  const found = signs(service, limits);
  return (
    <div className="space-y-4 text-left">
      {found.length === 0 ? (
        <p className="text-ops-muted">Nothing here crosses a limit.</p>
      ) : (
        <>
          <ul className="list-disc space-y-1 pl-5 leading-relaxed marker:text-ops-muted">
            {found.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
          {!service.regressed && <p className="text-ops-warn">One sign is not enough for this setting, which asks for {needed}.</p>}
        </>
      )}
      <p className="text-ops-muted">
        {count(service.trace_before_count, "call")} and {count(service.log_before_count, "log line")} before, {count(service.trace_after_count, "call")} and {count(service.log_after_count, "log line")} after.
      </p>
      {evidence.length > 0 && (
        <details className="drawer">
          <summary>
            <span className="font-semibold text-ops-lamp">{count(evidence.length, "record")} with fingerprints</span>
          </summary>
          <ul className="space-y-3 px-4 pb-4 sm:px-5">
            {evidence.map((e) => (
              <li key={e.evidence_id} className="well px-4 py-3">
                <p>
                  <b className="font-semibold text-ops-lamp">{KINDS[e.modality]}</b> {e.summary}
                </p>
                <div className="mt-2 flex items-center justify-between gap-4">
                  <p className="min-w-0 break-all font-mono text-[0.72rem] leading-relaxed text-ops-muted">SHA-256 {e.sha256}</p>
                  <CopyButton text={e.sha256} what={`the fingerprint of ${e.evidence_id}`} />
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** How often a setting spoke up in one set of recordings. The mark is the other setting. */
function Tested({ name, result }: { name: string; result: { now: Fired; then: Fired } | null }) {
  return (
    <div className="tabular-nums">
      <p className="text-[0.84rem] text-ops-muted">{name}</p>
      {result ? (
        <>
          <p>
            {percent(result.now.rate)} <span className="text-ops-muted">({result.now.fired} of {result.now.n})</span>
          </p>
          <span className="relative mt-1.5 block h-[7px] rounded bg-white/10" aria-hidden="true">
            <i className="absolute inset-y-0 left-0 rounded bg-[#4d9bff] transition-[width] duration-500 motion-reduce:transition-none" style={{ width: percent(result.now.rate) }} />
            <b className="absolute -inset-y-[3px] w-[2px] bg-ops-lamp transition-[left] duration-500 motion-reduce:transition-none" style={{ left: `calc(${percent(result.then.rate)} - 1px)` }} />
          </span>
        </>
      ) : (
        <p className="text-ops-muted">not measured</p>
      )}
    </div>
  );
}

/** How a setting did on recorded incidents and on healthy systems. The other setting is the mark on each bar. */
function Strictness({ mode, limits }: { mode: Mode; limits: Record<Mode, Limits> }) {
  const { data, error } = useCalibration();
  const l = limits[mode];
  const other = mode === "balanced" ? "strict" : "balanced";
  const tested = data?.diff_gate_comparison;
  const cell = (key: "re2_healthy" | "re3_healthy" | "orca_healthy" | "re2_fault" | "re3_fault" | "orca_fault" | "nezha_fault" | null) => {
    if (!tested || !key) return null;
    return { now: tested[POLICY[mode]].results[key], then: tested[POLICY[other]].results[key] };
  };
  return (
    <Plate
      title={mode === "balanced" ? "What the balanced setting does" : "What the strict setting does"}
      note={
        mode === "balanced"
          ? "One strong sign in a service is enough. It notices faults that show in one signal only, and raises more false alarms."
          : "Two signs have to agree, each with a lower limit. A service that goes silent always counts. It raises fewer false alarms, but can miss faults that show in one signal only."
      }
    >
      <dl className="mb-6 grid gap-x-6 gap-y-3 [grid-template-columns:repeat(auto-fit,minmax(min(100%,122px),1fr))]">
        {[
          ["Signs needed", mode === "balanced" ? "1" : "2"],
          ["Readings out of range", `over ${percent(l.exceedance, 0)}`],
          ["Logs read differently", `from ${l.log_shift.toFixed(2)}`],
          ["Slowest calls (p95)", `from ${times(l.p95_ratio)}`],
          ["More errors in logs", `from ${points(l.log_errors)}`],
        ].map(([name, value]) => (
          <div key={name}>
            <dt className="text-[0.88rem] text-ops-muted">{name}</dt>
            <dd className="text-[1.15rem] font-[680] tabular-nums text-ops-lamp">{value}</dd>
          </div>
        ))}
      </dl>
      <StateBanner loading={!data && !error} error={error} />
      {tested && (
        <>
          <ul aria-label={`How the ${mode} setting did in tests`} className="divide-y divide-white/[0.08] border-y border-white/[0.08] text-[0.93rem]">
            {TESTED_ON.map((t) => (
              <li key={t.name} className="grid grid-cols-2 gap-x-6 gap-y-2.5 py-3 sm:grid-cols-[minmax(0,1fr)_200px_200px] sm:gap-x-9">
                <p className="col-span-2 sm:col-span-1">
                  <span className="text-ops-lamp">{t.name}</span>
                  <small className="block text-[0.84rem] text-ops-muted">{t.note}</small>
                </p>
                <Tested name="False alarms" result={cell(t.healthy)} />
                <Tested name="Faults noticed" result={cell(t.fault)} />
              </li>
            ))}
          </ul>
          <p className="mt-4 max-w-[80ch] text-[0.93rem] leading-relaxed text-ops-muted">
            The white mark is where the {other} setting stands. With only 2.5 minutes of baseline, balanced calls {percent(tested[POLICY.balanced].results.orca_healthy.rate, 0)} of healthy systems regressed, so
            record ten minutes or more. The limit for errors in logs is a rule of thumb and was not set from these recordings.
          </p>
        </>
      )}
    </Plate>
  );
}

function headline(r: DiffReport): string {
  const bad = r.services.filter((s) => s.regressed);
  if (r.verdict === "WAIT") return "Too little data to judge";
  if (bad.length === 0) return "No service crossed its limits";
  if (r.hard_silent_service) return `${r.hard_silent_service} went silent`;
  return bad.length === 1 ? `${bad[0].service} changed for the worse` : `${count(bad.length, "service")} changed for the worse`;
}

const minutes = (s: number | null) => (s === null ? "an unknown time" : s < 120 ? `${Math.round(s)} seconds` : `${Math.round(s / 6) / 10} minutes`);

export function Compare({ data, source, onSource, mode, onMode }: { data: Workbench; source: Source; onSource: (s: Source) => void; mode: Mode; onMode: (m: Mode) => void }) {
  const example = data.examples.find((e) => e.id === source.example) ?? data.examples[0];
  const answer = useAnswer<DiffReport>("/api/v1/diff", source, { mode }, example.reports[mode]);
  const [seen, setSeen] = useState<"services" | "metrics">("services");
  const limits = data.thresholds[mode];
  const seed = source.own ? String(source.own.read) : source.example;

  return (
    <div className="space-y-8">
      <SourcePicker examples={data.examples} source={source} onSource={onSource} needs={["before", "after"]} />
      <Answered answer={answer}>
        {(report) => {
          // the bundled reports are filed under their setting; a backend has to say which one it used
          const ignored = report !== example.reports[mode] && report.mode === undefined && mode === "strict";
          const short = report.baseline_duration_s !== null && report.baseline_duration_s < 600;
          return (
            <>
              <VerdictBar faces={FACES} at={report.verdict} title={headline(report)} old={answer.old} action={<Choice<Mode> label="Strictness" options={MODES} value={mode} onChange={onMode} />}>
                {minutes(report.baseline_duration_s)} before the release against {minutes(report.after_duration_s)} after it.{short && " Less than ten minutes before, so take a change with care."}
              </VerdictBar>
              {ignored && (
                <p role="alert" className="plate text-ops-warn">
                  This backend is older than the strict setting and answered with the balanced one. Update it to compare strictly.
                </p>
              )}
              <Plate
                title={seen === "services" ? "Service by service" : "Metric by metric"}
                note={seen === "services" ? "The white mark on a bar is the limit. Open a service to see what was found and the records behind it." : "The middle value of each metric before and after the release."}
                action={
                  <Choice
                    label="Show"
                    options={[
                      { id: "services", name: "Services" },
                      { id: "metrics", name: "Metrics" },
                    ]}
                    value={seen}
                    onChange={setSeen}
                  />
                }
              >
                {seen === "services" ? (
                  <Ledger
                    key="services"
                    label="Services before and after the release"
                    unit="service"
                    columns={serviceColumns(limits, report.services)}
                    rows={report.services}
                    rowKey={(s) => s.service}
                    flagged={(s) => s.regressed}
                    flaggedName="Only regressed"
                    seed={seed}
                    detail={(s) => <Behind service={s} evidence={report.evidence.filter((e) => e.service === s.service)} limits={limits} needed={mode === "strict" ? 2 : 1} />}
                  />
                ) : (
                  <Ledger
                    key="metrics"
                    label="Metrics before and after the release"
                    unit="metric"
                    columns={METRICS}
                    rows={report.services.flatMap((s) => s.metrics)}
                    rowKey={(m) => `${m.service}:${m.metric}`}
                    flagged={(m) => m.exceedance_rate > 0.5}
                    flaggedName="Mostly out of range"
                    seed={seed}
                  />
                )}
                {report.disagreements.length > 0 && <p className="mt-4 text-ops-warn">Metrics, logs and traces do not agree on the service that changed most.</p>}
              </Plate>
            </>
          );
        }}
      </Answered>
      <Strictness mode={mode} limits={data.thresholds} />
      <Plate title="The same check in a terminal">
        <div className="space-y-6">
          <Snippet title="From your monitoring" what="the command that asks your monitoring" text={data.commands.diff + (mode === "strict" ? " --mode strict" : "")}>
            It only reads. It ends with 0 for pass, 1 for regressed and 2 for wait, so a pipeline can act on it.
          </Snippet>
          <Snippet title="From files" what="the command that reads files" text={data.commands.diff_files + (mode === "strict" ? " --mode strict" : "")} />
        </div>
      </Plate>
    </div>
  );
}
