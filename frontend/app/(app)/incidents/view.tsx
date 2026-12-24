"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, Upload, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { PageHead, Plate, SearchField, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { UPLOAD_ALARMS } from "@/lib/messages";
import { useDemo, useRecentInvestigations } from "@/lib/queries";
import { SIGNALS } from "@/lib/signals";
import type { IncidentItem, InvestigationReport } from "@/types/api";

const PAGE = 25;

const DATASETS = [
  { group: "Online Boutique, a web shop", sets: { "RE1-OB": "metrics only", "RE2-OB": "metrics, logs and traces", "RE3-OB": "faults in the code" } },
  { group: "Sock Shop, a web shop", sets: { "RE1-SS": "metrics only", "RE2-SS": "metrics and logs", "RE3-SS": "faults in the code" } },
  { group: "Train Ticket, a booking system", sets: { "RE1-TT": "metrics only", "RE2-TT": "metrics, logs and traces", "RE3-TT": "faults in the code" } },
];

const FAULTS: Record<string, string> = {
  cpu: "Busy processor",
  mem: "Memory runs out",
  disk: "Slow disk",
  delay: "Slow network",
  loss: "Lost network packets",
  socket: "Sockets run out",
  f1: "Code fault 1",
  f2: "Code fault 2",
  f3: "Code fault 3",
  f4: "Code fault 4",
  f5: "Code fault 5",
};

const SAMPLE = `time,api-gateway_cpu,api-gateway_latency,payments_cpu,payments_latency
1705353900,0.22,18,0.25,14
1705353930,0.24,19,0.24,15
1705353960,0.23,20,0.26,14
1705353990,0.25,22,0.25,15
1705354020,0.34,62,0.92,240
1705354050,0.38,78,0.95,310
1705354080,0.35,70,0.93,295`;

/** What the backend accepts as a name. */
const PLAIN = "[A-Za-z0-9._\\-]+";

/** Text to paste, or a file to choose or drop. */
function FileField({
  label,
  hint,
  accept,
  value,
  rows,
  placeholder,
  onChange,
}: {
  label: string;
  hint?: string;
  accept: string;
  value: string;
  rows: number;
  placeholder?: string;
  onChange: (text: string) => void;
}) {
  const id = useId();
  const read = (file: File) => void file.text().then(onChange);
  return (
    <div
      className="space-y-1.5"
      onDragOver={(e) => e.dataTransfer.types.includes("Files") && e.preventDefault()}
      onDrop={(e) => {
        const file = e.dataTransfer.files[0];
        if (!file) return;
        e.preventDefault();
        read(file);
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <label htmlFor={id} className="font-semibold">
          {label}
        </label>
        <label className="key key-small focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-2 focus-within:outline-ops-accent">
          <FileUp className="h-3.5 w-3.5" aria-hidden="true" /> Choose a file
          <input
            type="file"
            accept={accept}
            aria-label={`Choose a file for ${label}`}
            className="sr-only"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) read(file);
              e.target.value = ""; // so that the same file can be chosen again
            }}
          />
        </label>
      </div>
      {hint && (
        <p id={`${id}-hint`} className="text-[0.92rem] text-ops-muted">
          {hint}
        </p>
      )}
      <textarea
        id={id}
        aria-describedby={hint && `${id}-hint`}
        rows={rows}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="field font-mono text-[0.82rem]"
      />
    </div>
  );
}

function BaselineHint() {
  return (
    <p className="well mt-4 max-w-[82ch] px-4 py-3 text-[0.95rem] leading-relaxed">
      <b className="font-semibold text-ops-lamp">Include more than 10 quiet minutes from before the alert.</b> OpsWeave learns what is normal from them. Shorter data works too, but false alarms are more likely.{" "}
      <span className="text-ops-muted">{UPLOAD_ALARMS}</span>
    </p>
  );
}

