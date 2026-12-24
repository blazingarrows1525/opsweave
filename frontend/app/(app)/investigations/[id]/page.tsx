import type { Metadata } from "next";
import { View } from "./view";

export const metadata: Metadata = { title: "Investigation", description: "What OpsWeave found in one incident, and the evidence for it." };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <View id={(await params).id} />;
}
