const ENV_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "";
const LOCAL_DEFAULT = "http://127.0.0.1:8000";

let sessionApiKey = "";
let sessionBaseUrl = ENV_BASE || LOCAL_DEFAULT;
let userConfiguredBackend = Boolean(ENV_BASE);

export function setSessionConfig(baseUrl: string, apiKey: string): void {
  const cleaned = (baseUrl || "").replace(/\/+$/, "");
  if (cleaned) {
    sessionBaseUrl = cleaned;
    userConfiguredBackend = true;
  } else {
    sessionBaseUrl = ENV_BASE || LOCAL_DEFAULT;
    userConfiguredBackend = Boolean(ENV_BASE);
  }
  sessionApiKey = apiKey.trim();
}

export function getSessionConfig(): { baseUrl: string; hasApiKey: boolean } {
  return { baseUrl: sessionBaseUrl, hasApiKey: sessionApiKey.length > 0 };
}

export function isStaticSnapshotMode(): boolean {
  if (process.env.NEXT_PUBLIC_DEMO_SNAPSHOT === "true") return true;
  if (userConfiguredBackend) return false;
  if (typeof window === "undefined") return false;
  const host = window.location.hostname;
  return host !== "localhost" && host !== "127.0.0.1" && host !== "::1";
}

/** The same question for the server, which does not know the address: only the public demo is built without settings. */
export function isBuiltAsDemo(): boolean {
  return process.env.NEXT_PUBLIC_DEMO_SNAPSHOT === "true" || !ENV_BASE;
}

async function fetchJsonStatic<T>(urlPath: string): Promise<T> {
  const res = await fetch(urlPath, { cache: "no-store" });
  if (!res.ok) throw new Error(`Static snapshot asset missing (${res.status}): ${urlPath}`);
  return (await res.json()) as T;
}

async function staticApiGet<T>(path: string): Promise<T> {
  const [pathname, rawQs = ""] = path.split("?");
  const params = new URLSearchParams(rawQs);

  if (pathname === "/api/v1/system/status") {
    return fetchJsonStatic<T>("/demo/status.json");
  }
  if (pathname === "/api/v1/models") {
    return fetchJsonStatic<T>("/demo/models.json");
  }
  if (pathname === "/api/v1/monitoring/drift") {
    return fetchJsonStatic<T>("/demo/drift.json");
  }
  const modMatch = pathname.match(/^\/api\/v1\/models\/([^/]+)\/metrics$/);
  if (modMatch) {
    return fetchJsonStatic<T>(`/demo/model_metrics/${encodeURIComponent(modMatch[1])}.json`);
  }
  if (pathname === "/api/v1/incidents") {
    const data = await fetchJsonStatic<{ items: Array<Record<string, unknown>>; total: number }>(
      "/demo/incidents.json"
    );
    const ds = params.get("source_dataset");
    const sys = params.get("system_id");
    const flt = params.get("fault_type");
    const filtered = data.items.filter((it) => {
      if (ds && it.source_dataset !== ds) return false;
      if (sys && it.system_id !== sys) return false;
      if (flt && it.fault_type !== flt) return false;
      return true;
    });
    return { items: filtered, total: filtered.length, limit: filtered.length, offset: 0 } as T;
  }
  if (pathname === "/api/v1/investigations") {
    return fetchJsonStatic<T>("/demo/investigations.json");
  }
  const invMatch = pathname.match(
    /^\/api\/v1\/investigations\/([^/]+)(?:\/(evidence|topology|timeline|attribution))?$/
  );
  if (invMatch) {
    const bundle = await fetchJsonStatic<{
      report: unknown;
      evidence: unknown;
      topology: unknown;
      timeline: unknown;
      attribution: unknown;
    }>(`/demo/investigations/${encodeURIComponent(invMatch[1])}.json`);
    const sub = invMatch[2];
    if (sub === "evidence") return bundle.evidence as T;
    if (sub === "topology") return bundle.topology as T;
    if (sub === "timeline") return bundle.timeline as T;
    if (sub === "attribution") return bundle.attribution as T;
    return bundle.report as T;
  }
  if (pathname === "/api/v1/knowledge/search") {
    const q = (params.get("q") || "").toLowerCase();
    const topK = Number(params.get("top_k") || "8");
    const sourceType = params.get("source_type") || "";
    const toks = q.split(/[^a-z0-9]+/).filter((t) => t.length >= 2);
    const data = await fetchJsonStatic<{ items: Array<Record<string, unknown>> }>(
      "/demo/knowledge_chunks.json"
    );
    const filtered = sourceType
      ? data.items.filter((it) => {
          const sf = it.structured_facts as Record<string, unknown> | undefined;
          return String(sf?.source_type ?? it.evidence_type) === sourceType;
        })
      : data.items;
    const scored = filtered
      .map((it) => {
        const hay = String(it._search_text || "");
        let score = 0;
        for (const tok of toks) {
          if (hay.includes(tok)) score += 1;
        }
        return { it, score };
      })
      .filter((x) => (toks.length === 0 ? true : x.score > 0))
      .sort((a, b) => b.score - a.score)
      .slice(0, topK)
      .map((x, idx) => {
        const clean = { ...x.it };
        delete clean._search_text;
        return { ...clean, retrieval_rank: idx + 1, relevance_score: Number((x.score / Math.max(1, toks.length)).toFixed(4)) };
      });
    return { query: q, method: "static_snapshot_keyword", items: scored } as T;
  }
  throw new Error(`Endpoint not included in static snapshot: ${pathname}`);
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || "GET").toUpperCase();
  if (isStaticSnapshotMode()) {
    if (method !== "GET") {
      throw new Error(
        "Read-only static demo snapshot. Connect a live FastAPI backend in Settings to run new investigations, ingest postmortems, or save feedback."
      );
    }
    return staticApiGet<T>(path);
  }
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (sessionApiKey) {
    headers["X-API-Key"] = sessionApiKey;
  }
  const res = await fetch(`${sessionBaseUrl}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const message: string | undefined = body?.error?.message;
    // said in the backend's own terms when the role is too low; a proxy in front of it may refuse for other reasons
    if (res.status === 403 && message?.includes("lacks required permission")) {
      throw new Error("You can only read on this backend. To do this, enter a key with more rights in Settings.");
    }
    throw new Error(message || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}
