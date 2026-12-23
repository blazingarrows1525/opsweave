"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { PageHeader, StateBanner } from "@/components/ui";
import type { IncidentItem, InvestigationReport } from "@/types/api";

export default function IncidentsPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [dataset, setDataset] = useState("");
  const [fault, setFault] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (dataset) qs.set("source_dataset", dataset);
  if (fault) qs.set("fault_type", fault);

  const q = useQuery({
    queryKey: ["incidents", dataset, fault, offset],
    queryFn: () => apiFetch<{ items: IncidentItem[]; total: number }>(`/api/v1/incidents?${qs.toString()}`),
  });

  const runMut = useMutation({
    mutationFn: (incidentId: string) =>
      apiFetch<InvestigationReport>(`/api/v1/incidents/${encodeURIComponent(incidentId)}/investigations`, {
        method: "POST",
        body: JSON.stringify({ enable_verifier: true }),
      }),
    onSuccess: (rep) => {
      qc.invalidateQueries({ queryKey: ["investigations-recent"] });
      qc.invalidateQueries({ queryKey: ["system-status"] });
      router.push(`/investigations/${rep.investigation_id}`);
    },
  });

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title="Incident Explorer"
        subtitle="Browse real benchmark incidents across RE1, RE2, and RE3 code-fault suites and trigger bounded LangGraph investigations."
      />
      <div className="flex flex-wrap gap-3 mb-5">
        <select
          aria-label="Filter by dataset"
          value={dataset}
          onChange={(e) => { setDataset(e.target.value); setOffset(0); }}
          className="rounded-md bg-ops-panel border border-ops-border px-3 py-1.5 text-sm"
        >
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
        <select
          aria-label="Filter by fault type"
          value={fault}
          onChange={(e) => { setFault(e.target.value); setOffset(0); }}
          className="rounded-md bg-ops-panel border border-ops-border px-3 py-1.5 text-sm"
        >
          <option value="">All Faults</option>
          {["cpu", "mem", "disk", "delay", "loss", "socket", "f1", "f2", "f3", "f4", "f5"].map((f) => (
            <option key={f} value={f}>{f}</option>
          ))}
        </select>
        <span className="ml-auto self-center text-xs text-ops-muted font-mono">
          {q.data ? `Showing ${offset + 1}-${Math.min(offset + limit, q.data.total)} of ${q.data.total}` : ""}
        </span>
      </div>

      {runMut.error && (
        <div className="mb-4 rounded-md border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">
          Failed to start investigation: {runMut.error.message}
        </div>
      )}

      <StateBanner
        loading={q.isLoading}
        error={q.error}
        empty={!q.isLoading && !q.error && (q.data?.items.length ?? 0) === 0}
        emptyText="No incidents match the selected filters."
      />

      {q.data && q.data.items.length > 0 && (
        <div tabIndex={0} role="region" aria-label="Scrollable table" className="rounded-lg border border-ops-border bg-ops-panel overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-ops-muted border-b border-ops-border">
              <tr>
                <th className="p-3">Incident ID</th>
                <th className="p-3">Dataset</th>
                <th className="p-3">Fault</th>
                <th className="p-3">Modalities</th>
                <th className="p-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ops-border/60">
              {q.data.items.map((inc) => (
                <tr key={inc.incident_id} className="hover:bg-ops-panelAlt/50">
                  <td className="p-3 font-mono text-xs">{inc.incident_id}</td>
                  <td className="p-3 text-xs">{inc.source_dataset}</td>
                  <td className="p-3 font-mono text-xs">{inc.fault_type || "—"}</td>
                  <td className="p-3">
                    <div className="flex gap-1.5 flex-wrap">
                      {inc.available_modalities.map((m) => (
                        <span key={m} className="px-1.5 py-0.5 rounded bg-ops-panelAlt border border-ops-border text-[10px] font-mono">
                          {m}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="p-3 text-right">
                    <button
                      type="button"
                      disabled={runMut.isPending}
                      onClick={() => runMut.mutate(inc.incident_id)}
                      className="px-3 py-1 rounded bg-ops-accent/15 text-ops-accent border border-ops-accent/30 hover:bg-ops-accent/25 text-xs font-medium disabled:opacity-50"
                    >
                      {runMut.isPending ? "Running..." : "Investigate"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex justify-between p-3 border-t border-ops-border text-xs">
            <button
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - limit))}
              className="px-3 py-1 rounded border border-ops-border disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={!q.data || offset + limit >= q.data.total}
              onClick={() => setOffset(offset + limit)}
              className="px-3 py-1 rounded border border-ops-border disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}