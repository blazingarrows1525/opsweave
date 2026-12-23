"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch, getSessionConfig, setSessionConfig } from "@/lib/api";
import { PageHeader } from "@/components/ui";
import type { SystemStatus } from "@/types/api";

export default function SettingsPage() {
  const qc = useQueryClient();
  const initial = getSessionConfig();
  const [baseUrl, setBaseUrl] = useState(initial.baseUrl);
  const [apiKey, setApiKey] = useState("");
  const [msg, setMsg] = useState("");

  const statusQ = useQuery({
    queryKey: ["system-status"],
    queryFn: () => apiFetch<SystemStatus>("/api/v1/system/status"),
  });

  function apply() {
    setSessionConfig(baseUrl, apiKey);
    qc.invalidateQueries();
    setMsg("Session API settings updated (API key kept in memory only, never persisted to localStorage).");
  }

  return (
    <div className="max-w-4xl mx-auto">
      <PageHeader
        title="Settings / Admin"
        subtitle="Configure backend connection and inspect security/auth status. Keys stay in browser memory only."
      />
      <div className="rounded-lg border border-ops-border bg-ops-panel p-5 space-y-4 mb-6">
        <div>
          <label htmlFor="api-base-url" className="block text-xs text-ops-muted mb-1">FastAPI Base URL</label>
          <input
            id="api-base-url"
            value={baseUrl}
            onChange={(e) => setBaseUrl(e.target.value)}
            className="w-full rounded bg-ops-panelAlt border border-ops-border px-3 py-2 text-sm font-mono"
          />
        </div>
        <div>
          <label htmlFor="api-key" className="block text-xs text-ops-muted mb-1">Optional X-API-Key (for RBAC-enforced deployments)</label>
          <input
            type="password"
            id="api-key"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="Kept in memory only"
            className="w-full rounded bg-ops-panelAlt border border-ops-border px-3 py-2 text-sm font-mono"
          />
        </div>
        <button
          type="button"
          onClick={apply}
          className="px-4 py-2 rounded bg-ops-accent text-slate-950 font-medium text-sm"
        >
          Apply & Refresh
        </button>
        {msg && <p className="text-xs text-emerald-300">{msg}</p>}
      </div>
      <div className="rounded-lg border border-ops-border bg-ops-panel p-5 text-xs font-mono space-y-1.5">
        <p className="text-sm font-sans font-semibold mb-2">Backend Diagnostics</p>
        {statusQ.data ? (
          Object.entries(statusQ.data).map(([k, v]) => (
            <div key={k} className="flex justify-between border-b border-ops-border/40 py-1">
              <span className="text-ops-muted">{k}</span>
              <span>{String(v)}</span>
            </div>
          ))
        ) : (
          <p className="text-ops-muted">{statusQ.error ? String(statusQ.error) : "Loading..."}</p>
        )}
      </div>
    </div>
  );
}