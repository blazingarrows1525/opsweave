"use client";

import type { InvestigationStatus } from "@/types/api";

export function StatusBadge({ status }: { status: InvestigationStatus | string }) {
  const styles: Record<string, string> = {
    SUPPORTED_HYPOTHESIS: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    LOW_CONFIDENCE: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    CONFLICTING_EVIDENCE: "bg-orange-500/15 text-orange-300 border-orange-500/30",
    INSUFFICIENT_EVIDENCE: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    DATA_QUALITY_FAILURE: "bg-red-500/20 text-red-300 border-red-500/40",
    REQUIRES_HUMAN_REVIEW: "bg-purple-500/15 text-purple-300 border-purple-500/30",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-mono font-medium ${
        styles[status] || "bg-slate-500/15 text-slate-300 border-slate-500/30"
      }`}
    >
      {status}
    </span>
  );
}

export function ClaimKindBadge({ kind }: { kind: string }) {
  const map: Record<string, { label: string; cls: string }> = {
    observation: { label: "OBSERVED FACT", cls: "bg-sky-500/15 text-sky-300 border-sky-500/30" },
    model_prediction: {
      label: "MODEL PREDICTION",
      cls: "bg-purple-500/15 text-purple-300 border-purple-500/30",
    },
    derived_calculation: {
      label: "DERIVED CALC",
      cls: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
    },
    interpretation: {
      label: "INTERPRETATION",
      cls: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    },
  };
  const cfg = map[kind] || { label: kind.toUpperCase(), cls: "bg-slate-500/15 text-slate-300 border-slate-500/30" };
  return (
    <span className={`px-2 py-0.5 rounded border text-[10px] font-mono ${cfg.cls}`}>
      {cfg.label}
    </span>
  );
}

export function StateBanner({
  loading,
  error,
  empty,
  emptyText = "No records found.",
}: {
  loading?: boolean;
  error?: unknown;
  empty?: boolean;
  emptyText?: string;
}) {
  if (loading) {
    return (
      <div className="rounded-lg border border-ops-border bg-ops-panel p-6 text-sm text-ops-muted">
        Loading live data from FastAPI backend...
      </div>
    );
  }
  if (error) {
    return (
      <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-200">
        Backend request failed: {error instanceof Error ? error.message : String(error)}
      </div>
    );
  }
  if (empty) {
    return (
      <div className="rounded-lg border border-ops-border bg-ops-panel p-6 text-sm text-ops-muted">
        {emptyText}
      </div>
    );
  }
  return null;
}

export function PageHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle: string;
  action?: React.ReactNode;
}) {
  return (
    <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mb-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-ops-text">{title}</h1>
        <p className="text-sm text-ops-muted mt-1">{subtitle}</p>
      </div>
      {action}
    </header>
  );
}