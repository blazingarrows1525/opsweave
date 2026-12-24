"use client";

import { Background, Controls, MarkerType, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { useMemo } from "react";
import { ForPicked, InvestigationPicker } from "@/components/picked-investigation";
import { IncidentRoom } from "@/components/room/incident-room";
import { buildRoom } from "@/components/room/model";
import { PageHead, Plate, StateBanner } from "@/components/ui";
import { count, ordinal } from "@/lib/format";
import { useInvestigation } from "@/lib/queries";
import type { InvestigationReport } from "@/types/api";

/** More services than this fill the map from top to bottom, without a number on every line. */
const FEW = 8;

/** The calls of the room, drawn flat. Services that neither call nor get called are left out. */
function CallMap({ report }: { report: InvestigationReport }) {
  const { nodes, edges } = useMemo(() => {
    const called = new Set(report.dependency_edges.flatMap((e) => [e.caller_service_id, e.callee_service_id]));
    const { services, calls } = buildRoom({
      dependency_edges: report.dependency_edges,
      ranked_candidates: report.ranked_candidates.filter((c) => called.has(c.service_id)),
      timeline_events: [],
    });
    const few = services.length <= FEW;
    const upright = !few || window.innerWidth < 700; // calls run down instead of across, so that names stay readable
    const nodes: Node[] = services.map((s) => {
      const first = s.candidate?.rank === 1;
      return {
        id: s.id,
        position: upright ? { x: s.z * 134, y: s.x * (few ? 56 : 74) } : { x: s.x * 150, y: s.z * 78 },
        data: { label: s.candidate ? `${s.name}, ${ordinal(s.candidate.rank)}` : s.name },
        sourcePosition: upright ? Position.Bottom : Position.Right,
        targetPosition: upright ? Position.Top : Position.Left,
        style: {
          width: 170,
          padding: "10px 12px",
          borderRadius: 7,
          border: first ? "2px solid #ff4a3d" : "1px solid #4a4f5b",
          background: first ? "linear-gradient(#5a1512, #38100e)" : "linear-gradient(#30343e, #20232a)",
          color: "#fff6e6",
          fontSize: 15,
          fontWeight: 600,
          boxShadow: "0 5px 0 #0a0b0e, 0 14px 20px rgb(0 0 0 / 0.5)",
        },
      };
    });
    const edges: Edge[] = calls.map((c, i) => {
      const first = [c.from, c.to].some((s) => services[s].candidate?.rank === 1);
      const color = few || first ? "#a9adb6" : "#565b67";
      return {
        id: `call-${i}`,
        source: services[c.from].id,
        target: services[c.to].id,
        label: few ? count(c.count, "call") : undefined,
        style: { stroke: color, strokeWidth: 2 },
        markerEnd: { type: MarkerType.ArrowClosed, color },
        labelStyle: { fill: "#d6d8dd", fontSize: 13 },
        labelBgStyle: { fill: "#121418" },
        labelBgPadding: [7, 4],
        labelBgBorderRadius: 4,
      };
    });
    return { nodes, edges };
  }, [report]);

  if (nodes.length === 0) return <p className="text-ops-muted">No calls were recorded for this incident.</p>;
  const few = nodes.length <= FEW;
  const span = (axis: "x" | "y") => Math.max(...nodes.map((n) => n.position[axis])) - Math.min(...nodes.map((n) => n.position[axis]));
  return (
    <div
      className={`well overflow-hidden ${few ? "h-[360px]" : "min-h-[440px]"}`}
      style={few ? undefined : { aspectRatio: `${span("x") + 250} / ${span("y") + 170}` }}
      data-testid="call-map"
    >
      <ReactFlow key={report.investigation_id} nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: few ? "12%" : "4%" }} minZoom={0.1} forceColorMode="dark" style={{ background: "transparent" }} preventScrolling={false}>
        <Background color="#2b2e36" gap={24} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}

function Topology({ id }: { id: string }) {
  const report = useInvestigation(id);

  return (
    <>
      <StateBanner loading={report.isLoading} error={report.error} />
      {report.data && (
        <div className="space-y-8">
          <IncidentRoom report={report.data} />
          <Plate title="The same calls on a flat map" note="Arrows point from the service that calls to the service it calls. They show calls that were seen, never proof of cause. Services without calls are left out.">
            <CallMap report={report.data} />
          </Plate>
        </div>
      )}
    </>
  );
}

export function View() {
  return (
    <>
      <PageHead title="Service Topology" action={<InvestigationPicker />}>
        Every service in the incident is a cabinet you can walk around and open. The light behind a door shows how much OpsWeave found in it.
      </PageHead>
      <ForPicked emptyText="Investigate an incident first. Its services will stand here.">{(id) => <Topology id={id} />}</ForPicked>
    </>
  );
}
