"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { PageHeader, StateBanner } from "@/components/ui";
import type { EvidenceItem } from "@/types/api";

export default function KnowledgePage() {
  const [queryInput, setQueryInput] = useState("network delay upstream self-time");
  const [activeQuery, setActiveQuery] = useState("network delay upstream self-time");
  const [method, setMethod] = useState("rrf_hybrid");

  const q = useQuery({
    queryKey: ["knowledge", activeQuery, method],
    queryFn: () =>
      apiFetch<{ items: EvidenceItem[] }>(
        `/api/v1/knowledge/search?q=${encodeURIComponent(activeQuery)}&method=${method}&top_k=8`,
      ),
    enabled: Boolean(activeQuery.trim()),
  });

  return (
    <div className="max-w-7xl mx-auto">
      <PageHeader
        title="Knowledge Centre"
        subtitle="Hybrid retrieval (BM25 lexical + TF-IDF cosine + RRF) across approved runbooks and historical incidents."
      />
      <form
        className="flex flex-wrap gap-3 mb-5"
        onSubmit={(e) => {
          e.preventDefault();
          setActiveQuery(queryInput);
        }}
      >
        <input
          value={queryInput}
          onChange={(e) => setQueryInput(e.target.value)}
          className="flex-1 min-w-[240px] rounded-md bg-ops-panel border border-ops-border px-3 py-2 text-sm"
          aria-label="Search knowledge"
          placeholder="Search runbooks or historical incidents..."
        />
        <select
          aria-label="Search method"
          value={method}
          onChange={(e) => setMethod(e.target.value)}
          className="rounded-md bg-ops-panel border border-ops-border px-3 py-2 text-sm font-mono"
        >
          <option value="rrf_hybrid">rrf_hybrid</option>
          <option value="bm25_lexical">bm25_lexical</option>
          <option value="tfidf_cosine">tfidf_cosine</option>
        </select>
        <button type="submit" className="px-4 py-2 rounded-md bg-ops-accent text-slate-950 font-medium text-sm">
          Search
        </button>
      </form>
      <StateBanner
        loading={q.isLoading}
        error={q.error}
        empty={!q.isLoading && !q.error && (q.data?.items.length ?? 0) === 0}
        emptyText="No matching runbooks or historical incidents found."
      />
      <div className="space-y-3">
        {(q.data?.items ?? []).map((item) => (
          <article key={item.evidence_id} className="rounded-lg border border-ops-border bg-ops-panel p-4 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
              <span className="text-ops-accent">{item.exact_locator}</span>
              <span className="text-ops-muted">score={item.relevance_score?.toFixed(5)} (relevance, not truth probability)</span>
              <span className="ml-auto text-ops-muted">{item.trust_level}</span>
            </div>
            <p className="text-xs text-ops-text whitespace-pre-wrap">{item.summary}</p>
          </article>
        ))}
      </div>
    </div>
  );
}