/** Metrics, logs and traces of the user's own system, investigated right away. */
function UploadPlate() {
  const demo = useDemo();
  const router = useRouter();
  const client = useQueryClient();
  const [form, setForm] = useState({ caseId: "my-incident-01", system: "shop", alert: "1705354005", metrics: SAMPLE, logs: "", traces: "" });
  const put = (key: keyof typeof form) => (value: string) => setForm((f) => ({ ...f, [key]: value }));
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => put(key)(e.target.value);
  const run = useMutation({
    mutationFn: () =>
      apiFetch<{ investigation: InvestigationReport }>("/api/v1/investigations/from-telemetry", {
        method: "POST",
        body: JSON.stringify({
          source_case_id: form.caseId.trim(),
          system_id: form.system.trim(),
          format: "tabular",
          alert_time: form.alert.trim() ? Number(form.alert.trim()) : null,
          metrics_csv: form.metrics.trim() || null,
          logs_jsonl: form.logs.trim() || null,
          traces_csv: form.traces.trim() || null,
          enable_verifier: true,
        }),
      }),
    onSuccess: ({ investigation }) => {
      void client.invalidateQueries();
      router.push(`/investigations/${investigation.investigation_id}`);
    },
  });

  if (demo) {
    return (
      <Plate title="Upload your own telemetry">
        <p className="max-w-[70ch] leading-relaxed">
          This demo cannot take uploads.{" "}
          <Link href="/settings" className="underline decoration-white/40 underline-offset-4 hover:decoration-ops-accent">
            Connect your own backend
          </Link>
          , or run this on your computer:
        </p>
        <pre tabIndex={0} aria-label="Command to investigate your own metrics" className="well mt-3 overflow-x-auto px-4 py-3 font-mono text-[0.85rem]">
          opsweave investigate --metrics path/to/metrics.csv
        </pre>
        <BaselineHint />
      </Plate>
    );
  }
  return (
    <Plate title="Upload your own telemetry" note="Paste text, or choose or drop files, up to 500 KB each and 1 MB in all. They are deleted after the analysis, only the report is kept, and secrets in it are blacked out. The metrics below are a made-up example.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          run.mutate();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-3">
          <label className="space-y-1.5">
            <span className="block font-semibold">Name of the incident</span>
            <input required maxLength={128} pattern={PLAIN} title="Letters, digits, dots, dashes and underscores" value={form.caseId} onChange={set("caseId")} className="field" />
          </label>
          <label className="space-y-1.5">
            <span className="block font-semibold">Name of the system</span>
            <input required maxLength={32} pattern={PLAIN} title="Letters, digits, dots, dashes and underscores" value={form.system} onChange={set("system")} className="field" />
          </label>
          <label className="space-y-1.5">
            <span className="block font-semibold">Time of the alert, in Unix seconds</span>
            <input inputMode="numeric" value={form.alert} onChange={set("alert")} className="field" />
          </label>
        </div>
        <BaselineHint />
        <FileField
          label="Metrics, as CSV"
          hint="One row per time and one column per metric, named like payments_cpu. A table with a service column works too."
          accept=".csv,text/csv,text/plain"
          rows={8}
          value={form.metrics}
          onChange={put("metrics")}
        />
        <div className="grid gap-4 lg:grid-cols-2">
          <FileField
            label="Logs, one JSON object per line (optional)"
            accept=".jsonl,.ndjson,.json,.log,text/plain"
            rows={3}
            value={form.logs}
            onChange={put("logs")}
            placeholder='{"timestamp":1705354025,"container_name":"payments","message":"timeout"}'
          />
          <FileField
            label="Traces, as CSV (optional)"
            accept=".csv,text/csv,text/plain"
            rows={3}
            value={form.traces}
            onChange={put("traces")}
            placeholder="traceID,spanID,serviceName,parentSpanID,startTime,duration,statusCode"
          />
        </div>
        <div className="flex flex-wrap items-center gap-4 pb-1">
          <button type="submit" disabled={run.isPending} className="key key-go">
            {run.isPending ? "Investigating" : "Investigate"}
          </button>
          {run.error && <p role="alert" className="text-ops-bad">{run.error.message}</p>}
        </div>
      </form>
    </Plate>
  );
}

