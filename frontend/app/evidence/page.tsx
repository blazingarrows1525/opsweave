"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { ClaimKindBadge, PageHeader, StateBanner } from "@/components/ui";
import type { EvidenceItem, InvestigationSummary, VerifiedClaim } from "@/types/api";

export default function EvidencePage() {
  const listQ = useQuery({
    queryKey: ["investigations-recent"],
    queryFn: () => apiFetch<{ items: InvestigationSummary[] }>("/api/v1/investigations?limit=25"),
  });
  const [selected, setSelected] = useState("");
  const activeId = selected || listQ.data?.items[0]?.investigation_id || "";

  const evQ = useQuery({
    queryKey: ["evidence", activeId],
    queryFn: () =>
      apiFetch<{
        evidence_items: EvidenceItem[];
        historical_matches: EvidenceItem[];
        runbook_references: EvidenceItem[];
        verified_claims: VerifiedClaim[];
      }>(`/api/v1/investigations/${activeId}/evidence`),
    enabled: Boolean(activeId),
  });

  const allEv = [
    ...(evQ.data?.evidence_items ?? []),
    ...(evQ.data?.runbook_references ?? []),
    ...(evQ.data?.historical_matches ?? []),
  ];

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title="Evidence Explorer"
        subtitle="Inspect resolvable evidence records, SHA-256 hashes, trust levels, and claim verification."
        action={
          listQ.data && listQ.data.items.length > 0 ? (
            <select
              aria-label="Investigation"
              value={activeId}
              onChange={(e) => setSelected(e.target.value)}
              className="rounded bg-ops-panel border border-ops-border px-3 py-1.5 text-xs font-mono"
            >
              {listQ.data.items.map((i) => (
                <option key={i.investigation_id} value={i.investigation_id}>
                  {i.incident_id}
                </option>
              ))}
            </select>
          ) : undefined
        }
      />
      <StateBanner
        loading={listQ.isLoading || evQ.isLoading}
        error={listQ.error || evQ.error}
        empty={!listQ.isLoading && !activeId}
        emptyText="No investigations found. Run one to inspect claim-to-evidence provenance."
      />
      {evQ.data && (
        <div className="space-y-6">
          <div className="rounded-lg border border-ops-border bg-ops-panel p-5 space-y-3">
            <h2 className="text-sm font-semibold">Claim Verification Matrix</h2>
            {evQ.data.verified_claims.map((vc) => (
              <div key={vc.claim_id} className="border border-ops-border rounded p-3 text-xs space-y-1">
                <div className="flex gap-2 items-center">
                  <ClaimKindBadge kind={vc.claim_kind} />
                  <span className={`font-mono ${vc.supported ? "text-emerald-300" : "text-rose-300"}`}>
                    {vc.supported ? "SUPPORTED" : "REJECTED"}
                  </span>
                </div>
                <p>{vc.claim_text}</p>
              </div>
            ))}
          </div>
          <div className="rounded-lg border border-ops-border bg-ops-panel p-5 space-y-3">
            <h2 className="text-sm font-semibold">Resolved Evidence Pack ({allEv.length})</h2>
            {allEv.map((ev) => (
              <div key={ev.evidence_id} className="border border-ops-border rounded p-3 text-xs space-y-1">
                <div className="flex flex-wrap gap-2 items-center">
                  <span className="font-mono text-ops-accent">{ev.evidence_id}</span>
                  <span className="px-1.5 py-0.5 rounded bg-ops-panelAlt border border-ops-border font-mono text-[10px]">
                    {ev.evidence_type}
                  </span>
                  <span className="text-ops-muted font-mono text-[10px]">{ev.trust_level}</span>
                </div>
                <p className="text-ops-text">{ev.summary}</p>
                <p className="font-mono text-[10px] text-ops-muted break-all">
                  locator: {ev.exact_locator} | sha256: {ev.integrity_sha256 || "—"}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}