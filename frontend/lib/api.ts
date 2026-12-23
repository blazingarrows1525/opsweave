const DEFAULT_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000";

let sessionApiKey = "";
let sessionBaseUrl = DEFAULT_BASE;

export function setSessionConfig(baseUrl: string, apiKey: string): void {
  sessionBaseUrl = (baseUrl || DEFAULT_BASE).replace(/\/+$/, "");
  sessionApiKey = apiKey.trim();
}

export function getSessionConfig(): { baseUrl: string; hasApiKey: boolean } {
  return { baseUrl: sessionBaseUrl, hasApiKey: sessionApiKey.length > 0 };
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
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
    const msg = body?.error?.message || `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return (await res.json()) as T;
}