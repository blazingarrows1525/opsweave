"use client";

import dynamic from "next/dynamic";
import type { LoomModality, LoomTier } from "@/components/optical-loom-3d";
import type { DependencyEdge, RankedCandidate } from "@/types/api";

const DynamicOpticalLoom = dynamic(
  () => import("@/components/optical-loom-3d").then((m) => m.OpticalLoom3D),
  {
    ssr: false,
    loading: () => (
      <div className="h-[420px] w-full rounded-xl bg-[#04070e] border border-white/[0.06] flex flex-col items-center justify-center gap-2">
        <span className="h-2.5 w-2.5 rounded-full bg-sky-400 animate-pulse shadow-[0_0_16px_rgba(56,189,248,0.85)]" />
        <p className="font-mono text-[10.5px] tracking-[0.18em] uppercase text-ops-muted">
          Initializing optical array
        </p>
      </div>
    ),
  },
);

export function OpticalLoomLoader(props: {
  edges: DependencyEdge[];
  candidates: RankedCandidate[];
  height?: number;
  activeTier?: LoomTier;
  activeModality?: LoomModality;
  onSelectService?: (serviceId: string | null) => void;
}) {
  return <DynamicOpticalLoom {...props} />;
}
