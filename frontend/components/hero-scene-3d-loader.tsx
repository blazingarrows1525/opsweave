"use client";

import dynamic from "next/dynamic";

const HeroScene3DInner = dynamic(
  () => import("./hero-scene-3d").then((m) => m.HeroScene3D),
  { ssr: false },
);

export function HeroScene3DLoader() {
  return <HeroScene3DInner />;
}
