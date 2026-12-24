"use client";

import { useMemo, useRef, useState } from "react";
import type { Face } from "@/components/drum";
import { Snippet } from "@/components/copy";
import { Choice, DataTable, Plate, StateBanner } from "@/components/ui";
import { count, ms, percent } from "@/lib/format";
import { claimOf, marksIn, nearest, verifyDraft } from "@/lib/verify";
import { useAnswer, useCalibration, useSettled, type Source } from "@/lib/workbench";
import type { ClaimFinding, DiffReport, ServiceFacts, VerifyReport, Workbench } from "@/types/workbench";
import { SourcePicker, VerdictBar } from "./parts";
import css from "./workbench.module.css";

const FACES: readonly [Face, Face, Face] = [
  { id: "BLOCKED", name: "Blocked", tone: "bad" },
  { id: "NEEDS_REVISION", name: "Needs revision", tone: "warn" },
  { id: "PASS", name: "Pass", tone: "ok" },
];
const VERSIONS = [
  { id: "0", name: "As first written" },
  { id: "1", name: "Numbers corrected" },
  { id: "2", name: "Worded with care" },
] as const;

const TITLES: Record<ClaimFinding["kind"], string> = {
  NUMERIC_CONTRADICTION: "The number is wrong",
  UNSUPPORTED_NUMBER: "Nothing measured to compare it with",
  CAUSAL_OVERCLAIM: "Said as if it were proven",
  SILENT_SERVICE_BLIND_SPOT: "A silent service is overlooked",
  SIGNAL_DISAGREEMENT: "The signals point at different services",
  SHORT_BASELINE_CONTEXT: "Little to compare with",
};
const TONES = { HIGH: "chip-bad", MEDIUM: "chip-warn", INFO: "" } as const;
const WEIGHT = { HIGH: "Blocks", MEDIUM: "Revise", INFO: "Note" } as const;

const UNITS = { mult: (v: number) => `${v.toFixed(1)}x`, pct: (v: number) => percent(v / 100, 0), ms };

function explain(f: ClaimFinding, diff: DiffReport | undefined): string {
  const claim = claimOf(f);
  const about = f.service ? ` for ${f.service}` : "";
  switch (f.kind) {
    case "NUMERIC_CONTRADICTION": {
      const near = diff && nearest(f, diff);
      return `The draft says “${claim}”. ${near ? `The closest value measured${near.service ? ` for ${near.service}` : ""} is ${UNITS[near.unit](near.value)}` : "No measured value is close to it"}.`;
    }
    case "UNSUPPORTED_NUMBER":
      return `The draft says “${claim}”, but the recording has no such reading${about}.`;
    case "CAUSAL_OVERCLAIM":
      return `“${claim}” claims more than telemetry can show. Correlation is not causal certainty, so word it as a hypothesis.`;
    case "SILENT_SERVICE_BLIND_SPOT": {
      const [, before, after] = /spans \D*(\d+)->(\d+)/.exec(f.message) ?? [];
      const lost = before === undefined ? f.message : `${f.service} sent ${count(Number(before), "call")} before and ${after} after, while the others carried on.`;
      return f.line === null ? `${lost} The draft never mentions it.` : `${lost} That is not the same as healthy.`;
    }
    case "SIGNAL_DISAGREEMENT":
      return "Metrics, logs and traces do not agree on the service that changed most. Say so in the draft.";
    case "SHORT_BASELINE_CONTEXT":
      return "The recording covers less than ten minutes before the release, so chance can look like a change.";
  }
}

