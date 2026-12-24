"use client";

import { useState } from "react";
import { Bars, MARK } from "@/components/charts";
import { Snippet } from "@/components/copy";
import { Choice, Drawer, Plate } from "@/components/ui";
import { percent, words } from "@/lib/format";
import type { Workbench } from "@/types/workbench";

/** The marks that make up an incident's fingerprint, see `symptoms_from_diff` in `memory/store.py`. */
const SYMPTOMS: Record<string, string> = {
  sig_metric_extreme: "Metrics far out of range",
  sig_metric_high: "Metrics out of range",
  sig_metric_moderate: "Metrics a little out of range",
  sig_metric_mild: "Metrics nearly as usual",
  sig_metric_cpu: "Processor",
  sig_metric_mem: "Memory",
  sig_metric_load: "Load",
  sig_metric_disk: "Disk",
  sig_metric_socket: "Sockets",
  sig_metric_network: "Network",
  sig_metric_latency: "Response time",
  sig_metric_error: "Error metric",
  sig_metric_workload: "Amount of work",
  sig_log_quiet: "Logs read as usual",
  sig_log_jsd_mod: "Logs read a little differently",
  sig_log_jsd_high: "Logs read very differently",
  sig_log_err_spike: "Many more errors in logs",
  sig_log_err_elevated: "More errors in logs",
  sig_log_unseen_burst: "Log lines never seen before",
  sig_log_absent: "No logs",
  sig_trace_lat_quiet: "Calls as fast as usual",
  sig_trace_lat_mod: "Slower calls",
  sig_trace_lat_high: "Much slower calls",
  sig_trace_err_spike: "Many more failed calls",
  sig_trace_err_elevated: "More failed calls",
  sig_trace_absent: "No traces",
  sig_hard_silent_drop: "A service went silent",
  sig_peer_volume_drop: "Much less traffic",
  sig_disagree_ml: "Metrics and logs disagree",
  sig_disagree_mt: "Metrics and traces disagree",
};
const symptom = (token: string) => SYMPTOMS[token] ?? words(token.replace(/^sig_/, ""));

function Symptoms({ label, all, shared }: { label: string; all: string[]; shared?: string[] }) {
  return (
    <ul className="flex flex-wrap gap-2" aria-label={label}>
      {all.map((s) => (
        <li key={s} className={`chip ${shared?.includes(s) ? "chip-ok" : ""}`}>
          {symptom(s)}
          {shared?.includes(s) && <span className="sr-only">, shared</span>}
        </li>
      ))}
    </ul>
  );
}

export function Past({ data }: { data: Workbench }) {
  const { records, queries, measured: m } = data.memory;
  const [id, setId] = useState(queries[0].id);
  const now = queries.find((q) => q.id === id) ?? queries[0];

  return (
    <div className="space-y-8">
      <div>
        <Choice label="New incident" options={queries} value={id} onChange={setId} />
        <p className="mt-3 max-w-[80ch] leading-relaxed text-ops-text">
          Something is wrong with a service that has never failed before. Has another one failed like this?
        </p>
        <p className="mt-1.5 max-w-[80ch] text-[0.9rem] leading-relaxed text-ops-muted">
          The incidents are made up. They were compared by the code behind <code className="font-mono text-[0.84rem]">opsweave similar</code>, which runs on your computer and not on a backend.
        </p>
      </div>
      <Plate title={`What is seen in ${now.id}`} note="Names of services are left out on purpose, so an incident can match one from another service.">
        <Symptoms label={`Symptoms of ${now.id}`} all={now.symptoms} />
      </Plate>
      <Plate title="Past incidents that looked like this" note="The green symptoms are shared. A likeness is a place to start looking, not an explanation.">
        <ol key={now.id} className="space-y-4">
          {now.matches.map((match) => {
            const past = records.find((r) => r.incident_id === match.incident_id)!;
            return (
              <li key={match.incident_id} className="sled px-4 py-4 sm:px-5">
                <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
                  <h3 className="text-[1.08rem] font-semibold text-ops-lamp">
                    {past.title} <span className="font-normal text-ops-muted">in {past.service}</span>
                  </h3>
                  <p className="tabular-nums">
                    <b className="font-[700] text-ops-lamp">{percent(match.score, 0)}</b> alike
                  </p>
                </div>
                <div className="mt-2 h-[7px] rounded bg-white/10" aria-hidden="true">
                  <i className="block h-full rounded bg-[#4d9bff]" style={{ width: percent(match.score) }} />
                </div>
                <p className="my-3 max-w-[80ch] leading-relaxed">
                  {past.summary} <span className="text-ops-muted">({past.incident_id}, {past.fix})</span>
                </p>
                <Symptoms label={`Symptoms of ${past.incident_id}`} all={past.symptoms} shared={match.shared_symptoms} />
              </li>
            );
          })}
        </ol>
      </Plate>
      <Plate
        title="How much to trust this"
        note={`On ${m.n} recorded incidents with ${m.faults} kinds of faults, each looked up among the incidents of the other systems. A hit is a past incident with the same kind of fault.`}
      >
        <Bars
          label="How often a past incident with the same fault was found"
          max={1}
          format={(v) => percent(v)}
          series={[
            { name: "This search", color: MARK.main },
            { name: "Picking at random", color: MARK.rest },
          ]}
          rows={[
            { name: "First match", values: [m.hit_at_1, m.random_at_1] },
            { name: "One of the first three", values: [m.hit_at_3, m.random_at_3] },
          ]}
        />
        <p className="mt-4 max-w-[80ch] leading-relaxed text-ops-warn">
          So far this is no better than chance. The first match is right about as often as a random one, and the first three are right less often than three random ones. Use it to
          recall what was done before, not to name the cause.
        </p>
      </Plate>
      <Plate title="Keep your own" note="Each incident is one small text file in your repository. There is no database, and secrets are taken out before it is written.">
        <div className="space-y-6">
          <Snippet title="Remember an incident" what="the command that remembers an incident" text={data.commands.remember} />
          <Snippet title="Look for similar ones" what="the command that finds similar incidents" text={data.commands.similar} />
          <Drawer title="What such a file looks like" finding={`${records[0].incident_id}: ${records[0].title.toLowerCase()}`}>
            <pre tabIndex={0} role="region" aria-label={`The file of ${records[0].incident_id}`} className="well overflow-x-auto px-4 py-3 font-mono text-[0.8rem] leading-relaxed">
              {records[0].file}
            </pre>
          </Drawer>
        </div>
      </Plate>
    </div>
  );
}
