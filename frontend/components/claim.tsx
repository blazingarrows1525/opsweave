import { ShieldCheck, ShieldX } from "lucide-react";
import { claimKind } from "@/components/ui";
import { count, shortName } from "@/lib/format";
import { plainFinding, signalOf } from "@/lib/signals";
import type { EvidenceItem, VerifiedClaim } from "@/types/api";

/** What a claim says in everyday words, or null for a kind of claim that is not known here. */
function plainClaim(claim: VerifiedClaim, records: EvidenceItem[]): string | null {
  const record = records.find((r) => r.evidence_id === claim.resolved_evidence_ids[0]);
  const signal = record && signalOf(record.evidence_type);
  const score = Number(record?.structured_facts.score);
  if (claim.claim_kind === "observation" && signal && Number.isFinite(score)) {
    const what = plainFinding(signal, score, record.summary);
    return `${shortName(record.service_ids[0] ?? "")}: ${what.charAt(0).toLowerCase()}${what.slice(1)}`;
  }
  const ranked = /^ML ranker scored (\S+) highest \(score=([\d.]+)/.exec(claim.claim_text);
  if (ranked) return `${shortName(ranked[1])} ranks first with a score of ${Number(ranked[2]).toFixed(2)}`;
  const found = /^Retrieved (\d+) reference document/.exec(claim.claim_text);
  if (found) return `The library holds ${count(Number(found[1]), "similar passage")}`;
  return null;
}

/** One claim: whether its evidence backs it, what it says, and below that the exact words that were checked. */
export function Claim({ claim, records, children }: { claim: VerifiedClaim; records: EvidenceItem[]; children?: React.ReactNode }) {
  const plain = plainClaim(claim, records);
  return (
    <li className="sled flex flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3.5">
      <div className="min-w-[min(100%,300px)] flex-1">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className={`chip ${claim.supported ? "chip-ok" : "chip-bad"}`}>
            {claim.supported ? <ShieldCheck className="h-4 w-4" aria-hidden="true" /> : <ShieldX className="h-4 w-4" aria-hidden="true" />}
            {claim.supported ? "Backed" : "Not backed"}
          </span>
          <span className="chip">{claimKind(claim.claim_kind)}</span>
        </div>
        <p className="mt-2 leading-relaxed text-ops-lamp [overflow-wrap:anywhere]">{plain ?? claim.claim_text}</p>
        {plain && <p className="mt-1 text-[0.9rem] leading-relaxed text-ops-muted [overflow-wrap:anywhere]">{claim.claim_text}</p>}
        {claim.unresolved_evidence_ids.length > 0 && (
          <p className="mt-1 text-[0.9rem] text-ops-bad [overflow-wrap:anywhere]">Missing records: {claim.unresolved_evidence_ids.join(", ")}</p>
        )}
      </div>
      {children}
    </li>
  );
}
