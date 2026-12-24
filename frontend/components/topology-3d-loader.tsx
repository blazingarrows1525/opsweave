"use client";

import dynamic from "next/dynamic";
import type { DependencyEdge, RankedCandidate } from "@/types/api";
import type { CameraPreset } from "./topology-3d";

const Topology3DInner = dynamic(
  () => import("./topology-3d").then((m) => m.Topology3D),
  {
    ssr: false,
    loading: () => (
      <div className="w-full h-full min-h-[300px] rounded-xl ops-grid-backdrop bg-[#03050a] flex items-center justify-center">
        <p className="text-xs font-mono text-sky-300/80 animate-pulse">
          Initializing 3D Spatial Topology Engine…
        </p>
      </div>
    ),
  },
);

export function Topology3DLoader(props: {
  edges: DependencyEdge[];
  candidates: RankedCandidate[];
  height?: number;
  autoRotate?: boolean;
  preset?: CameraPreset;
  presetSeq?: number;
  showLabels?: boolean;
  selectedService?: string | null;
  replayProgress?: number;
  onSelectService?: (serviceId: string | null) => void;
  ariaLabel?: string;
}) {
  return <Topology3DInner {...props} />;
}