/** The text field with the problems marked in it. The marks lie behind the text and follow its line breaks. */
function Editor({ text, onText, findings, lit, field }: { text: string; onText: (text: string) => void; findings: ClaimFinding[]; lit: number | null; field: React.RefObject<HTMLTextAreaElement | null> }) {
  const lines = useMemo(() => marksIn(text, findings), [text, findings]);
  return (
    <div className={css.editor}>
      <div className={css.paper} aria-hidden="true">
        {lines.map((line, i) => {
          let from = 0;
          const parts: React.ReactNode[] = [];
          for (const m of line.marks) {
            parts.push(
              line.text.slice(from, m.start),
              <mark key={m.start} data-severity={m.severity} data-lit={lit === m.finding || undefined}>
                {line.text.slice(m.start, m.end)}
              </mark>,
            );
            from = m.end;
          }
          return (
            <div key={i} data-marked={line.marks.length > 0 || undefined}>
              {parts}
              {line.text.slice(from) || "\u200b"}
            </div>
          );
        })}
      </div>
      <textarea ref={field} value={text} onChange={(e) => onText(e.target.value)} aria-label="Draft" spellCheck={false} maxLength={50_000} />
    </div>
  );
}

function Finding({ finding, diff, onLight, onGo }: { finding: ClaimFinding; diff: DiffReport | undefined; onLight: (on: boolean) => void; onGo?: () => void }) {
  return (
    <li className="well px-4 py-3" onPointerEnter={() => onLight(true)} onPointerLeave={() => onLight(false)}>
      <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
        <span className={`chip ${TONES[finding.severity]}`}>{WEIGHT[finding.severity]}</span>
        <b className="font-semibold text-ops-lamp">{TITLES[finding.kind]}</b>
        {onGo ? (
          <button type="button" className={`${css.link} ml-auto`} onClick={onGo} onFocus={() => onLight(true)} onBlur={() => onLight(false)}>
            Line {finding.line}
          </button>
        ) : (
          <span className="ml-auto text-[0.92rem] text-ops-muted">Whole draft</span>
        )}
      </p>
      <p className="mt-1.5 text-[0.95rem] leading-relaxed">{explain(finding, diff)}</p>
      <p className="mt-1 font-mono text-[0.74rem] text-ops-muted">{finding.kind}</p>
    </li>
  );
}

function Facts({ report }: { report: DiffReport }) {
  const slowest = ({ trace_p95_before_ms: before, trace_p95_after_ms: after }: ServiceFacts) => {
    if (before === null && after === null) return "none";
    if (before === null) return `none to ${ms(after!)}`;
    return after === null ? `${ms(before)} to none` : `${before.toFixed(1)} to ${ms(after)}`;
  };
  return (
    <DataTable
      tight
      label="Measured before and after"
      head={["Service", "Calls", "Slowest calls (p95)", "Errors in its logs"]}
      rows={report.services.map((s) => ({
        key: s.service,
        strong: s.regressed,
        cells: [
          s.service,
          `${s.trace_before_count} to ${s.trace_after_count}`,
          slowest(s),
          s.log_after_count === 0 ? "no lines after" : `${percent(s.log_err_before, 0)} to ${percent(s.log_err_after, 0)}`,
        ],
      }))}
    />
  );
}

