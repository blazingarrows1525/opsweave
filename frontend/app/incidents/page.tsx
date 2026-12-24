"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Search, UploadCloud, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { AtmosphereBanner, SpotlightCard } from "@/components/motion-ui";
import { StateBanner } from "@/components/ui";
import { apiFetch, isStaticSnapshotMode } from "@/lib/api";
import type { IncidentItem, InvestigationReport } from "@/types/api";

const SAMPLE_METRICS_CSV = [
  "time,service,cpu,latency_90",
  "1705353900,api-gateway,0.22,18",
  "1705353930,api-gateway,0.24,19",
  "1705353960,api-gateway,0.23,20",
  "1705353990,api-gateway,0.25,22",
  "1705354020,api-gateway,0.34,62",
  "1705354050,api-gateway,0.38,78",
  "1705354080,api-gateway,0.35,70",
  "1705353900,payments,0.25,14",
  "1705353930,payments,0.24,15",
  "1705353960,payments,0.26,14",
  "1705353990,payments,0.25,15",
  "1705354020,payments,0.92,240",
  "1705354050,payments,0.95,310",
  "1705354080,payments,0.93,295",
].join("\n");

const MOD_STYLE: Record<string, string> = {
  metrics: "border-sky-400/35 bg-sky-500/10 text-sky-200",
  logs: "border-amber-400/35 bg-amber-500/10 text-amber-200",
  traces: "border-emerald-400/35 bg-emerald-500/10 text-emerald-200",
};