export function View() {
  const router = useRouter();
  const client = useQueryClient();
  const [filter, setFilter] = useState({ dataset: "", fault: "", from: 0 });
  const [search, setSearch] = useState("");
  const [upload, setUpload] = useState(false);
  const demo = useDemo();

  const query = useQuery({
    queryKey: ["incidents", filter],
    queryFn: () => {
      const params = new URLSearchParams({ limit: String(PAGE), offset: String(filter.from) });
      if (filter.dataset) params.set("source_dataset", filter.dataset);
      if (filter.fault) params.set("fault_type", filter.fault);
      return apiFetch<{ items: IncidentItem[]; total: number }>(`/api/v1/incidents?${params}`);
    },
  });
  const recent = useRecentInvestigations();
  const report = new Map(recent.data?.items.map((i) => [i.incident_id, i.investigation_id]));

  const run = useMutation({
    mutationFn: (id: string) =>
      apiFetch<InvestigationReport>(`/api/v1/incidents/${encodeURIComponent(id)}/investigations`, { method: "POST", body: JSON.stringify({ enable_verifier: true }) }),
    onSuccess: (made) => {
      void client.invalidateQueries({ queryKey: ["investigations-recent"] });
      void client.invalidateQueries({ queryKey: ["system-status"] });
      router.push(`/investigations/${made.investigation_id}`);
    },
  });

  const term = search.trim().toLowerCase();
  const total = query.data?.total ?? 0;
  const shown = (query.data?.items ?? []).filter((i) => [i.incident_id, i.source_dataset, i.fault_type ?? ""].some((text) => text.toLowerCase().includes(term)));

  return (
    <>
      <PageHead
        title="Incident Explorer"
        action={
          <button type="button" className="key key-go" aria-expanded={upload} onClick={() => setUpload(!upload)}>
            {upload ? <X className="h-4 w-4" aria-hidden="true" /> : <Upload className="h-4 w-4" aria-hidden="true" />}
            {upload ? "Close the upload" : "Upload your own telemetry"}
          </button>
        }
      >
        Pick a recorded incident and let OpsWeave find the service that failed, or bring your own.
      </PageHead>
      <div className="space-y-8">
        {upload && <UploadPlate />}
        <Plate>
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <SearchField label="Search visible incidents" value={search} onChange={setSearch} placeholder="Name, data set or fault" />
            <select aria-label="Filter by data set" value={filter.dataset} onChange={(e) => setFilter({ ...filter, dataset: e.target.value, from: 0 })} className="field w-auto max-w-full">
              <option value="">All data sets</option>
              {DATASETS.map((d) => (
                <optgroup key={d.group} label={d.group}>
                  {Object.entries(d.sets).map(([id, contents]) => (
                    <option key={id} value={id}>
                      {id}, {contents}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
            <select aria-label="Filter by fault" value={filter.fault} onChange={(e) => setFilter({ ...filter, fault: e.target.value, from: 0 })} className="field w-auto max-w-full">
              <option value="">All faults</option>
              {Object.entries(FAULTS).map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
          </div>
          {run.error && <p role="alert" className="mb-4 text-ops-bad">Could not start the investigation: {run.error.message}</p>}
          <StateBanner loading={query.isLoading} error={query.error} />
          {query.data && shown.length === 0 && <p className="text-ops-muted">No incident matches. Clear the search or choose other filters.</p>}
          <ul className="space-y-2.5">
            {shown.map((incident) => (
              <li key={incident.incident_id} className="sled flex flex-wrap items-center gap-x-6 gap-y-2.5 px-4 py-3.5">
                <div className="min-w-[min(100%,260px)] flex-1">
                  <b className="font-semibold text-ops-lamp [overflow-wrap:anywhere]">{incident.incident_id}</b>
                  <p className="text-[0.92rem] text-ops-muted">
                    {incident.source_dataset}
                    {incident.fault_type && `, ${(FAULTS[incident.fault_type] ?? incident.fault_type.replaceAll("_", " ")).toLowerCase()}`}
                  </p>
                </div>
                <ul className="flex gap-4 text-[0.92rem]" aria-label="Signals">
                  {SIGNALS.filter((s) => incident.available_modalities.includes(s.id)).map((s) => (
                    <li key={s.id} className="flex items-center gap-1.5">
                      <i className="h-3.5 w-1.5 rounded-sm" style={{ background: s.color }} aria-hidden="true" /> {s.name}
                    </li>
                  ))}
                </ul>
                <div className="flex gap-3">
                  {report.has(incident.incident_id) && (
                    <Link href={`/investigations/${report.get(incident.incident_id)}`} className="key key-small">
                      Open the report
                    </Link>
                  )}
                  {!demo && (
                    <button type="button" className="key key-small" disabled={run.isPending} onClick={() => run.mutate(incident.incident_id)}>
                      {run.isPending && run.variables === incident.incident_id ? "Investigating" : "Investigate"}
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
          {query.data && (
            <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
              <p role="status" className="text-ops-muted">
                {total === 0 ? "No incidents" : `${filter.from + 1} to ${Math.min(filter.from + PAGE, total)} of ${total}`}
                {demo && ". The demo holds these two; a connected backend lists the whole benchmark."}
              </p>
              {total > PAGE && (
                <div className="flex gap-3">
                  <button type="button" className="key key-small" disabled={filter.from === 0} onClick={() => setFilter({ ...filter, from: Math.max(0, filter.from - PAGE) })}>
                    Previous
                  </button>
                  <button type="button" className="key key-small" disabled={filter.from + PAGE >= total} onClick={() => setFilter({ ...filter, from: filter.from + PAGE })}>
                    Next
                  </button>
                </div>
              )}
            </div>
          )}
        </Plate>
      </div>
    </>
  );
}
