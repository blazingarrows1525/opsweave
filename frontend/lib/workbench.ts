import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useDemo } from "@/lib/queries";
import type { Workbench } from "@/types/workbench";

async function bundled<T>(file: string): Promise<T> {
  const res = await fetch(`/demo/${file}`);
  if (!res.ok) throw new Error(`The examples could not be loaded (${res.status}).`);
  return (await res.json()) as T;
}

/** The examples with their results. A connected backend gets the same examples to work out itself. */
export const useWorkbench = () => useQuery({ queryKey: ["workbench"], queryFn: () => bundled<Workbench>("workbench.json"), staleTime: Infinity });

/** A recording to look at: one of the examples, or a file of the visitor's own. */
export interface Source {
  example: string;
  own: { name: string; read: number; content: Record<string, unknown> } | null;
}

export interface Answer<T> {
  data: T | undefined;
  error: unknown;
  /** Still the answer to the previous question. */
  old: boolean;
}

/**
 * What the gate says about a recording. The demo shows the result that was worked out in advance;
 * with a connected backend the recording is sent there, and nothing here stands in for its answer.
 */
export function useAnswer<T>(path: "/api/v1/diff" | "/api/v1/verify" | "/api/v1/doctor", source: Source, settings: Record<string, string>, inDemo: T | undefined): Answer<T> {
  const demo = useDemo();
  const example = useQuery({
    queryKey: ["recording", source.example],
    queryFn: () => bundled<Record<string, unknown>>(`workbench/${source.example}.json`),
    enabled: !demo && !source.own && source.example !== "",
    staleTime: Infinity,
  });
  const recording = source.own?.content ?? example.data;
  const asked = useQuery({
    queryKey: ["gate", path, source.own ? `${source.own.name} ${source.own.read}` : source.example, settings],
    queryFn: ({ signal }) => apiFetch<T>(path, { method: "POST", body: JSON.stringify({ ...recording, ...settings }), signal }),
    enabled: !demo && recording !== undefined && settings.draft !== "",
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    retry: false,
  });
  if (demo) return { data: inDemo, error: null, old: false };
  return { data: asked.data, error: example.error ?? asked.error, old: asked.isPlaceholderData };
}

/** The value, once it has not changed for a moment. */
export function useSettled<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

// ---------------------------------------------------------------- the calibration (Milestone 35)

export const CALIBRATION = "exp_m35_evidence_gate_calibration_v1";

export interface Fired {
  n: number;
  fired: number;
  rate: number;
  ci95: [number, number];
}
type Tested = Record<"re2_healthy" | "re3_healthy" | "orca_healthy" | "re2_fault" | "re3_fault" | "orca_fault" | "nezha_fault", Fired>;
export interface Calibration {
  diff_gate_comparison: Record<"m31_uncalibrated_or" | "m35_re2_bonferroni_or" | "m35_re2_alpha05_2ofN_plus_silence", { results: Tested }>;
  memory_symptom_retrieval: { re2_loso_same_fault: { n: number; same_fault_hit_at_1: number; same_fault_hit_at_3: number } };
  verify_adversarial_suite: {
    n_incidents: number;
    truthful_false_block_rate: number;
    exaggerated_catch_rate: number;
    causal_overclaim_catch_rate: number;
    n_hard_silent_cases: number;
    silent_blind_spot_catch_rate: number;
  };
}

export const useCalibration = () => useQuery({ queryKey: ["model-metrics", CALIBRATION], queryFn: () => apiFetch<Calibration>(`/api/v1/models/${CALIBRATION}/metrics`) });

export const POLICY = { before: "m31_uncalibrated_or", balanced: "m35_re2_bonferroni_or", strict: "m35_re2_alpha05_2ofN_plus_silence" } as const;

/** The recordings the settings were tested on. Nezha has no healthy ones. */
export const TESTED_ON = [
  { name: "Failing machines and networks", note: "used to set the limits", healthy: "re2_healthy", fault: "re2_fault" },
  { name: "Code faults", note: "not used for the limits", healthy: "re3_healthy", fault: "re3_fault" },
  { name: "OpenRCA 2.0", note: "another team, 2.5 minutes of baseline", healthy: "orca_healthy", fault: "orca_fault" },
  { name: "Nezha", note: "another team, no healthy recordings", healthy: null, fault: "nezha_fault" },
] as const;
