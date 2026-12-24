"use client";

import { Bars, MARK } from "@/components/charts";
import { ForPicked, InvestigationPicker } from "@/components/picked-investigation";
import { PageHead, Plate, Readouts, StateBanner } from "@/components/ui";
import { count, ms, shortName, when, words } from "@/lib/format";
import { useInvestigation } from "@/lib/queries";
import { plainFinding, signalOf, SIGNALS, standsOut, type Signal } from "@/lib/signals";
import type { InvestigationReport } from "@/types/api";

type Finding = InvestigationReport["timeline_events"][number];

/** Everything one signal found, strongest first, on a lane lit in the colour of that signal. */
function Lane({ id, name, color, findings }: { id: Signal; name: string; color: string; findings: Finding[] }) {
  const strongest = Math.max(...findings.map((f) => Math.abs(f.score ?? 0)), 0) || 1;
  const quiet = !findings.some((f) => standsOut(id, f.score ?? 0));
  return (
    <div>
      <h3 className="flex items-center gap-2.5 text-[1.12rem] font-semibold text-ops-lamp">
        <i className="h-5 w-2 rounded-sm" style={{ background: color, boxShadow: `0 0 16px ${color}` }} aria-hidden="true" />
        {name}
      </h3>
      {quiet && <p className="mt-3 text-ops-muted">{findings.length === 0 ? "Nothing unusual found." : "Nothing unusual. Healthy systems show this much too."}</p>}
      <ul className="mt-3 space-y-2.5">
        {findings.map((f, i) => {
          const clear = standsOut(id, f.score ?? 0);
          return (
            <li key={i} className="sled overflow-hidden px-4 pb-4 pt-3">
              <b className="font-semibold text-ops-lamp [overflow-wrap:anywhere]">{f.service_id ? shortName(f.service_id) : "All services"}</b>
              <p className="text-[0.93rem] leading-snug text-ops-text">{f.score === undefined ? f.summary : plainFinding(id, f.score, f.summary)}</p>
              {!clear && !quiet && <p className="text-[0.88rem] text-ops-muted">Healthy systems show this much too.</p>}
              {f.ts_utc && <p className="text-[0.88rem] text-ops-muted">{when(f.ts_utc)}</p>}
              {clear && <i className="absolute bottom-0 left-0 h-1 rounded-r-sm" style={{ width: `${(Math.abs(f.score ?? 0) / strongest) * 100}%`, background: color }} aria-hidden="true" />}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Telemetry({ id }: { id: string }) {
  const query = useInvestigation(id);
  const report = query.data;
  const findings = (report?.timeline_events ?? []).filter((e) => signalOf(e.kind)).sort((a, b) => Math.abs(b.score ?? 0) - Math.abs(a.score ?? 0));
  const clear = findings.filter((f) => standsOut(signalOf(f.kind)!, f.score ?? 0));
  const steps = report?.node_timings ?? [];
  const total = steps.reduce((sum, s) => sum + s.duration_ms, 0);
  const slowest = steps.reduce((max, s) => (s.duration_ms > (max?.duration_ms ?? -1) ? s : max), steps[0]);

  return (
    <>
      <StateBanner loading={query.isLoading} error={query.error} />
      {report && (
        <div className="space-y-8">
          <Readouts
            items={[
              { label: "Findings that stand out", value: clear.length, note: `of ${findings.length}` },
              { label: "Services that stand out", value: new Set(clear.map((f) => f.service_id)).size },
              { label: "Time to analyse", value: ms(total), note: count(steps.length, "step") },
              ...(slowest ? [{ label: "Slowest step", value: ms(slowest.duration_ms), note: words(slowest.node) }] : []),
            ]}
          />
          <Plate title="What each signal shows" note="The line under a finding compares it with the strongest one of the same signal. Findings that are as small as in healthy systems have no line.">
            <div className="grid gap-x-6 gap-y-8 lg:grid-cols-3">
              {SIGNALS.map((signal) => (
                <Lane key={signal.id} {...signal} findings={findings.filter((f) => signalOf(f.kind) === signal.id)} />
              ))}
            </div>
          </Plate>
          {steps.length > 0 && (
            <Plate title="How long each step took" note="The steps ran in this order. The slowest one is highlighted.">
              <Bars
                label="Duration of each step in milliseconds"
                format={ms}
                rows={steps.map((s) => ({ name: words(s.node), values: [s.duration_ms], color: s === slowest ? MARK.main : MARK.rest }))}
              />
            </Plate>
          )}
        </div>
      )}
    </>
  );
}

export function View() {
  return (
    <>
      <PageHead title="Telemetry Explorer" action={<InvestigationPicker />}>
        What the metrics, logs and traces of one incident show, side by side, and how long OpsWeave took to read them.
      </PageHead>
      <ForPicked emptyText="Investigate an incident first. What its telemetry shows will appear here.">{(id) => <Telemetry id={id} />}</ForPicked>
    </>
  );
}
