"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { PageHeader, StateBanner, StatusBadge } from "@/components/ui";
import type { InvestigationSummary, SystemStatus } from "@/types/api";

export default function CommandCentrePage() {
  const statusQ = useQuery({
    queryKey: ["system-status"],
    queryFn: () => apiFetch<SystemStatus>("/api/v1/system/status"),
  });
  const invQ = useQuery({
    queryKey: ["investigations-recent"],
    queryFn: () => apiFetch<{ items: InvestigationSummary[]; total: number }>("/api/v1/investigations?limit=10"),
  });

  const st = statusQ.data;
  const kpis = [
    { label: "Indexed Incidents", value: st ? String(st.incidents_indexed) : "—" },
    { label: "Stored Investigations", value: st ? String(st.investigations_stored) : "—" },
    { label: "Runbook Chunks", value: st ? String(st.runbook_chunks) : "—" },
    { label: "Historical Incident Chunks", value: st ? String(st.historical_chunks) : "—" },
    { label: "Saved Experiments", value: st ? String(st.experiments_available) : "—" },
    { label: "Remote LLM Egress", value: st ? (st.remote_llm_enabled ? "ENABLED" : "DISABLED") : "—" },
  ];

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title="Command Centre"
        subtitle="Live operational overview connected directly to the OpsWeave FastAPI backend."
        action={
          <Link
            href="/incidents"
            className="px-4 py-2 rounded-md bg-ops-accent text-slate-950 font-medium text-sm hover:opacity-90"
          >
            Explore Incidents
          </Link>
        }
      />
      <StateBanner loading={statusQ.isLoading} error={statusQ.error} />
      {st && (
        <div className="grid grid-cols-2 lg:grid-cols-3 gap-4 mb-8">
          {kpis.map((k) => (
            <div key={k.label} className="rounded-lg border border-ops-border bg-ops-panel p-4">
              <p className="text-xs text-ops-muted uppercase tracking-wider">{k.label}</p>
              <p className="text-2xl font-semibold font-mono mt-1 text-ops-text">{k.value}</p>
            </div>
          ))}
        </div>
      )}

      <section className="rounded-lg border border-ops-border bg-ops-panel overflow-hidden">
        <div className="px-5 py-3.5 border-b border-ops-border flex items-center justify-between">
          <h2 className="text-sm font-semibold">Recent Investigations</h2>
          <span className="text-xs text-ops-muted font-mono">
            {invQ.data ? `${invQ.data.total} total` : ""}
          </span>
        </div>
        <div className="p-4">
          <StateBanner
            loading={invQ.isLoading}
            error={invQ.error}
            empty={!invQ.isLoading && !invQ.error && (invQ.data?.items.length ?? 0) === 0}
            emptyText="No investigations executed yet. Open Incident Explorer and trigger one on real benchmark telemetry."
          />
          {invQ.data && invQ.data.items.length > 0 && (
            <div tabIndex={0} role="region" aria-label="Scrollable table" className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-ops-muted border-b border-ops-border">
                  <tr>
                    <th className="py-2 pr-4">Investigation</th>
                    <th className="py-2 pr-4">Incident</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Top Candidate</th>
                    <th className="py-2">Score</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-ops-border/60">
                  {invQ.data.items.map((inv) => (
                    <tr key={inv.investigation_id} className="hover:bg-ops-panelAlt/60">
                      <td className="py-2.5 pr-4 font-mono text-xs">
                        <Link href={`/investigations/${inv.investigation_id}`} className="text-ops-accent hover:underline">
                          {inv.investigation_id}
                        </Link>
                      </td>
                      <td className="py-2.5 pr-4 font-mono text-xs">{inv.incident_id}</td>
                      <td className="py-2.5 pr-4"><StatusBadge status={inv.status} /></td>
                      <td className="py-2.5 pr-4 font-mono text-xs">{inv.top_candidate_service_id || "—"}</td>
                      <td className="py-2.5 font-mono text-xs">
                        {inv.top_candidate_score !== null ? inv.top_candidate_score.toFixed(4) : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}