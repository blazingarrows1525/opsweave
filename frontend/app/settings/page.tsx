"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, ShieldCheck, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { AtmosphereBanner, SpotlightCard } from "@/components/motion-ui";
import { apiFetch, getSessionConfig, isStaticSnapshotMode, setSessionConfig } from "@/lib/api";
import type { SystemStatus } from "@/types/api";

export default function SettingsPage() {
  const qc = useQueryClient();
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [msg, setMsg] = useState("");
  const [olderDays, setOlderDays] = useState(30);
  const [staticMode, setStaticMode] = useState(false);
  useEffect(() => {
    setBaseUrl(getSessionConfig().baseUrl);
    setStaticMode(isStaticSnapshotMode());
  }, []);

  const statusQ = useQuery({
    queryKey: ["system-status"],
    queryFn: () => apiFetch<SystemStatus>("/api/v1/system/status"),
  });

  const purgeMut = useMutation({
    mutationFn: () =>
      apiFetch<Record<string, unknown>>("/api/v1/admin/retention/purge", {
        method: "POST",
        body: JSON.stringify({ older_than_days: olderDays, dry_run: true, include_pending_reviews: false }),
      }),
  });

  function apply() {
    setSessionConfig(baseUrl, apiKey);
    qc.invalidateQueries();
    setMsg("Session API settings updated (API key kept in memory only, never persisted to localStorage).");
  }

  return (
    <div className="max-w-5xl mx-auto">
      <AtmosphereBanner imageSrc="/images/cern-server-aisle.jpg" imageAlt="Research datacenter server hall" kicker="ADMINISTRATION · SECURITY · RBAC" title="Settings / Admin" subtitle="Configure backend connection, inspect diagnostics, and preview retention policies. API keys stay strictly in browser memory." />
      <SpotlightCard className="p-6 space-y-4 mb-6">
        <div className="flex items-center gap-2"><KeyRound className="h-4 w-4 text-sky-300" /><h2 className="font-display text-base font-semibold">Live FastAPI Connection</h2></div>
        <div>
          <label htmlFor="api-base-url" className="block text-xs font-mono text-ops-muted mb-1">FastAPI Base URL</label>
          <input id="api-base-url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} className="w-full rounded-lg bg-[#050810] border border-ops-border px-3 py-2 text-sm font-mono" />
        </div>
        <div>
          <label htmlFor="api-key" className="block text-xs font-mono text-ops-muted mb-1">Optional X-API-Key (for RBAC-enforced deployments)</label>
          <input type="password" id="api-key" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="Kept in memory only" className="w-full rounded-lg bg-[#050810] border border-ops-border px-3 py-2 text-sm font-mono" />
        </div>
        <button type="button" onClick={apply} className="ops-signal-btn px-4 py-2 rounded-lg bg-sky-400 text-slate-950 font-semibold text-sm border border-sky-300/60">Apply &amp; Refresh</button>
        {msg && <p className="text-xs text-emerald-300 font-mono">{msg}</p>}
      </SpotlightCard>
      <SpotlightCard className="p-6 space-y-3 mb-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2"><Trash2 className="h-4 w-4 text-amber-300" /><h2 className="font-display text-base font-semibold">Retention Purge Preview (Dry-Run)</h2></div>
          <span className="font-mono text-[10px] rounded border border-emerald-400/35 bg-emerald-500/10 px-2 py-0.5 text-emerald-200">dry_run = true · preserves pending reviews</span>
        </div>
        {staticMode ? (
          <p className="text-xs font-mono text-ops-muted">Unavailable in read-only static snapshot mode. Connect a live backend with an admin API key to preview retention candidates.</p>
        ) : (
          <div className="flex flex-wrap items-end gap-3">
            <label className="space-y-1">
              <span className="block text-[11px] font-mono text-ops-muted">Older than (days)</span>
              <input type="number" min={1} max={3650} value={olderDays} onChange={(e) => setOlderDays(Number(e.target.value) || 30)} className="w-28 rounded-lg bg-[#050810] border border-ops-border px-3 py-1.5 text-xs font-mono" />
            </label>
            <button type="button" disabled={purgeMut.isPending} onClick={() => purgeMut.mutate()} className="ops-signal-btn px-3.5 py-2 rounded-lg border border-amber-400/40 bg-amber-500/10 text-amber-200 text-xs font-mono hover:bg-amber-500/20 disabled:opacity-50">{purgeMut.isPending ? "Checking…" : "Preview Candidates"}</button>
            {purgeMut.error && <p className="text-xs font-mono text-rose-300">{purgeMut.error.message}</p>}
          </div>
        )}
        {purgeMut.data && <pre className="rounded-lg bg-[#050810] border border-ops-border p-3 text-[11px] font-mono text-sky-100 overflow-x-auto">{JSON.stringify(purgeMut.data, null, 2)}</pre>}
      </SpotlightCard>
      <div className="ops-glass rounded-2xl p-6 text-xs font-mono space-y-2">
        <div className="flex items-center gap-2 mb-2"><ShieldCheck className="h-4 w-4 text-emerald-300" /><h2 className="font-display text-base font-semibold">Backend Diagnostics</h2></div>
        {statusQ.data ? (
          Object.entries(statusQ.data).map(([k, v]) => (
            <div key={k} className="flex flex-wrap justify-between gap-2 border-b border-ops-border/40 py-1.5">
              <span className="text-ops-muted">{k}</span>
              <span className="text-sky-200 break-all">{String(v)}</span>
            </div>
          ))
        ) : (
          <p className="text-ops-muted">{statusQ.error ? String(statusQ.error) : "Loading..."}</p>
        )}
      </div>
    </div>
  );
}
