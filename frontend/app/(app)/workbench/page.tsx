import { Suspense } from "react";
import { roomMetadata } from "@/components/rooms";
import { PageHead, StateBanner } from "@/components/ui";
import { View } from "./view";

export const metadata = roomMetadata("/workbench");

export default function WorkbenchPage() {
  return (
    <>
      <PageHead title="Evidence Gate">
        Check a report against what was measured, compare a system before and after a release, and find the gaps in your telemetry before an incident does.
        Correlation is not causal certainty.
      </PageHead>
      {/* the open tool is part of the address */}
      <Suspense fallback={<StateBanner loading />}>
        <View />
      </Suspense>
    </>
  );
}
