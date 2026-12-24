"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FilePlus2, ShieldAlert, ShieldCheck, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Choice, PageHead, Plate, SearchField, StateBanner } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { count, passage } from "@/lib/format";
import { useDemo } from "@/lib/queries";
import type { EvidenceItem } from "@/types/api";

const SOURCES = [
  { id: "", name: "Everything" },
  { id: "runbook_chunk", name: "Runbooks" },
  { id: "postmortem", name: "Postmortems" },
  { id: "historical_incident", name: "Past incidents" },
] as const;
type Source = (typeof SOURCES)[number]["id"];

const KINDS: Record<string, string> = { runbook_chunk: "Runbook", postmortem: "Postmortem", historical_incident: "Past incident" };

const METHODS = [
  { id: "rrf_hybrid", name: "Best of both" },
  { id: "bm25_lexical", name: "Exact words" },
  { id: "tfidf_cosine", name: "Similar wording" },
];

interface Receipt {
  doc_id: string;
  status: string;
  indexed_chunks: number;
  quarantined_chunks: number;
  redactions_applied: number;
}

const TEMPLATE = `# Postmortem: Checkout latency spike
- **Document ID:** \`PM-LOCAL-001\`
- **System:** \`ob\`
- **Applies to:** \`checkoutservice\`, \`ob\`

## Summary
Elevated p95 latency observed after an upstream retry storm.
`;

function AddPostmortem() {
  const demo = useDemo();
  const client = useQueryClient();
  const [docId, setDocId] = useState("PM-LOCAL-001");
  const [text, setText] = useState(TEMPLATE);
  const add = useMutation({
    mutationFn: () => apiFetch<Receipt>("/api/v1/knowledge/postmortems", { method: "POST", body: JSON.stringify({ doc_id: docId, markdown: text }) }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["knowledge"] });
      void client.invalidateQueries({ queryKey: ["system-status"] });
    },
  });

  if (demo) {
    return (
      <Plate title="Add a postmortem">
        <p className="max-w-[70ch] leading-relaxed">
          This demo cannot store documents.{" "}
          <Link href="/settings" className="underline decoration-white/40 underline-offset-4 hover:decoration-ops-accent">
            Connect your own backend
          </Link>
          , or run this on your computer:
        </p>
        <pre tabIndex={0} aria-label="Command to add a postmortem" className="well mt-3 overflow-x-auto px-4 py-3 font-mono text-[0.85rem]">
          opsweave ingest-postmortem path/to/file.md
        </pre>
      </Plate>
    );
  }
  const receipt = add.data;
  return (
    <Plate title="Add a postmortem" note="Secrets are blacked out before the text is stored. A document that tries to give OpsWeave orders is locked away as a whole. You need a key with the analyst or admin role.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        <label className="block max-w-sm space-y-1.5">
          <span className="block font-semibold">Document ID</span>
          <input required value={docId} onChange={(e) => setDocId(e.target.value)} className="field" />
        </label>
        <label className="block space-y-1.5">
          <span className="block font-semibold">Text, as Markdown, up to 64 KB</span>
          <textarea required rows={9} value={text} onChange={(e) => setText(e.target.value)} className="field font-mono text-[0.82rem]" />
        </label>
        <div className="flex flex-wrap items-center gap-4 pb-1">
          <button type="submit" disabled={add.isPending} className="key key-go">
            {add.isPending ? "Checking" : "Check and add"}
          </button>
          {add.error && <p role="alert" className="text-ops-bad">{add.error.message}</p>}
          {receipt && (
            <p role="status" className="flex flex-wrap items-center gap-3">
              {receipt.status === "quarantined" ? (
                <span className="chip chip-bad">
                  <ShieldAlert className="h-4 w-4" aria-hidden="true" /> Locked away
                </span>
              ) : (
                <span className="chip chip-ok">
                  <ShieldCheck className="h-4 w-4" aria-hidden="true" /> Added
                </span>
              )}
              {receipt.doc_id}: {count(receipt.indexed_chunks, "passage")} added, {receipt.quarantined_chunks} locked away, {count(receipt.redactions_applied, "secret")} blacked out
            </p>
          )}
        </div>
      </form>
    </Plate>
  );
}

function Passage({ item }: { item: EvidenceItem }) {
  const kind = String(item.structured_facts?.source_type ?? item.evidence_type);
  const { title, text } = passage(item.summary);
  return (
    <li className="sled px-4 py-4 sm:px-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <b className="min-w-0 flex-1 text-[1.05rem] font-semibold text-ops-lamp [overflow-wrap:anywhere]">{title}</b>
        <span className="chip">{KINDS[kind] ?? kind}</span>
        {item.trust_level === "untrusted_document" && <span className="chip chip-warn">Unchecked</span>}
      </div>
      <p className="mt-2 max-w-[85ch] whitespace-pre-line text-[0.96rem] leading-relaxed [overflow-wrap:anywhere]">
        {text}
      </p>
      <p className="mt-2 font-mono text-[0.8rem] text-ops-muted [overflow-wrap:anywhere]">{item.exact_locator}</p>
    </li>
  );
}

export function View() {
  const demo = useDemo();
  const [draft, setDraft] = useState("cpu saturation in payment");
  const [asked, setAsked] = useState(draft);
  const [method, setMethod] = useState(METHODS[0].id);
  const [source, setSource] = useState<Source>("");
  const [adding, setAdding] = useState(false);
  const query = useQuery({
    queryKey: ["knowledge", asked, method, source],
    queryFn: () => {
      const params = new URLSearchParams({ q: asked, method, top_k: "10" });
      if (source) params.set("source_type", source);
      return apiFetch<{ items: EvidenceItem[] }>(`/api/v1/knowledge/search?${params}`);
    },
    enabled: Boolean(asked.trim()),
  });
  const found = query.data?.items ?? [];

  return (
    <>
      <PageHead
        title="Knowledge Centre"
        action={
          <button type="button" className="key key-go" aria-expanded={adding} onClick={() => setAdding(!adding)}>
            {adding ? <X className="h-4 w-4" aria-hidden="true" /> : <FilePlus2 className="h-4 w-4" aria-hidden="true" />}
            {adding ? "Close" : "Add a postmortem"}
          </button>
        }
      >
        Search the runbooks, postmortems and past incidents that OpsWeave quotes from.
      </PageHead>
      <div className="space-y-8">
        {adding && <AddPostmortem />}
        <Plate>
          <form
            className="mb-4 flex flex-wrap items-center gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              setAsked(draft);
            }}
          >
            <SearchField label="Search the library" value={draft} onChange={setDraft} placeholder="What went wrong?" />
            {!demo && (
              <select aria-label="Search method" value={method} onChange={(e) => setMethod(e.target.value)} className="field w-auto">
                {METHODS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            )}
            <button type="submit" className="key">
              Search
            </button>
          </form>
          <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
            <Choice label="Source" options={SOURCES} value={source} onChange={setSource} />
            {query.data && <p role="status" className="text-ops-muted">{count(found.length, "passage")}, best match first</p>}
          </div>
          <StateBanner loading={query.isLoading} error={query.error} />
          {query.data && found.length === 0 && <p className="text-ops-muted">Nothing in the library matches. Try fewer or other words.</p>}
          <ul className="space-y-3">
            {found.map((item) => (
              <Passage key={item.evidence_id} item={item} />
            ))}
          </ul>
        </Plate>
      </div>
    </>
  );
}
