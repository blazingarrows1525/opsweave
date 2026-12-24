"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { CREDITS } from "@/components/landing/credits";
import { PageHead, Plate, StateBanner } from "@/components/ui";
import { apiFetch, getSessionConfig, setSessionConfig } from "@/lib/api";
import { when, words } from "@/lib/format";
import { useDemo, useSystemStatus } from "@/lib/queries";

const SIGN_IN: Record<string, string> = {
  dev_unconfigured_keys: "Off, everybody is an admin",
  public_demo_readonly: "Open to read only",
  api_key_sha256: "With an API key",
};

const READINGS: Record<string, string> = {
  status: "State",
  timestamp_utc: "Last checked",
  incidents_indexed: "Recorded incidents",
  investigations_stored: "Reports stored",
  feedback_entries: "Feedback entries",
  runbook_chunks: "Runbook passages",
  historical_chunks: "Past incidents to compare with",
  postmortem_chunks: "Postmortem passages",
  multimodal_features_loaded: "Benchmark measurements loaded",
  prod_ranker_loaded: "Trained ranker loaded",
  prod_ranker_version: "Ranker version",
  dense_qdrant_loaded: "Search by meaning",
  experiments_available: "Experiments",
  remote_llm_enabled: "Sends data to an outside language model",
  auth_mode: "Sign-in",
  role: "Your role",
  snapshot_mode: "Shows demo data only",
  snapshot_version: "Demo version",
  snapshot_generated_at_utc: "Demo data made",
  demo_incidents_browsable: "Incidents in the demo",
};

function reading(key: string, value: unknown): string {
  if (typeof value === "boolean") return value ? "Yes" : "No";
  const text = String(value ?? "Not set");
  if (text === "ok") return "Running";
  if (key.endsWith("_utc")) return when(text);
  if (key === "auth_mode") return SIGN_IN[text] ?? words(text);
  return key === "role" ? words(text) : text;
}

export function View() {
  const client = useQueryClient();
  const status = useSystemStatus();
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [saved, setSaved] = useState(false);
  const [days, setDays] = useState(30);
  const demo = useDemo();
  useEffect(() => setBaseUrl(getSessionConfig().baseUrl), []);

  const preview = useMutation({
    mutationFn: () =>
      apiFetch<Record<string, unknown>>("/api/v1/admin/retention/purge", {
        method: "POST",
        body: JSON.stringify({ older_than_days: days, dry_run: true, include_pending_reviews: false }),
      }),
  });

  return (
    <>
      <PageHead title="Settings">Connect your own OpsWeave backend and check its health.</PageHead>
      <div className="grid items-start gap-8 xl:grid-cols-2">
        <div className="space-y-8">
          <Plate title="Connection" note="The address and the key stay in this browser tab. They are gone once you reload or close it.">
            <form
              className="space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                setSessionConfig(baseUrl, apiKey);
                setSaved(true);
                void client.invalidateQueries();
              }}
            >
              <label className="block space-y-1.5">
                <span className="font-semibold">Backend address</span>
                <input type="url" required value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} className="field" />
              </label>
              <label className="block space-y-1.5">
                <span className="font-semibold">API key</span>
                <input type="password" autoComplete="off" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="Only if your backend asks for one" className="field" />
              </label>
              <div className="flex flex-wrap items-center gap-4 pb-1">
                <button type="submit" className="key key-go">
                  Connect
                </button>
                <p role="status" className="text-ops-muted">
                  {saved && (demo ? "Saved, but this build only shows the bundled demo data." : "Saved. Every page now asks this backend.")}
                </p>
              </div>
            </form>
          </Plate>
          <Plate title="Health of the backend">
            <StateBanner loading={status.isLoading} error={status.error} />
            <dl>
              {Object.entries(status.data ?? {}).map(([key, value]) => (
                <div key={key} className="flex flex-wrap justify-between gap-x-6 border-t border-white/[0.08] py-2 first:border-0">
                  <dt className="text-ops-muted">{READINGS[key] ?? words(key)}</dt>
                  <dd className="[overflow-wrap:anywhere]">{reading(key, value)}</dd>
                </div>
              ))}
            </dl>
          </Plate>
        </div>
        <div className="space-y-8">
          <Plate title="Old records" note="See how many stored records are older than a number of days. This only counts them; nothing is deleted.">
            {demo ? (
              <p>The demo stores nothing. Connect your own backend with an admin key to use this.</p>
            ) : (
              <div className="flex flex-wrap items-end gap-4 pb-1">
                <label className="block space-y-1.5">
                  <span className="block font-semibold">Older than, in days</span>
                  <input type="number" min={1} max={3650} value={days} onChange={(e) => setDays(Number(e.target.value) || 30)} className="field w-36" />
                </label>
                <button type="button" className="key" disabled={preview.isPending} onClick={() => preview.mutate()}>
                  {preview.isPending ? "Counting" : "Count old records"}
                </button>
              </div>
            )}
            {preview.error && <p role="alert" className="mt-4 text-ops-bad">{preview.error.message}</p>}
            {preview.data && (
              <pre tabIndex={0} aria-label="Old records" className="well mt-4 overflow-x-auto p-4 font-mono text-[0.8rem]">
                {JSON.stringify(preview.data, null, 2)}
              </pre>
            )}
          </Plate>
          <Plate title="Photographs" note="Every photograph in OpsWeave shows a real machine room. They were cropped, darkened and used on 3D surfaces.">
            <ul>
              {CREDITS.map((c) => (
                <li key={c.url} className="border-t border-white/[0.08] py-2 first:border-0">
                  <a href={c.url} className="underline decoration-white/40 underline-offset-4 hover:decoration-ops-accent">
                    {c.title}
                  </a>
                  <span className="block text-[0.9rem] text-ops-muted">
                    {c.by}, {c.licence}
                  </span>
                </li>
              ))}
            </ul>
          </Plate>
        </div>
      </div>
    </>
  );
}
