"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Choice, StateBanner } from "@/components/ui";
import { useWorkbench, type Source } from "@/lib/workbench";
import type { Mode } from "@/types/workbench";
import { Compare } from "./compare";
import { Draft } from "./draft";
import { Health } from "./health";
import { Past } from "./past";
import { Setup } from "./setup";

const TOOLS = [
  { id: "draft", name: "Check a draft" },
  { id: "compare", name: "Compare a release" },
  { id: "health", name: "Health check" },
  { id: "past", name: "Past incidents" },
  { id: "setup", name: "Use it yourself" },
] as const;
type Tool = (typeof TOOLS)[number]["id"];

export function View() {
  const asked = useSearchParams().get("tool");
  const tool: Tool = TOOLS.find((t) => t.id === asked)?.id ?? "draft";
  const { data, error } = useWorkbench();
  // a draft is checked against the same recording that the comparison shows
  const [source, setSource] = useState<Source>({ example: "slow", own: null });
  const [mode, setMode] = useState<Mode>("balanced");

  return (
    <div className="space-y-8">
      <Choice<Tool> label="Tool" options={TOOLS} value={tool} onChange={(id) => window.history.replaceState(null, "", `?tool=${id}`)} />
      <StateBanner loading={!data && !error} error={error} />
      {data && (
        <div key={tool}>
          {tool === "draft" && <Draft data={data} source={source} onSource={setSource} />}
          {tool === "compare" && <Compare data={data} source={source} onSource={setSource} mode={mode} onMode={setMode} />}
          {tool === "health" && <Health data={data} />}
          {tool === "past" && <Past data={data} />}
          {tool === "setup" && <Setup commands={data.commands} />}
        </div>
      )}
    </div>
  );
}
