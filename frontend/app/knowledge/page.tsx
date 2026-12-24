"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FilePlus2, Search, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { useState } from "react";
import { AtmosphereBanner, SpotlightCard } from "@/components/motion-ui";
import { StateBanner } from "@/components/ui";
import { apiFetch, isStaticSnapshotMode } from "@/lib/api";
import type { EvidenceItem } from "@/types/api";

const SOURCE_FILTERS = [
  { id: "", label: "All Sources" },
  { id: "runbook_chunk", label: "Approved Runbooks" },
  { id: "postmortem", label: "Postmortems" },
  { id: "historical_incident", label: "Historical Incidents" },
];

interface IngestReceipt {
  doc_id: string;
  status: string;
  indexed_chunks: number;
  quarantined_chunks: number;
  redactions_applied: number;
  trust_level: string;
  integrity_sha256: string;
}

export default function KnowledgePage() {
  const qc = useQueryClient();
  const [queryInput, setQueryInput] = useState("sparse log JSD saturation healthy placebo");
  const [activeQuery, setActiveQuery] = useState("sparse log JSD saturation healthy placebo");
  const [method, setMethod] = useState("rrf_hybrid");
  const [sourceType, setSourceType] = useState("");
  const [showIngest, setShowIngest] = useState(false);
  const [docId, setDocId] = useState("PM-LOCAL-001");
  const [mdBody, setMdBody] = useState(
    "# Postmortem: Checkout Latency Spike\n" +
      "- **Document ID:** `PM-LOCAL-001`\n" +
      "- **System:** `ob`\n" +
      "- **Applies to:** `checkoutservice`, `ob`\n\n" +
      "## Summary\nElevated p95 latency observed after upstream retry storm.\n",
  );
  const staticMode = isStaticSnapshotMode();

  const q = useQuery({
    queryKey: ["knowledge", activeQuery, method, sourceType],
    queryFn: () => {
      const qs = new URLSearchParams({
        q: activeQuery,
        method,
        top_k: "10",
      });
      if (sourceType) qs.set("source_type", sourceType);
      return apiFetch<{ items: EvidenceItem[] }>(`/api/v1/knowledge/search?${qs.toString()}`);
    },
    enabled: Boolean(activeQuery.trim()),
  });

  const ingestMut = useMutation({
    mutationFn: () =>
      apiFetch<IngestReceipt>("/api/v1/knowledge/postmortems", {
        method: "POST",
        body: JSON.stringify({ doc_id: docId, markdown: mdBody.replaceAll("\\n", "\n") }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["knowledge"] });
      qc.invalidateQueries({ queryKey: ["system-status"] });
    },
  });

  return (
    <div className="max-w-7xl mx-auto">
      <AtmosphereBanner
        imageSrc="/images/ornl-summit.jpg"
        imageAlt="Oak Ridge Summit supercomputer cabinets"
        kicker="HYBRID RAG · BM25 + TF-IDF + RRF · PHASE 7"
        title="Knowledge Centre"
        subtitle="Search approved runbooks, benchmark-derived postmortems, and historical incident signatures with secret redaction and whole-document prompt-injection quarantine."
        action={
          <button
            type="button"
            onClick={() => setShowIngest((v) => !v)}
            className="ops-signal-btn inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-sky-400 text-slate-950 font-semibold text-sm border border-sky-300/60"
          >
            {showIngest ? <X className="h-4 w-4" /> : <FilePlus2 className="h-4 w-4" />}
            {showIngest ? "Close Drawer" : "Ingest Postmortem"}
          </button>
        }
      />

      {showIngest && (
        <SpotlightCard className="p-5 mb-6 space-y-4 border-sky-400/30">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-base font-semibold">
                Ingest Redacted Postmortem (POST /api/v1/knowledge/postmortems)
              </h2>
              <p className="text-xs text-ops-muted">
                Requires analyst/admin API key on a live backend. Secrets are redacted before
                persistence; any prompt-injection hit quarantines the entire document.
              </p>
            </div>
            <span className="font-mono text-[10px] rounded border border-amber-400/35 bg-amber-500/10 px-2 py-0.5 text-amber-200">
              trust_level = untrusted_document
            </span>
          </div>

          {staticMode ? (
            <p className="text-xs font-mono text-amber-200 bg-amber-500/10 border border-amber-400/30 rounded-lg p-3">
              Static snapshot mode is read-only. Connect a live OpsWeave FastAPI backend in Settings
              or use CLI: <code>opsweave ingest-postmortem path/to/file.md</code>.
            </p>
          ) : (
            <div className="space-y-3">
              <div className="grid sm:grid-cols-3 gap-3">
                <label className="block space-y-1">
                  <span className="text-[11px] font-mono text-ops-muted">Document ID</span>
                  <input
                    value={docId}
                    onChange={(e) => setDocId(e.target.value)}
                    className="w-full rounded-lg bg-[#050810] border border-ops-border px-3 py-2 text-xs font-mono"
                  />
                </label>
              </div>
              <label className="block space-y-1">
                <span className="text-[11px] font-mono text-ops-muted">Markdown Content (&le; 64 KiB)</span>
                <textarea
                  rows={6}
                  value={mdBody}
                  onChange={(e) => setMdBody(e.target.value)}
                  className="w-full rounded-lg bg-[#050810] border border-ops-border p-3 text-xs font-mono"
                />
              </label>
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={ingestMut.isPending}
                  onClick={() => ingestMut.mutate()}
                  className="ops-signal-btn px-4 py-2 rounded-lg bg-emerald-400 text-slate-950 font-semibold text-xs disabled:opacity-50"
                >
                  {ingestMut.isPending ? "Scanning & Indexing…" : "Scan, Redact & Index"}
                </button>
                {ingestMut.error && (
                  <p className="text-xs text-rose-300 font-mono">
                    {ingestMut.error instanceof Error
                      ? ingestMut.error.message
                      : String(ingestMut.error)}
                  </p>
                )}
              </div>
              {ingestMut.data && (
                <div className="rounded-lg border border-ops-border bg-[#050810]/80 p-3 text-xs font-mono flex flex-wrap items-center gap-3">
                  {ingestMut.data.status === "quarantined" ? (
                    <span className="inline-flex items-center gap-1 text-rose-300">
                      <ShieldAlert className="h-4 w-4" /> QUARANTINED
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-emerald-300">
                      <ShieldCheck className="h-4 w-4" /> INDEXED
                    </span>
                  )}
                  <span className="text-ops-muted">doc={ingestMut.data.doc_id}</span>
                  <span className="text-sky-200">indexed={ingestMut.data.indexed_chunks}</span>
                  <span className="text-amber-200">quarantined={ingestMut.data.quarantined_chunks}</span>
                  <span className="text-violet-200">redactions={ingestMut.data.redactions_applied}</span>
                </div>
              )}
            </div>
          )}
        </SpotlightCard>
      )}

      <form
        className="ops-glass rounded-xl p-3 flex flex-wrap gap-3 mb-4"
        onSubmit={(e) => {
          e.preventDefault();
          setActiveQuery(queryInput);
        }}
      >
        <div className="relative flex-1 min-w-[220px]">
          <Search className="h-4 w-4 text-ops-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            value={queryInput}
            onChange={(e) => setQueryInput(e.target.value)}
            className="w-full rounded-lg bg-[#050810] border border-ops-border pl-9 pr-3 py-2 text-sm text-ops-text"
            aria-label="Search knowledge"
            placeholder="Search runbooks, postmortems, or historical incidents…"
          />
        </div>
        <select
          aria-label="Search method"
          value={method}
          onChange={(e) => setMethod(e.target.value)}
          className="rounded-lg bg-[#050810] border border-ops-border px-3 py-2 text-xs font-mono"
        >
          <option value="rrf_hybrid">rrf_hybrid</option>
          <option value="bm25_lexical">bm25_lexical</option>
          <option value="tfidf_cosine">tfidf_cosine</option>
        </select>
        <button
          type="submit"
          className="ops-signal-btn px-4 py-2 rounded-lg bg-sky-400 text-slate-950 font-semibold text-sm"
        >
          Search
        </button>
      </form>

      <div className="flex flex-wrap gap-2 mb-5" role="group" aria-label="Source filter">
        {SOURCE_FILTERS.map((f) => (
          <button
            key={f.id || "all"}
            type="button"
            onClick={() => setSourceType(f.id)}
            className={`px-3 py-1.5 rounded-full text-xs font-mono border transition-colors ${
              sourceType === f.id
                ? "border-sky-400/50 bg-sky-400/15 text-sky-200"
                : "border-ops-border bg-ops-panel/70 text-ops-muted hover:text-ops-text"
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      <StateBanner
        loading={q.isLoading}
        error={q.error}
        empty={!q.isLoading && !q.error && (q.data?.items.length ?? 0) === 0}
        emptyText="No matching runbooks, postmortems, or historical incidents found."
      />

      <div className="space-y-3">
        {(q.data?.items ?? []).map((item) => {
          const stype = String(item.structured_facts?.source_type ?? item.evidence_type);
          return (
            <SpotlightCard key={item.evidence_id} className="p-4 space-y-2">
              <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                <span className="text-sky-300">{item.exact_locator}</span>
                <span
                  className={`rounded border px-1.5 py-0.5 text-[10px] ${
                    stype === "postmortem"
                      ? "border-amber-400/35 bg-amber-500/10 text-amber-200"
                      : stype === "runbook_chunk"
                        ? "border-emerald-400/35 bg-emerald-500/10 text-emerald-200"
                        : "border-slate-500/35 bg-slate-500/10 text-slate-200"
                  }`}
                >
                  {stype}
                </span>
                <span className="text-ops-muted">
                  score={item.relevance_score?.toFixed(5)} (relevance, not truth probability)
                </span>
                <span className="ml-auto text-ops-muted">{item.trust_level}</span>
              </div>
              <p className="text-xs text-ops-text whitespace-pre-wrap leading-relaxed">
                {item.summary}
              </p>
            </SpotlightCard>
          );
        })}
      </div>
    </div>
  );
}