export default function IncidentsPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [dataset, setDataset] = useState("");
  const [fault, setFault] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [showUpload, setShowUpload] = useState(false);
  const [caseId, setCaseId] = useState("byo-payment-spike-01");
  const [systemId, setSystemId] = useState("shop");
  const [alertTime, setAlertTime] = useState("1705354005");
  const [metricsCsv, setMetricsCsv] = useState(SAMPLE_METRICS_CSV);
  const [logsJsonl, setLogsJsonl] = useState("");
  const [tracesCsv, setTracesCsv] = useState("");
  const staticMode = isStaticSnapshotMode();
  const limit = 25;

  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (dataset) qs.set("source_dataset", dataset);
  if (fault) qs.set("fault_type", fault);

  const q = useQuery({
    queryKey: ["incidents", dataset, fault, offset],
    queryFn: () =>
      apiFetch<{ items: IncidentItem[]; total: number }>(`/api/v1/incidents?${qs.toString()}`),
  });

  const filteredItems = useMemo(() => {
    const raw = q.data?.items ?? [];
    const term = search.trim().toLowerCase();
    if (!term) return raw;
    return raw.filter(
      (inc) =>
        inc.incident_id.toLowerCase().includes(term) ||
        inc.source_dataset.toLowerCase().includes(term) ||
        (inc.fault_type ?? "").toLowerCase().includes(term),
    );
  }, [q.data, search]);

  const runMut = useMutation({
    mutationFn: (incidentId: string) =>
      apiFetch<InvestigationReport>(
        `/api/v1/incidents/${encodeURIComponent(incidentId)}/investigations`,
        { method: "POST", body: JSON.stringify({ enable_verifier: true }) },
      ),
    onSuccess: (rep) => {
      qc.invalidateQueries({ queryKey: ["investigations-recent"] });
      qc.invalidateQueries({ queryKey: ["system-status"] });
      router.push(`/investigations/${rep.investigation_id}`);
    },
  });

  const uploadMut = useMutation({
    mutationFn: () =>
      apiFetch<{ investigation: InvestigationReport }>("/api/v1/investigations/from-telemetry", {
        method: "POST",
        body: JSON.stringify({
          source_case_id: caseId.trim(),
          system_id: systemId.trim(),
          format: "tabular",
          alert_time: alertTime.trim() ? Number(alertTime.trim()) : null,
          metrics_csv: metricsCsv.trim() || null,
          logs_jsonl: logsJsonl.trim() || null,
          traces_csv: tracesCsv.trim() || null,
          enable_verifier: true,
        }),
      }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["incidents"] });
      qc.invalidateQueries({ queryKey: ["investigations-recent"] });
      qc.invalidateQueries({ queryKey: ["system-status"] });
      router.push(`/investigations/${res.investigation.investigation_id}`);
    },
  });

  return (
    <div className="max-w-7xl mx-auto">
      <AtmosphereBanner
        imageSrc="/images/cern-server-aisle.jpg"
        imageAlt="Research datacenter server corridor"
        kicker="RCAEVAL 9/9 SUITES · 735 CASES + BYO UPLOAD"
        title="Incident Explorer"
        subtitle="Browse real benchmark incidents across RE1, RE2, and RE3 code-fault suites or upload your own CSV/JSONL telemetry to trigger a bounded LangGraph investigation."
        action={
          <button
            type="button"
            onClick={() => setShowUpload((v) => !v)}
            className="ops-signal-btn inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-sky-400 text-slate-950 font-semibold text-sm border border-sky-300/60"
          >
            {showUpload ? <X className="h-4 w-4" /> : <UploadCloud className="h-4 w-4" />}
            {showUpload ? "Close Upload Studio" : "Upload Telemetry"}
          </button>
        }
      />

      {showUpload && (
        <SpotlightCard className="p-5 mb-6 space-y-4 border-sky-400/30">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-base font-semibold">
                BYO Telemetry Upload Studio (POST /api/v1/investigations/from-telemetry)
              </h2>
              <p className="text-xs text-ops-muted">
                Runs inside an isolated ephemeral temp directory and stores only the redacted report.
              </p>
            </div>
            <span className="font-mono text-[10px] rounded border border-emerald-400/35 bg-emerald-500/10 px-2 py-0.5 text-emerald-200">
              1 MiB request cap · read-only
            </span>
          </div>
          {staticMode ? (
            <p className="text-xs font-mono text-amber-200 bg-amber-500/10 border border-amber-400/30 rounded-lg p-3">
              Static snapshot mode is read-only. Connect a live FastAPI backend in Settings or run{" "}
              <code>opsweave investigate --metrics path/to/metrics.csv</code>.
            </p>
          ) : (
            <div className="space-y-3">
              <div className="grid sm:grid-cols-3 gap-3">
                <label className="block space-y-1">
                  <span className="text-[11px] font-mono text-ops-muted">Case ID</span>
                  <input value={caseId} onChange={(e) => setCaseId(e.target.value)} className="w-full rounded-lg bg-[#050810] border border-ops-border px-3 py-2 text-xs font-mono" />
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-mono text-ops-muted">System ID</span>
                  <input value={systemId} onChange={(e) => setSystemId(e.target.value)} className="w-full rounded-lg bg-[#050810] border border-ops-border px-3 py-2 text-xs font-mono" />
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-mono text-ops-muted">Alert Time (unix s)</span>
                  <input value={alertTime} onChange={(e) => setAlertTime(e.target.value)} className="w-full rounded-lg bg-[#050810] border border-ops-border px-3 py-2 text-xs font-mono" />
                </label>
              </div>
              <label className="block space-y-1">
                <span className="text-[11px] font-mono text-ops-muted">Metrics CSV (pre-loaded synthetic sample)</span>
                <textarea rows={5} value={metricsCsv} onChange={(e) => setMetricsCsv(e.target.value)} className="w-full rounded-lg bg-[#050810] border border-ops-border p-3 text-xs font-mono" />
              </label>
              <div className="grid sm:grid-cols-2 gap-3">
                <label className="block space-y-1">
                  <span className="text-[11px] font-mono text-ops-muted">Optional Logs JSONL</span>
                  <textarea rows={3} value={logsJsonl} onChange={(e) => setLogsJsonl(e.target.value)} placeholder='{"timestamp":1705354025,"container_name":"payments","message":"timeout"}' className="w-full rounded-lg bg-[#050810] border border-ops-border p-2.5 text-xs font-mono" />
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-mono text-ops-muted">Optional Traces CSV</span>
                  <textarea rows={3} value={tracesCsv} onChange={(e) => setTracesCsv(e.target.value)} placeholder="traceID,spanID,serviceName,parentSpanID,startTime,duration,statusCode" className="w-full rounded-lg bg-[#050810] border border-ops-border p-2.5 text-xs font-mono" />
                </label>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <button type="button" disabled={uploadMut.isPending} onClick={() => uploadMut.mutate()} className="ops-signal-btn px-4 py-2 rounded-lg bg-emerald-400 text-slate-950 font-semibold text-xs disabled:opacity-50">
                  {uploadMut.isPending ? "Running Investigation…" : "Run Investigation"}
                </button>
                {uploadMut.error && <p className="text-xs font-mono text-rose-300">{uploadMut.error.message}</p>}
              </div>
            </div>
          )}
        </SpotlightCard>
      )}

      <div className="ops-glass rounded-xl p-3 flex flex-wrap gap-3 mb-5 items-center">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="h-4 w-4 text-ops-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input aria-label="Search visible incidents" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Filter by incident ID, suite, or fault…" className="w-full rounded-lg bg-[#050810] border border-ops-border pl-9 pr-3 py-1.5 text-sm text-ops-text" />
        </div>
        <select aria-label="Filter by dataset" value={dataset} onChange={(e) => { setDataset(e.target.value); setOffset(0); }} className="rounded-lg bg-[#050810] border border-ops-border px-3 py-1.5 text-xs font-mono">
          <option value="">All Datasets</option>
          <option value="RE2-OB">RE2-OB (Multimodal)</option>
          <option value="RE3-OB">RE3-OB (Code Faults)</option>
          <option value="RE2-SS">RE2-SS (Sock Shop MM)</option>
          <option value="RE2-TT">RE2-TT (Train Ticket MM)</option>
          <option value="RE3-SS">RE3-SS (Sock Shop Code)</option>
          <option value="RE3-TT">RE3-TT (Train Ticket Code)</option>
          <option value="RE1-OB">RE1-OB (Metrics)</option>
          <option value="RE1-SS">RE1-SS (Sock Shop)</option>
          <option value="RE1-TT">RE1-TT (Train Ticket)</option>
        </select>
        <select aria-label="Filter by fault type" value={fault} onChange={(e) => { setFault(e.target.value); setOffset(0); }} className="rounded-lg bg-[#050810] border border-ops-border px-3 py-1.5 text-xs font-mono">
          <option value="">All Faults</option>
          {["cpu", "mem", "disk", "delay", "loss", "socket", "f1", "f2", "f3", "f4", "f5"].map((f) => (
            <option key={f} value={f}>{f}</option>
          ))}
        </select>
        <span className="text-xs text-ops-muted font-mono">
          {q.data ? `Showing ${q.data.total === 0 ? 0 : offset + 1}-${Math.min(offset + limit, q.data.total)} of ${q.data.total}` : ""}
        </span>
      </div>

      {runMut.error && (
        <div className="mb-4 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">
          Failed to start investigation: {runMut.error.message}
        </div>
      )}

      <StateBanner loading={q.isLoading} error={q.error} empty={!q.isLoading && !q.error && filteredItems.length === 0} emptyText="No incidents match the selected filters." />

      {filteredItems.length > 0 && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="ops-glass rounded-2xl overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-[11px] font-mono uppercase tracking-wider text-ops-muted border-b border-ops-border/70">
              <tr>
                <th className="p-3.5">Incident ID</th>
                <th className="p-3.5">Dataset</th>
                <th className="p-3.5">Fault</th>
                <th className="p-3.5">Modalities</th>
                <th className="p-3.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/50">
              {filteredItems.map((inc) => (
                <tr key={inc.incident_id} className="hover:bg-sky-400/[0.04] transition-colors">
                  <td className="p-3.5 font-mono text-xs text-sky-200">{inc.incident_id}</td>
                  <td className="p-3.5 text-xs font-mono text-ops-muted">{inc.source_dataset}</td>
                  <td className="p-3.5 font-mono text-xs">
                    {inc.fault_type ? <span className="rounded border border-ops-border bg-[#050810]/70 px-2 py-0.5 text-ops-text">{inc.fault_type}</span> : "—"}
                  </td>
                  <td className="p-3.5">
                    <div className="flex gap-1.5 flex-wrap">
                      {inc.available_modalities.map((m) => (
                        <span key={m} className={`px-2 py-0.5 rounded-full border text-[10px] font-mono ${MOD_STYLE[m] ?? "border-ops-border bg-ops-panelAlt text-ops-muted"}`}>{m}</span>
                      ))}
                    </div>
                  </td>
                  <td className="p-3.5 text-right">
                    <button type="button" disabled={runMut.isPending} onClick={() => runMut.mutate(inc.incident_id)} className="ops-signal-btn inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-400/15 text-sky-200 border border-sky-400/35 hover:bg-sky-400/25 text-xs font-mono font-medium disabled:opacity-50">
                      {runMut.isPending ? "Running..." : "Investigate"}
                      <ArrowRight className="h-3 w-3" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex justify-between p-3.5 border-t border-ops-border/70 text-xs font-mono">
            <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))} className="px-3 py-1.5 rounded-lg border border-ops-border bg-[#050810]/60 hover:border-sky-400/40 disabled:opacity-40">Previous</button>
            <button type="button" disabled={!q.data || offset + limit >= q.data.total} onClick={() => setOffset(offset + limit)} className="px-3 py-1.5 rounded-lg border border-ops-border bg-[#050810]/60 hover:border-sky-400/40 disabled:opacity-40">Next</button>
          </div>
        </div>
      )}
    </div>
  );
}
