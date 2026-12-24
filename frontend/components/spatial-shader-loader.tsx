"use client";

import dynamic from "next/dynamic";

const SpatialShaderBgInner = dynamic(
  () => import("./spatial-shader-bg").then((m) => m.SpatialShaderBg),
  { ssr: false },
);

export function SpatialShaderLoader() {
  return <SpatialShaderBgInner />;
}
