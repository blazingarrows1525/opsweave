"use client";

import type { InvestigationStatus } from "@/types/api";

export function StatusBadge({ status }: { status: InvestigationStatus | string }) {
  const styles: Record<string, string> = {
    SUPPORTED_HYPOTHESIS: "bg-emerald-500/15 text-emerald-200 border-emerald-400/35",
    LOW_CONFIDENCE: "bg-amber-500/15 text-amber-200 border-amber-400/35",
    CONFLICTING_EVIDENCE: "bg-orange-500/15 text-orange-200 border-orange-400/35",
    INSUFFICIENT_EVIDENCE: "bg-rose-500/15 text-rose-200 border-rose-400/35",
    DATA_QUALITY_FAILURE: "bg-red-500/20 text-red-200 border-red-400/45",
    REQUIRES_HUMAN_REVIEW: "bg-purple-500/15 text-purple-200 border-purple-400/35",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-md border text-[11px] font-mono font-medium ${
        styles[status] || "bg-slate-500/15 text-slate-200 border-slate-400/30"
      }`}
    >
      {status}
    </span>
  );
}

export function ClaimKindBadge({ kind }: { kind: string }) {
  const map: Record<string, { label: string; cls: string }> = {
    observation: { label: "OBSERVED FACT", cls: "bg-sky-500/15 text-sky-200 border-sky-400/35" },
    model_prediction: {
      label: "MODEL PREDICTION",
      cls: "bg-purple-500/15 text-purple-200 border-purple-400/35",
    },
    derived_calculation: {
      label: "DERIVED CALC",
      cls: "bg-cyan-500/15 text-cyan-200 border-cyan-400/35",
    },
    interpretation: {
      label: "INTERPRETATION",
      cls: "bg-amber-500/15 text-amber-200 border-amber-400/35",
    },
  };
  const cfg = map[kind] || {
    label: kind.toUpperCase(),
    cls: "bg-slate-500/15 text-slate-200 border-slate-400/30",
  };
  return (
    <span className={`px-2 py-0.5 rounded-md border text-[10px] font-mono ${cfg.cls}`}>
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
      <div className="ops-glass rounded-xl p-6 text-sm text-ops-muted flex items-center gap-3">
        <span className="h-2.5 w-2.5 rounded-full bg-sky-400 animate-pulse" />
        <span>Loading live telemetry from OpsWeave backend…</span>
      </div>
    );
  }
  if (error) {
    return (
      <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-6 text-sm text-rose-200 backdrop-blur">
        Backend request failed: {error instanceof Error ? error.message : String(error)}
      </div>
    );
  }
  if (empty) {
    return (
      <div className="ops-glass rounded-xl p-6 text-sm text-ops-muted">{emptyText}</div>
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
    <header className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3 mb-6 pb-4 border-b border-ops-border/60">
      <div>
        <h1 className="font-display text-2xl sm:text-3xl font-semibold tracking-tight text-ops-text">
          {title}
        </h1>
        <p className="text-sm text-ops-muted mt-1">{subtitle}</p>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </header>
  );
}
