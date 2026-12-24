"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { Claim } from "@/components/claim";
import { ForPicked, InvestigationPicker } from "@/components/picked-investigation";
import { Choice, PageHead, Plate, Readouts, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { passage, shortName, words } from "@/lib/format";
import { plainFinding, signalOf, SIGNALS } from "@/lib/signals";
import type { EvidenceItem, VerifiedClaim } from "@/types/api";

interface Pack {
  evidence_items: EvidenceItem[];
  historical_matches: EvidenceItem[];
  runbook_references: EvidenceItem[];
  verified_claims: VerifiedClaim[];
}

const TRUST: Record<string, string> = {
  untrusted_telemetry: "Raw telemetry",
  approved_runbook: "Approved runbook",
  analyst_feedback: "Confirmed past incident",
  untrusted_document: "Unchecked document",
};
const TYPES: Record<string, string> = {
  metric_anomaly: "Metrics",
  log_anomaly: "Logs",
  trace_anomaly: "Traces",
  runbook_chunk: "Runbook",
  historical_incident: "Past incident",
  postmortem: "Postmortem",
};

function Fingerprint({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="key key-small font-mono text-[0.8rem]"
      aria-label={copied ? "Fingerprint copied" : "Copy the SHA-256 fingerprint"}
      title={value}
      onClick={() =>
        navigator.clipboard.writeText(value).then(
          () => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1600);
          },
          () => undefined, // the browser does not allow it
        )
      }
    >
      {copied ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
      {value.slice(0, 10)}
    </button>
  );
}

function RecordRow({ item, lit }: { item: EvidenceItem; lit: boolean }) {
  const signal = SIGNALS.find((s) => s.id === signalOf(item.evidence_type));
  const score = Number(item.structured_facts.score);
  const { title, text } =
    signal && Number.isFinite(score)
      ? { title: shortName(item.service_ids[0] ?? ""), text: `${plainFinding(signal.id, score, item.summary)}\n${item.summary}` }
      : passage(item.summary);
  return (
    <li id={item.evidence_id} data-lit={lit || undefined} className="sled scroll-mt-6 py-3.5 pl-6 pr-4 data-[lit]:shadow-[0_0_0_3px_#ffd21f,0_18px_30px_rgb(0_0_0/0.7)]">
      <i className="absolute bottom-3 left-2.5 top-3 w-1 rounded-sm" style={{ background: signal?.color ?? "#8b909c" }} aria-hidden="true" />
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <b className="font-semibold text-ops-lamp [overflow-wrap:anywhere]">{title}</b>
        <span className="chip">{TYPES[item.evidence_type] ?? words(item.evidence_type)}</span>
        <span className="chip">{TRUST[item.trust_level] ?? words(item.trust_level)}</span>
        <span className="ml-auto">{item.integrity_sha256 && <Fingerprint value={item.integrity_sha256} />}</span>
      </div>
      <p className="mt-1.5 whitespace-pre-line text-[0.95rem] leading-relaxed [overflow-wrap:anywhere]">{text}</p>
      <p className="mt-1.5 font-mono text-[0.8rem] text-ops-muted [overflow-wrap:anywhere]">{item.exact_locator}</p>
    </li>
  );
}

function Evidence({ id }: { id: string }) {
  const [trust, setTrust] = useState("");
  const [lit, setLit] = useState<string[]>([]);
  const query = useQuery({
    queryKey: ["evidence", id],
    queryFn: () => apiFetch<Pack>(`/api/v1/investigations/${id}/evidence`),
  });
  const pack = query.data;
  const records = pack ? [...pack.evidence_items, ...pack.runbook_references, ...pack.historical_matches] : [];
  const claims = pack?.verified_claims ?? [];
  const backed = claims.filter((c) => c.supported).length;

  function show(ids: string[]) {
    setTrust("");
    setLit(ids);
    // the filter may have hidden the record, so look for it after this render
    requestAnimationFrame(() => document.getElementById(ids[0])?.scrollIntoView({ block: "center", behavior: "smooth" }));
  }

  return (
    <>
      <StateBanner loading={query.isLoading} error={query.error} />
      {pack && (
        <div className="space-y-8">
          <Readouts
            items={[
              { label: "Claims backed by evidence", value: `${backed} of ${claims.length}` },
              { label: "Records", value: records.length },
              { label: "From the telemetry", value: pack.evidence_items.length },
              { label: "From the library", value: pack.runbook_references.length + pack.historical_matches.length },
            ]}
          />
          <Plate title="What OpsWeave claims" note="A claim only counts as backed if every record it cites exists, belongs to this incident and holds the numbers it quotes. That is still not proof of cause.">
            <ul className="space-y-2.5">
              {claims.map((claim) => (
                <Claim key={claim.claim_id} claim={claim} records={records}>
                  {claim.resolved_evidence_ids.length > 0 && (
                    <button type="button" className="key key-small" onClick={() => show(claim.resolved_evidence_ids)}>
                      {claim.resolved_evidence_ids.length === 1 ? "Show its record" : `Show its ${claim.resolved_evidence_ids.length} records`}
                    </button>
                  )}
                </Claim>
              ))}
            </ul>
          </Plate>
          <Plate
            title="The records"
            action={
              <Choice
                label="Trust level"
                value={trust}
                onChange={setTrust}
                options={[{ id: "", name: "All" }, ...[...new Set(records.map((r) => r.trust_level))].map((t) => ({ id: t, name: TRUST[t] ?? words(t) }))]}
              />
            }
          >
            <ul className="space-y-2.5">
              {records
                .filter((r) => !trust || r.trust_level === trust)
                .map((r) => (
                  <RecordRow key={r.evidence_id} item={r} lit={lit.includes(r.evidence_id)} />
                ))}
            </ul>
          </Plate>
        </div>
      )}
    </>
  );
}

export function View() {
  return (
    <>
      <PageHead title="Evidence Explorer" action={<InvestigationPicker />}>
        Every claim points to the records it rests on. A record&apos;s fingerprint shows whether anybody changed it.
      </PageHead>
      <ForPicked emptyText="Investigate an incident first. Its claims and records will appear here.">{(id) => <Evidence id={id} />}</ForPicked>
    </>
  );
}