export function Draft({ data, source, onSource }: { data: Workbench; source: Source; onSource: (s: Source) => void }) {
  const example = data.examples.find((e) => e.id === source.example) ?? data.examples[0];
  const [text, setText] = useState(example.drafts[0]);
  const [lit, setLit] = useState<number | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const calibration = useCalibration().data?.verify_adversarial_suite;

  const diff = useAnswer<DiffReport>("/api/v1/diff", source, {}, example.reports.balanced);
  const settled = useSettled(text, 400);
  const inBrowser = useMemo(() => verifyDraft(text, example.reports.balanced), [text, example]);
  const answer = useAnswer<VerifyReport>("/api/v1/verify", source, { draft: settled.trim() && settled }, inBrowser);
  const report = answer.data;
  const empty = text.trim() === "";
  // marks belong to the text they were found in, so while a new answer is on its way there are none
  const findings = useMemo(() => (report && !empty && !answer.old && (settled === text || report === inBrowser) ? report.findings : []), [report, empty, answer.old, settled, text, inBrowser]);

  const goTo = (line: number) => {
    const el = field.current;
    if (!el) return;
    const start = text.split("\n").slice(0, line - 1).reduce((sum, l) => sum + l.length + 1, 0);
    const [first] = marksIn(text, findings)[line - 1].marks;
    el.focus();
    el.setSelectionRange(start + (first?.start ?? 0), start + (first?.end ?? 0));
  };

  const blocking = report?.findings.filter((f) => f.severity !== "INFO").length ?? 0;
  return (
    <div className="space-y-8">
      <SourcePicker
        examples={data.examples}
        source={source}
        needs={["before", "after"]}
        onSource={(next) => {
          onSource(next);
          if (!next.own) setText(data.examples.find((e) => e.id === next.example)?.drafts[0] ?? "");
        }}
      />
      {answer.error || empty ? (
        <StateBanner error={answer.error} empty={empty} emptyText="Write or paste a draft, and it is checked as you go." />
      ) : (
        report && (
          <VerdictBar
            faces={FACES}
            at={report.verdict}
            old={answer.old || (report !== inBrowser && settled !== text)}
            title={blocking === 0 ? "No wrong number, no unproven cause, no silent service overlooked" : `${count(blocking, "thing")} to put right`}
          >
            {report.verdict === "PASS" ? "This does not prove that the draft is right, only that these checks found nothing against it." : `${count(report.claims_checked, "claim")} checked against the recording.`}
          </VerdictBar>
        )
      )}
      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] xl:grid-rows-[auto_1fr] [&>*]:min-w-0">
        <Plate title="The draft" note="A postmortem, a chat message or an answer from an AI. Change it and watch the verdict.">
          {!source.own && (
            <div className="mb-4">
              <Choice label="Version of the draft" options={VERSIONS} value={(["0", "1", "2"] as const).find((v) => example.drafts[Number(v)] === text) ?? ("" as "0")} onChange={(v) => setText(example.drafts[Number(v)])} />
            </div>
          )}
          <Editor text={text} onText={setText} findings={findings} lit={lit} field={field} />
        </Plate>
        <Plate className="xl:row-span-2" title="What was found" note="A number passes if any measured value of the service is close to it, even one of another metric: within 15%, or 5 points for percentages.">
          {report && !empty && report.findings.length > 0 ? (
            <ul className="space-y-3">
              {report.findings.map((f, i) => (
                <Finding key={`${f.kind} ${f.line} ${i}`} finding={f} diff={diff.data} onLight={(on) => setLit(on ? i : null)} onGo={f.line === null || findings.length === 0 ? undefined : () => goTo(f.line!)} />
              ))}
            </ul>
          ) : (
            <p className="text-ops-muted">{empty ? "Nothing to check yet." : report ? "Nothing." : "Waiting for the backend."}</p>
          )}
        </Plate>
        {diff.data && (
          <Plate title="What the draft is held against" note="Every service, before and after the release.">
            <Facts report={diff.data} />
          </Plate>
        )}
      </div>
      <Plate title="The same check in a terminal">
        <Snippet title="Check a file" what="the command that checks a draft" text={data.commands.verify}>
          It ends with an error unless the draft passes, so it can stop a pull request.
        </Snippet>
        {calibration && (
          <p className="mt-4 max-w-[80ch] text-[0.93rem] leading-relaxed text-ops-muted">
            Tested on {calibration.n_incidents} recorded incidents, with drafts written from a template: {percent(calibration.exaggerated_catch_rate, 0)} of numbers more than three times too high and{" "}
            {percent(calibration.causal_overclaim_catch_rate, 0)} of claimed causes were caught, and {percent(calibration.truthful_false_block_rate, 0)} of correct drafts were blocked. Freely written
            text was not tested, and it can say things that these rules do not recognise.
          </p>
        )}
      </Plate>
    </div>
  );
}
