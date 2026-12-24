"use client";

import { useState } from "react";
import { Bars, MARK } from "@/components/charts";
import { Snippet } from "@/components/copy";
import type { Face } from "@/components/drum";
import { Plate, Readouts } from "@/components/ui";
import { count, words } from "@/lib/format";
import { useAnswer, type Source } from "@/lib/workbench";
import type { DoctorFinding, DoctorReport, Workbench } from "@/types/workbench";
import { Answered, SourcePicker, VerdictBar } from "./parts";

const FACES: readonly [Face, Face, Face] = [
  { id: "CRITICAL", name: "Critical", tone: "bad" },
  { id: "WARNINGS", name: "Warnings", tone: "warn" },
  { id: "HEALTHY", name: "Healthy", tone: "ok" },
];

const CHECKS: Record<string, string> = {
  NO_TELEMETRY: "There is no telemetry",
  MISSING_MODALITIES: "Only one kind of signal",
  BASELINE_DEPTH: "The recording is short",
  CLOCK_SKEW: "The clocks do not agree",
  HIGH_SPARSITY: "A metric has a hole in it",
  NOISY_BASELINE_METRIC: "A restless metric",
  MISSING_SPAN_STATUS: "Calls do not say whether they failed",
  SILENT_CRASH_RISK: "A crash here would go unseen",
  LOW_SPAN_VOLUME: "Too few calls to notice silence",
  UNREDACTED_SECRETS_IN_LOGS: "Secrets in the logs",
  PROMPT_INJECTION_IN_LOGS: "Log lines that try to give an AI orders",
};
const LEVEL = {
  CRITICAL: { name: "Critical", tone: "chip-bad" },
  WARN: { name: "Warning", tone: "chip-warn" },
  INFO: { name: "Note", tone: "" },
} as const;

/** The same finding about several services or signals reads as one. */
function grouped(findings: DoctorFinding[]): Array<[string, DoctorFinding[]]> {
  const groups = new Map<string, DoctorFinding[]>();
  for (const level of ["CRITICAL", "WARN", "INFO"]) {
    for (const f of findings) if (f.severity === level) groups.set(f.check, [...(groups.get(f.check) ?? []), f]);
  }
  return [...groups];
}

export function Health({ data }: { data: Workbench }) {
  const [source, setSource] = useState<Source>({ example: data.checkups[0].id, own: null });
  const bundled = data.checkups.find((c) => c.id === source.example)?.report;
  const answer = useAnswer<DoctorReport>("/api/v1/doctor", source, {}, bundled);

  return (
    <div className="space-y-8">
      <SourcePicker examples={data.checkups} source={source} onSource={setSource} needs={["snapshot"]} />
      <Answered answer={answer}>
        {(r) => {
          const groups = grouped(r.findings);
          const grave = r.findings.filter((f) => f.severity === "CRITICAL").length;
          return (
            <>
              <VerdictBar faces={FACES} at={r.verdict} old={answer.old} title={r.findings.length === 0 ? "Nothing here would hide an incident" : `${count(groups.length, "gap")} that can hide an incident`}>
                This looks at the telemetry only. It says nothing about whether the system itself is well.
              </VerdictBar>
              <Readouts
                items={[
                  { label: "Score", value: `${r.health_score} of 100`, note: "25 points off for each critical finding, 10 for a warning, 2 for a note" },
                  { label: "Critical findings", value: grave },
                  { label: "Services", value: r.services_audited.length, note: r.services_audited.join(", ") },
                  { label: "Signals", value: `${r.modalities_present.length} of 3`, note: r.modalities_present.join(", ") },
                ]}
              />
              <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)] [&>*]:min-w-0">
                <Plate title="What was found">
                  {groups.length === 0 ? (
                    <p className="text-ops-ok">No gaps.</p>
                  ) : (
                    <ul className="space-y-3">
                      {groups.map(([check, found]) => (
                        <li key={check} className="well px-4 py-3.5">
                          <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
                            <span className={`chip ${LEVEL[found[0].severity].tone}`}>{LEVEL[found[0].severity].name}</span>
                            <b className="font-semibold text-ops-lamp">{CHECKS[check] ?? words(check.toLowerCase())}</b>
                          </p>
                          {found.map((f) => (
                            <p key={f.target} className="mt-1.5 text-[0.95rem] leading-relaxed [overflow-wrap:anywhere]">
                              {f.summary}
                            </p>
                          ))}
                          <p className="mt-1.5 text-[0.93rem] leading-relaxed text-ops-muted">{found[0].remediation}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </Plate>
                <Plate title="How far back it goes" note="With less than ten minutes, usual noise is easily taken for a change.">
                  <Bars
                    label="Minutes recorded for each signal"
                    rows={Object.entries(r.duration_by_modality_s).map(([signal, s]) => ({ name: words(signal), values: [s / 60] }))}
                    max={Math.max(12, ...Object.values(r.duration_by_modality_s).map((s) => s / 60))}
                    format={(v) => `${v.toFixed(1)} min`}
                    mark={{ name: "Recommended", value: 10 }}
                    series={[{ name: "", color: MARK.main }]}
                  />
                </Plate>
              </div>
            </>
          );
        }}
      </Answered>
      <Plate title="The same check in a terminal">
        <Snippet title="Look at your monitoring" what="the command that checks your telemetry" text={data.commands.doctor}>
          It only reads, and it never prints the secrets it finds.
        </Snippet>
      </Plate>
    </div>
  );
}
