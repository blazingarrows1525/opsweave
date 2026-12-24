"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, Copy, ShieldCheck, ShieldX } from "lucide-react";
import { useMemo, useState } from "react";
import { AtmosphereBanner, SpotlightCard } from "@/components/motion-ui";
import { ClaimKindBadge, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import type { EvidenceItem, InvestigationSummary, VerifiedClaim } from "@/types/api";

export default function EvidencePage() {
  const listQ = useQuery({
    queryKey: ["investigations-recent"],
    queryFn: () => apiFetch<{ items: InvestigationSummary[] }>("/api/v1/investigations?limit=25"),
  });
  const [selected, setSelected] = useState("");
  const [trustFilter, setTrustFilter] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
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

  const allEv = useMemo(
    () => [
      ...(evQ.data?.evidence_items ?? []),
      ...(evQ.data?.runbook_references ?? []),
      ...(evQ.data?.historical_matches ?? []),
    ],
    [evQ.data],
  );
  const trustTiers = useMemo(() => Array.from(new Set(allEv.map((e) => e.trust_level))).sort(), [allEv]);
  const visibleEv = trustFilter ? allEv.filter((e) => e.trust_level === trustFilter) : allEv;
  const supportedCnt = (evQ.data?.verified_claims ?? []).filter((c) => c.supported).length;
  const rejectedCnt = (evQ.data?.verified_claims ?? []).length - supportedCnt;

  async function copySha(evId: string, sha: string) {
    try {
      await navigator.clipboard.writeText(sha);
      setCopiedId(evId);
      setTimeout(() => setCopiedId((cur) => (cur === evId ? null : cur)), 1600);
    } catch {
      // clipboard unavailable
    }
  }

  return (
    <div className="max-w-7xl mx-auto">
      <AtmosphereBanner
        imageSrc="/images/ornl-summit.jpg"
        imageAlt="Oak Ridge Summit supercomputer cabinets"
        kicker="VERIFIABLE PROVENANCE · SHA-256 · ZERO HALLUCINATION"
        title="Evidence Explorer"
        subtitle="Inspect resolvable evidence records, SHA-256 digests, trust tiers, and claim-level verification. Correlation is not causal certainty."
        action={
          listQ.data && listQ.data.items.length > 0 ? (
            <select aria-label="Investigation" value={activeId} onChange={(e) => { setSelected(e.target.value); setTrustFilter(""); }} className="rounded-lg bg-[#050810]/90 border border-ops-border px-3 py-2 text-xs font-mono text-ops-text max-w-full">
              {listQ.data.items.map((i) => (
                <option key={i.investigation_id} value={i.investigation_id}>{i.incident_id}</option>
              ))}
            </select>
          ) : undefined
        }
      />
      <StateBanner loading={listQ.isLoading || evQ.isLoading} error={listQ.error || evQ.error} empty={!listQ.isLoading && !activeId} emptyText="No investigations found. Run one to inspect claim-to-evidence provenance." />
      {evQ.data && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
            <SpotlightCard className="p-4"><p className="font-mono text-[10px] uppercase tracking-wider text-ops-muted">Verified Claims</p><p className="font-display text-2xl font-semibold text-emerald-300 mt-1 tabular-nums">{supportedCnt}</p></SpotlightCard>
            <SpotlightCard className="p-4"><p className="font-mono text-[10px] uppercase tracking-wider text-ops-muted">Rejected Claims</p><p className="font-display text-2xl font-semibold text-rose-300 mt-1 tabular-nums">{rejectedCnt}</p></SpotlightCard>
            <SpotlightCard className="p-4"><p className="font-mono text-[10px] uppercase tracking-wider text-ops-muted">Evidence Records</p><p className="font-display text-2xl font-semibold text-sky-300 mt-1 tabular-nums">{allEv.length}</p></SpotlightCard>
            <SpotlightCard className="p-4"><p className="font-mono text-[10px] uppercase tracking-wider text-ops-muted">Trust Tiers</p><p className="font-display text-2xl font-semibold text-amber-300 mt-1 tabular-nums">{trustTiers.length}</p></SpotlightCard>
          </div>
          <section className="ops-glass rounded-2xl p-5 space-y-3">
            <h2 className="font-display text-base font-semibold">Claim Verification Matrix</h2>
            {evQ.data.verified_claims.map((vc) => (
              <div key={vc.claim_id} className="rounded-xl border border-ops-border/70 bg-[#050810]/60 p-3.5 text-xs space-y-1.5">
                <div className="flex flex-wrap gap-2 items-center">
                  <ClaimKindBadge kind={vc.claim_kind} />
                  <span className={`inline-flex items-center gap-1 font-mono ${vc.supported ? "text-emerald-300" : "text-rose-300"}`}>
                    {vc.supported ? <ShieldCheck className="h-3.5 w-3.5" /> : <ShieldX className="h-3.5 w-3.5" />}
                    {vc.supported ? "SUPPORTED" : "REJECTED"}
                  </span>
                </div>
                <p className="text-ops-text leading-relaxed">{vc.claim_text}</p>
              </div>
            ))}
          </section>
          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-display text-base font-semibold">Resolved Evidence Pack ({visibleEv.length})</h2>
              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Trust tier filter">
                <button type="button" onClick={() => setTrustFilter("")} className={`px-2.5 py-1 rounded-full text-[11px] font-mono border ${!trustFilter ? "border-sky-400/50 bg-sky-400/15 text-sky-200" : "border-ops-border bg-ops-panel text-ops-muted"}`}>All</button>
                {trustTiers.map((t) => (
                  <button key={t} type="button" onClick={() => setTrustFilter(t)} className={`px-2.5 py-1 rounded-full text-[11px] font-mono border ${trustFilter === t ? "border-sky-400/50 bg-sky-400/15 text-sky-200" : "border-ops-border bg-ops-panel text-ops-muted"}`}>{t}</button>
                ))}
              </div>
            </div>
            <div className="space-y-3">
              {visibleEv.map((ev) => (
                <SpotlightCard key={ev.evidence_id} className="p-4 text-xs space-y-2">
                  <div className="flex flex-wrap gap-2 items-center">
                    <span className="font-mono text-sky-300">{ev.evidence_id}</span>
                    <span className="px-2 py-0.5 rounded-full bg-ops-panelAlt border border-ops-border font-mono text-[10px]">{ev.evidence_type}</span>
                    <span className="text-amber-200 font-mono text-[10px]">{ev.trust_level}</span>
                    {ev.integrity_sha256 && (
                      <button type="button" onClick={() => copySha(ev.evidence_id, ev.integrity_sha256!)} className="ml-auto inline-flex items-center gap-1 rounded border border-ops-border bg-[#050810]/70 px-2 py-0.5 font-mono text-[10px] text-ops-muted hover:text-sky-200 hover:border-sky-400/40">
                        {copiedId === ev.evidence_id ? <><Check className="h-3 w-3 text-emerald-300" /> Copied SHA-256</> : <><Copy className="h-3 w-3" /> {ev.integrity_sha256.slice(0, 12)}…</>}
                      </button>
                    )}
                  </div>
                  <p className="text-ops-text leading-relaxed">{ev.summary}</p>
                  <p className="font-mono text-[10.5px] text-ops-muted break-all">locator: {ev.exact_locator}</p>
                </SpotlightCard>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
