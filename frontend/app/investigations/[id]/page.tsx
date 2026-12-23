"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { ClaimKindBadge, PageHeader, StateBanner, StatusBadge } from "@/components/ui";
import type { InvestigationReport } from "@/types/api";

export default function InvestigationWorkspacePage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [verdict, setVerdict] = useState<"confirmed" | "rejected" | "inconclusive">("confirmed");
  const [notes, setNotes] = useState("");
  const [savedMsg, setSavedMsg] = useState("");

  const q = useQuery({
    queryKey: ["investigation", id],
    queryFn: () => apiFetch<InvestigationReport>(`/api/v1/investigations/${id}`),
    enabled: Boolean(id),
  });

  const fbMut = useMutation({
    mutationFn: () =>
      apiFetch("/api/v1/feedback", {
        method: "POST",
        body: JSON.stringify({ investigation_id: id, verdict, notes }),
      }),
    onSuccess: () => {
      setSavedMsg("Feedback persisted to backend audit store.");
      setNotes("");
    },
  });

  const rep = q.data;

  function exportJson() {
    if (!rep) return;
    const blob = new Blob([JSON.stringify(rep, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${rep.investigation_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title={`Investigation ${id}`}
        subtitle={rep ? `${rep.incident_id} | modalities: ${rep.data_availability.join(", ") || "none"}` : "Loading persisted report"}
        action={
          rep ? (
            <button
              type="button"
              onClick={exportJson}
              className="px-3 py-1.5 rounded border border-ops-border bg-ops-panel hover:bg-ops-panelAlt text-xs font-mono"
            >
              Export JSON Report
            </button>
          ) : undefined
        }
      />
      <StateBanner loading={q.isLoading} error={q.error} />
      {rep && (
        <div className="space-y-6">
          <div className="rounded-lg border border-ops-border bg-ops-panel p-5 space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <StatusBadge status={rep.status} />
              <span className="text-xs font-mono text-ops-muted">
                graph={rep.graph_version} | provider={rep.provider_name} | model={rep.model_id}
              </span>
            </div>
            <p className="text-sm text-ops-text">{rep.summary}</p>
            {rep.abstention_reason && (
              <p className="text-xs font-mono text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded p-2.5">
                Abstention / Gate Reason: {rep.abstention_reason}
              </p>
            )}
          </div>

          <div className="grid lg:grid-cols-2 gap-6">
            <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
              <h2 className="text-sm font-semibold mb-3">Ranked Candidates (Score != Proven Cause)</h2>
              {rep.ranked_candidates.length === 0 ? (
                <p className="text-xs text-ops-muted">No candidates ranked.</p>
              ) : (
                <table className="w-full text-xs font-mono">
                  <thead className="text-ops-muted border-b border-ops-border">
                    <tr>
                      <th className="py-1.5 text-left">#</th>
                      <th className="py-1.5 text-left">Service</th>
                      <th className="py-1.5 text-right">Score</th>
                      <th className="py-1.5 text-right">Type</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-ops-border/50">
                    {rep.ranked_candidates.slice(0, 10).map((c) => (
                      <tr key={c.service_id}>
                        <td className="py-1.5">{c.rank}</td>
                        <td className="py-1.5">{c.service_id}</td>
                        <td className="py-1.5 text-right">{c.score.toFixed(4)}</td>
                        <td className="py-1.5 text-right text-ops-muted">
                          {c.score_is_probability ? "calibrated_prob" : "ranking_score"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>

            <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
              <h2 className="text-sm font-semibold mb-3">Verified Claims & Provenance</h2>
              <div className="space-y-3">
                {rep.verified_claims.map((vc) => (
                  <div key={vc.claim_id} className="rounded border border-ops-border bg-ops-panelAlt/40 p-3 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <ClaimKindBadge kind={vc.claim_kind} />
                      <span className={`text-[10px] font-mono ${vc.supported ? "text-emerald-300" : "text-rose-300"}`}>
                        {vc.supported ? "VERIFIED" : "UNSUPPORTED"}
                      </span>
                    </div>
                    <p className="text-xs text-ops-text">{vc.claim_text}</p>
                    <p className="text-[11px] font-mono text-ops-muted break-all">
                      refs: {vc.resolved_evidence_ids.join(", ") || "none"}
                      {vc.unresolved_evidence_ids.length > 0 && ` | UNRESOLVED: ${vc.unresolved_evidence_ids.join(", ")}`}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          </div>

          <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
            <h2 className="text-sm font-semibold mb-2">Safe Read-Only Next Checks</h2>
            <ul className="list-disc list-inside text-xs text-ops-muted space-y-1">
              {rep.read_only_next_checks.map((chk) => <li key={chk}>{chk}</li>)}
            </ul>
          </section>

          <section className="rounded-lg border border-ops-border bg-ops-panel p-5">
            <h2 className="text-sm font-semibold mb-3">Submit Analyst Feedback</h2>
            <div className="flex flex-wrap gap-3 items-start">
              <select
                value={verdict}
                onChange={(e) => setVerdict(e.target.value as "confirmed" | "rejected" | "inconclusive")}
                className="rounded bg-ops-panelAlt border border-ops-border px-3 py-1.5 text-xs"
              >
                <option value="confirmed">confirmed</option>
                <option value="rejected">rejected</option>
                <option value="inconclusive">inconclusive</option>
              </select>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Optional analyst rationale..."
                className="flex-1 min-w-[200px] rounded bg-ops-panelAlt border border-ops-border px-3 py-1.5 text-xs"
              />
              <button
                type="button"
                onClick={() => fbMut.mutate()}
                disabled={fbMut.isPending}
                className="px-4 py-1.5 rounded bg-ops-accent text-slate-950 font-medium text-xs"
              >
                Save Feedback
              </button>
            </div>
            {savedMsg && <p className="text-xs text-emerald-300 mt-2">{savedMsg}</p>}
            {fbMut.error && <p className="text-xs text-rose-300 mt-2">{fbMut.error.message}</p>}
          </section>
        </div>
      )}
    </div>
  );
}