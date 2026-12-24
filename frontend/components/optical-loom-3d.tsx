"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import type { DependencyEdge, RankedCandidate } from "@/types/api";

export type LoomTier = "all" | "callers" | "core" | "data";
export type LoomModality = "all" | "metrics" | "logs" | "traces";

interface BladeNode {
  id: string;
  shortName: string;
  tier: "callers" | "core" | "data";
  x: number;
  y: number;
  z: number;
  rank: number | null;
  score: number;
  inDeg: number;
  outDeg: number;
}

const TIER_Y: Record<BladeNode["tier"], number> = {
  callers: 1.95,
  core: 0.0,
  data: -1.95,
};

const MODALITY_HEX: Record<LoomModality, number> = {
  all: 0x38bdf8,
  metrics: 0x38bdf8,
  logs: 0xa78bfa,
  traces: 0x34d399,
};

function layoutBlades(edges: DependencyEdge[], candidates: RankedCandidate[]): BladeNode[] {
  const candMap = new Map(candidates.map((c) => [c.service_id, c]));
  const svcSet = new Set<string>();
  const inDeg = new Map<string, number>();
  const outDeg = new Map<string, number>();
  for (const e of edges) {
    svcSet.add(e.caller_service_id);
    svcSet.add(e.callee_service_id);
    outDeg.set(e.caller_service_id, (outDeg.get(e.caller_service_id) ?? 0) + 1);
    inDeg.set(e.callee_service_id, (inDeg.get(e.callee_service_id) ?? 0) + 1);
  }
  const all = Array.from(svcSet).sort();
  const buckets: Record<BladeNode["tier"], string[]> = { callers: [], core: [], data: [] };
  for (const id of all) {
    const ind = inDeg.get(id) ?? 0;
    const outd = outDeg.get(id) ?? 0;
    if (ind === 0 && outd > 0) buckets.callers.push(id);
    else if (outd === 0 && ind > 0) buckets.data.push(id);
    else buckets.core.push(id);
  }
  if (buckets.callers.length === 0 && buckets.core.length > 2) {
    buckets.callers.push(buckets.core.shift() as string);
  }
  if (buckets.data.length === 0 && buckets.core.length > 2) {
    buckets.data.push(buckets.core.pop() as string);
  }

  const out: BladeNode[] = [];
  (["callers", "core", "data"] as const).forEach((tier, tIdx) => {
    const group = buckets[tier];
    const n = group.length;
    const span = Math.min(5.6, Math.max(2.4, (n - 1) * 1.95));
    group.forEach((id, idx) => {
      const x = n === 1 ? 0 : -span / 2 + (idx / (n - 1)) * span;
      const z = (tIdx === 1 ? Math.sin(idx * 1.7) * 0.65 : Math.cos(idx * 1.4) * 0.45);
      const c = candMap.get(id);
      out.push({
        id,
        shortName: id.split(":").pop() || id,
        tier,
        x,
        y: TIER_Y[tier],
        z,
        rank: c?.rank ?? null,
        score: c?.score ?? 0,
        inDeg: inDeg.get(id) ?? 0,
        outDeg: outDeg.get(id) ?? 0,
      });
    });
  });
  return out;
}

function canUseWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return Boolean(
      c.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
        c.getContext("webgl", { failIfMajorPerformanceCaveat: false }),
    );
  } catch {
    return false;
  }
}

function StaticRackPoster({
  blades,
  edges,
  height,
  activeTier,
}: {
  blades: BladeNode[];
  edges: DependencyEdge[];
  height: number;
  activeTier: LoomTier;
}) {
  const byId = new Map(blades.map((b) => [b.id, b]));
  return (
    <div
      role="img"
      aria-label="Optical Signal Loom 3D microservice glass rack preview (non-causal)"
      style={{ height }}
      className="relative w-full overflow-hidden rounded-xl bg-[#04070e] ops-grid-backdrop flex items-center justify-center p-4"
    >
      <div
        aria-hidden="true"
        className="absolute inset-x-8 top-1/2 h-px bg-gradient-to-r from-transparent via-sky-300/60 to-transparent shadow-[0_0_24px_2px_rgba(56,189,248,0.45)]"
      />
      <svg viewBox="0 0 640 360" className="w-full h-full relative z-10">
        {edges.map((e, i) => {
          const a = byId.get(e.caller_service_id);
          const b = byId.get(e.callee_service_id);
          if (!a || !b) return null;
          const hot = a.rank === 1 || b.rank === 1;
          return (
            <line
              key={i}
              x1={320 + a.x * 78}
              y1={180 - a.y * 58}
              x2={320 + b.x * 78}
              y2={180 - b.y * 58}
              stroke={hot ? "#fb7185" : "#38bdf8"}
              strokeOpacity={hot ? 0.72 : 0.35}
              strokeWidth={hot ? 2 : 1.2}
            />
          );
        })}
        {blades.map((b) => {
          const dim = activeTier !== "all" && b.tier !== activeTier;
          const cx = 320 + b.x * 78;
          const cy = 180 - b.y * 58;
          const isTop = b.rank === 1;
          return (
            <g key={b.id} opacity={dim ? 0.28 : 1}>
              <rect
                x={cx - 38}
                y={cy - 20}
                width={76}
                height={40}
                rx={6}
                fill="#091120"
                stroke={isTop ? "#fb7185" : "#38bdf8"}
                strokeOpacity={isTop ? 0.95 : 0.55}
                strokeWidth={isTop ? 1.8 : 1}
              />
              <rect
                x={cx - 28}
                y={cy - 10}
                width={5}
                height={20}
                rx={2}
                fill={isTop ? "#fb7185" : b.tier === "data" ? "#34d399" : "#38bdf8"}
              />
              <text
                x={cx + 6}
                y={cy + 4}
                textAnchor="middle"
                fill="#eef4fc"
                fontSize={10}
                fontFamily="monospace"
              >
                {b.shortName.slice(0, 9)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function OpticalLoom3D({
  edges,
  candidates,
  height = 420,
  activeTier = "all",
  activeModality = "all",
  onSelectService,
}: {
  edges: DependencyEdge[];
  candidates: RankedCandidate[];
  height?: number;
  activeTier?: LoomTier;
  activeModality?: LoomModality;
  onSelectService?: (serviceId: string | null) => void;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [fallback, setFallback] = useState(false);
  const [hovered, setHovered] = useState<BladeNode | null>(null);
  const blades = useMemo(() => layoutBlades(edges, candidates), [edges, candidates]);
  const tierRef = useRef<LoomTier>(activeTier);
  const modalityRef = useRef<LoomModality>(activeModality);
  const camGoalRef = useRef<{ pos: THREE.Vector3; look: THREE.Vector3 } | null>(null);

  tierRef.current = activeTier;
  modalityRef.current = activeModality;

  useEffect(() => {
    if (activeTier === "callers") {
      camGoalRef.current = { pos: new THREE.Vector3(4.8, 3.3, 6.2), look: new THREE.Vector3(0, 1.85, 0) };
    } else if (activeTier === "core") {
      camGoalRef.current = { pos: new THREE.Vector3(5.2, 0.85, 6.6), look: new THREE.Vector3(0, 0.0, 0) };
    } else if (activeTier === "data") {
      camGoalRef.current = { pos: new THREE.Vector3(4.9, -0.6, 6.2), look: new THREE.Vector3(0, -1.85, 0) };
    } else {
      camGoalRef.current = { pos: new THREE.Vector3(5.6, 2.05, 7.35), look: new THREE.Vector3(0, 0.05, 0) };
    }
  }, [activeTier]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host || blades.length === 0) return;

    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

    if (reducedMotion || !canUseWebGL()) {
      setFallback(true);
      return;
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: false,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      setFallback(true);
      return;
    }

    setFallback(false);
    const width = Math.max(host.clientWidth, 300);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    renderer.setPixelRatio(dpr);
    renderer.setSize(width, height);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.06;
    renderer.setClearColor(0x03050a, 1);

    host.innerHTML = "";
    host.appendChild(renderer.domElement);
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.cursor = "grab";

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x03050a, 0.048);

    const camera = new THREE.PerspectiveCamera(38, width / height, 0.1, 80);
    camera.position.set(5.6, 2.05, 7.35);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.06;
    controls.enablePan = false;
    controls.minDistance = 4.2;
    controls.maxDistance = 14.5;
    controls.maxPolarAngle = Math.PI * 0.62;
    controls.minPolarAngle = Math.PI * 0.22;
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.36;

    const composer = new EffectComposer(renderer);
    composer.setPixelRatio(dpr);
    composer.setSize(width, height);
    const renderPass = new RenderPass(scene, camera);
    const bloomPass = new UnrealBloomPass(new THREE.Vector2(width, height), 0.36, 0.42, 0.82);
    const outputPass = new OutputPass();
    composer.addPass(renderPass);
    composer.addPass(bloomPass);
    composer.addPass(outputPass);

    const disposables: Array<{ dispose: () => void }> = [];

    // Lighting rig: cool architectural key + sapphire rim + subtle top wash
    scene.add(new THREE.HemisphereLight(0x93c5fd, 0x050912, 0.65));
    const keyLight = new THREE.DirectionalLight(0xe0f2fe, 2.1);
    keyLight.position.set(6, 9, 8);
    scene.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0x2563eb, 1.45);
    rimLight.position.set(-7, -2, -7);
    scene.add(rimLight);
    const fillLight = new THREE.DirectionalLight(0x38bdf8, 0.65);
    fillLight.position.set(0, -6, 6);
    scene.add(fillLight);

    // Feathered horizontal sapphire laser horizon backdrop (zero hard edge clip)
    const beamCanvas = document.createElement("canvas");
    beamCanvas.width = 512;
    beamCanvas.height = 128;
    const bctx = beamCanvas.getContext("2d")!;
    const hGrad = bctx.createLinearGradient(0, 0, 512, 0);
    hGrad.addColorStop(0.0, "rgba(0,0,0,0)");
    hGrad.addColorStop(0.18, "rgba(37,99,235,0.28)");
    hGrad.addColorStop(0.5, "rgba(186,230,253,0.95)");
    hGrad.addColorStop(0.82, "rgba(37,99,235,0.28)");
    hGrad.addColorStop(1.0, "rgba(0,0,0,0)");
    const vGrad = bctx.createLinearGradient(0, 0, 0, 128);
    vGrad.addColorStop(0.0, "rgba(0,0,0,0)");
    vGrad.addColorStop(0.46, "rgba(56,189,248,0.22)");
    vGrad.addColorStop(0.5, "rgba(255,255,255,1)");
    vGrad.addColorStop(0.54, "rgba(56,189,248,0.22)");
    vGrad.addColorStop(1.0, "rgba(0,0,0,0)");
    bctx.fillStyle = hGrad;
    bctx.fillRect(0, 0, 512, 128);
    bctx.globalCompositeOperation = "destination-in";
    bctx.fillStyle = vGrad;
    bctx.fillRect(0, 0, 512, 128);
    const beamTex = new THREE.CanvasTexture(beamCanvas);
    beamTex.needsUpdate = true;
    const beamGeo = new THREE.PlaneGeometry(16.5, 2.1);
    const beamMat = new THREE.MeshBasicMaterial({
      map: beamTex,
      transparent: true,
      opacity: 0.72,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const beamMesh = new THREE.Mesh(beamGeo, beamMat);
    beamMesh.position.set(0, 0.0, -4.6);
    scene.add(beamMesh);
    disposables.push(beamTex, beamGeo, beamMat);

    // Three dark obsidian rack plinths + instanced front LED strips
    const plinthGeo = new RoundedBoxGeometry(6.9, 0.12, 2.35, 3, 0.04);
    const plinthMat = new THREE.MeshPhysicalMaterial({
      color: 0x060b14,
      metalness: 0.85,
      roughness: 0.34,
      clearcoat: 0.6,
      clearcoatRoughness: 0.25,
      transparent: true,
      opacity: 0.92,
    });
    const railStripGeo = new THREE.BoxGeometry(6.5, 0.014, 0.014);
    disposables.push(plinthGeo, plinthMat, railStripGeo);

    const plinthSpecs: Array<{ tier: BladeNode["tier"]; y: number; color: number }> = [
      { tier: "callers", y: TIER_Y.callers - 0.62, color: 0x60a5fa },
      { tier: "core", y: TIER_Y.core - 0.62, color: 0x38bdf8 },
      { tier: "data", y: TIER_Y.data - 0.62, color: 0x34d399 },
    ];
    const plinthEntries: Array<{ tier: BladeNode["tier"]; stripMat: THREE.MeshBasicMaterial }> = [];

    for (const ps of plinthSpecs) {
      const mesh = new THREE.Mesh(plinthGeo, plinthMat);
      mesh.position.set(0, ps.y, 0);
      scene.add(mesh);

      const stripMat = new THREE.MeshBasicMaterial({
        color: ps.color,
        transparent: true,
        opacity: 0.55,
      });
      const strip = new THREE.Mesh(railStripGeo, stripMat);
      strip.position.set(0, ps.y + 0.02, 1.18);
      scene.add(strip);
      plinthEntries.push({ tier: ps.tier, stripMat });
      disposables.push(stripMat);
    }

    // Instanced micro-status LEDs along the plinth front rails (1 draw call!)
    const ledGeo = new THREE.BoxGeometry(0.08, 0.022, 0.022);
    const ledMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8, toneMapped: false });
    const ledCount = 3 * 18;
    const ledMesh = new THREE.InstancedMesh(ledGeo, ledMat, ledCount);
    const tmpMat = new THREE.Matrix4();
    const tmpCol = new THREE.Color();
    let ledIdx = 0;
    plinthSpecs.forEach((ps, tIdx) => {
      for (let i = 0; i < 18; i++) {
        tmpMat.makeTranslation(-3.06 + i * 0.36, ps.y - 0.015, 1.185);
        ledMesh.setMatrixAt(ledIdx, tmpMat);
        if (tIdx === 1 && (i === 8 || i === 9)) tmpCol.setRGB(2.6, 0.72, 0.92);
        else if (tIdx === 2 && i % 3 === 0) tmpCol.setRGB(0.28, 1.75, 1.25);
        else if (i % 4 === 0) tmpCol.setRGB(0.45, 1.35, 2.2);
        else tmpCol.setRGB(0.14, 0.35, 0.58);
        ledMesh.setColorAt(ledIdx, tmpCol);
        ledIdx++;
      }
    });
    ledMesh.instanceMatrix.needsUpdate = true;
    if (ledMesh.instanceColor) ledMesh.instanceColor.needsUpdate = true;
    scene.add(ledMesh);
    disposables.push(ledGeo, ledMat);

    // Sculpted tinted-glass monolith service blades
    const bladeShellGeo = new RoundedBoxGeometry(0.62, 1.08, 1.28, 4, 0.055);
    const bladeCapGeo = new RoundedBoxGeometry(0.65, 0.06, 1.32, 2, 0.02);
    const slitGeo = new THREE.BoxGeometry(0.045, 0.72, 0.045);
    const capMat = new THREE.MeshStandardMaterial({
      color: 0x162238,
      metalness: 0.92,
      roughness: 0.24,
    });
    const innerCoreGeo = new THREE.BoxGeometry(0.32, 0.78, 0.92);
    disposables.push(bladeShellGeo, bladeCapGeo, slitGeo, capMat, innerCoreGeo);

    const nodePos = new Map<string, THREE.Vector3>();
    const pickables: THREE.Mesh[] = [];
    const bladeRefs: Array<{
      tier: BladeNode["tier"];
      id: string;
      isTop: boolean;
      shellMat: THREE.MeshPhysicalMaterial;
      slitMat: THREE.MeshBasicMaterial;
      group: THREE.Group;
      baseY: number;
    }> = [];
    const anomalyRings: Array<{ mesh: THREE.Mesh; mat: THREE.MeshBasicMaterial; phase: number }> = [];
    let topPtLight: THREE.PointLight | null = null;

    blades.forEach((b, idx) => {
      const grp = new THREE.Group();
      grp.position.set(b.x, b.y, b.z);
      nodePos.set(b.id, grp.position.clone());

      const isTop = b.rank === 1;
      const isWarm = b.rank === 2 || b.rank === 3;
      const baseColor = isTop ? 0x2a0b16 : b.tier === "data" ? 0x06201c : 0x0a162c;

      const shellMat = new THREE.MeshPhysicalMaterial({
        color: baseColor,
        metalness: 0.45,
        roughness: 0.16,
        clearcoat: 1.0,
        clearcoatRoughness: 0.12,
        reflectivity: 0.9,
        transparent: true,
        opacity: 0.88,
      });

      const shell = new THREE.Mesh(bladeShellGeo, shellMat);
      shell.userData = { blade: b };
      grp.add(shell);
      pickables.push(shell);

      const innerColor = isTop ? 0x4c1026 : b.tier === "data" ? 0x0a2e26 : 0x0e203d;
      const innerMat = new THREE.MeshStandardMaterial({
        color: innerColor,
        metalness: 0.72,
        roughness: 0.3,
        emissive: isTop ? 0xfb7185 : isWarm ? 0x60a5fa : 0x0ea5e9,
        emissiveIntensity: isTop ? 0.55 : 0.14,
      });
      grp.add(new THREE.Mesh(innerCoreGeo, innerMat));

      const topCap = new THREE.Mesh(bladeCapGeo, capMat);
      topCap.position.y = 0.54;
      const botCap = new THREE.Mesh(bladeCapGeo, capMat);
      botCap.position.y = -0.54;
      grp.add(topCap, botCap);

      // Front HDR optical slit (blooms cleanly above threshold 0.82)
      const slitColor = new THREE.Color();
      if (isTop) slitColor.setRGB(3.1, 0.78, 1.05);
      else if (isWarm) slitColor.setRGB(2.4, 1.8, 0.55);
      else if (b.tier === "data") slitColor.setRGB(0.32, 2.15, 1.45);
      else slitColor.setRGB(0.55, 1.75, 2.85);

      const slitMat = new THREE.MeshBasicMaterial({
        color: slitColor,
        toneMapped: false,
        transparent: true,
        opacity: 1,
      });
      const slit = new THREE.Mesh(slitGeo, slitMat);
      slit.position.set(0, 0, 0.65);
      grp.add(slit);

      if (isTop) {
        topPtLight = new THREE.PointLight(0xfb7185, 3.6, 5.8, 1.5);
        topPtLight.position.set(0, 0.25, 0.9);
        grp.add(topPtLight);

        for (let r = 0; r < 2; r++) {
          const rGeo = new THREE.RingGeometry(0.68, 0.72, 48);
          const rMat = new THREE.MeshBasicMaterial({
            color: new THREE.Color(2.6, 0.65, 0.92),
            side: THREE.DoubleSide,
            transparent: true,
            opacity: 0.75,
            toneMapped: false,
          });
          const ring = new THREE.Mesh(rGeo, rMat);
          ring.rotation.x = Math.PI / 2;
          ring.position.y = -0.5;
          grp.add(ring);
          anomalyRings.push({ mesh: ring, mat: rMat, phase: r * 0.5 });
          disposables.push(rGeo, rMat);
        }
      }

      scene.add(grp);
      bladeRefs.push({
        tier: b.tier,
        id: b.id,
        isTop,
        shellMat,
        slitMat,
        group: grp,
        baseY: b.y + (idx % 2 === 0 ? 0.015 : -0.015),
      });
      disposables.push(shellMat, innerMat, slitMat);
    });

    // Companion passive smoked-glass rack blades so sparse topologies still read as a full chassis array
    const passiveMat = new THREE.MeshPhysicalMaterial({
      color: 0x060b16,
      metalness: 0.62,
      roughness: 0.24,
      clearcoat: 0.85,
      clearcoatRoughness: 0.2,
      transparent: true,
      opacity: 0.42,
    });
    const passiveSlitMat = new THREE.MeshBasicMaterial({
      color: 0x1e40af,
      transparent: true,
      opacity: 0.36,
    });
    const passiveSlitGeo = new THREE.BoxGeometry(0.03, 0.56, 0.03);
    disposables.push(passiveMat, passiveSlitMat, passiveSlitGeo);

    const baySlotsX = [-2.55, -1.7, -0.85, 0.85, 1.7, 2.55];
    (["callers", "core", "data"] as const).forEach((tier) => {
      const occupied = blades.filter((b) => b.tier === tier);
      baySlotsX.forEach((sx) => {
        if (occupied.some((ob) => Math.abs(ob.x - sx) < 0.78)) return;
        const pGrp = new THREE.Group();
        pGrp.position.set(sx, TIER_Y[tier] - 0.03, -0.1);
        const pShell = new THREE.Mesh(bladeShellGeo, passiveMat);
        pShell.scale.set(0.86, 0.88, 0.88);
        pGrp.add(pShell);
        const pCap = new THREE.Mesh(bladeCapGeo, capMat);
        pCap.scale.set(0.86, 0.88, 0.88);
        pCap.position.y = 0.47;
        pGrp.add(pCap);
        const pSlit = new THREE.Mesh(passiveSlitGeo, passiveSlitMat);
        pSlit.position.set(0, 0, 0.57);
        pGrp.add(pSlit);
        scene.add(pGrp);
      });
    });

    // Curved optical fiber conduits + additive HDR data packets
    const topSvc = blades.find((b) => b.rank === 1)?.id ?? null;
    const pulseGeo = new THREE.SphereGeometry(0.055, 10, 10);
    disposables.push(pulseGeo);

    const edgeRefs: Array<{
      mat: THREE.MeshBasicMaterial;
      pulseMat: THREE.MeshBasicMaterial;
      hot: boolean;
      baseOp: number;
    }> = [];
    const pulses: Array<{
      curve: THREE.CatmullRomCurve3;
      mesh: THREE.Mesh;
      speed: number;
      offset: number;
    }> = [];

    edges.forEach((e, idx) => {
      const a = nodePos.get(e.caller_service_id);
      const b = nodePos.get(e.callee_service_id);
      if (!a || !b) return;
      const start = new THREE.Vector3(a.x, a.y - 0.15, a.z + 0.35);
      const end = new THREE.Vector3(b.x, b.y + 0.15, b.z + 0.35);
      const mid1 = start.clone().lerp(end, 0.35);
      const mid2 = start.clone().lerp(end, 0.65);
      mid1.z += 0.55 + (idx % 2) * 0.25;
      mid2.z += 0.45;
      const curve = new THREE.CatmullRomCurve3([start, mid1, mid2, end]);

      const hot =
        topSvc !== null && (e.caller_service_id === topSvc || e.callee_service_id === topSvc);
      const baseOp = hot ? 0.72 : 0.34;
      const tubeGeo = new THREE.TubeGeometry(curve, 24, hot ? 0.022 : 0.014, 8, false);
      const tubeMat = new THREE.MeshBasicMaterial({
        color: hot ? 0xfb7185 : 0x38bdf8,
        transparent: true,
        opacity: baseOp,
      });
      scene.add(new THREE.Mesh(tubeGeo, tubeMat));
      disposables.push(tubeGeo, tubeMat);

      const pulseColor = hot
        ? new THREE.Color(3.2, 0.85, 1.1)
        : new THREE.Color(0.65, 2.0, 3.2);
      const pulseMat = new THREE.MeshBasicMaterial({
        color: pulseColor,
        toneMapped: false,
        blending: THREE.AdditiveBlending,
      });
      const pMesh = new THREE.Mesh(pulseGeo, pulseMat);
      scene.add(pMesh);
      pulses.push({
        curve,
        mesh: pMesh,
        speed: hot ? 0.44 : 0.26 + (idx % 3) * 0.05,
        offset: (idx * 0.23) % 1,
      });
      edgeRefs.push({ mat: tubeMat, pulseMat, hot, baseOp });
      disposables.push(pulseMat);
    });

    // Subtle vertical ambient optical dust points
    const dustCount = 120;
    const dustArr = new Float32Array(dustCount * 3);
    for (let i = 0; i < dustCount; i++) {
      dustArr[i * 3] = (Math.random() - 0.5) * 14;
      dustArr[i * 3 + 1] = (Math.random() - 0.5) * 7.5;
      dustArr[i * 3 + 2] = (Math.random() - 0.5) * 9;
    }
    const dustGeo = new THREE.BufferGeometry();
    dustGeo.setAttribute("position", new THREE.BufferAttribute(dustArr, 3));
    const dustMat = new THREE.PointsMaterial({
      color: 0x7dd3fc,
      size: 0.04,
      transparent: true,
      opacity: 0.35,
      depthWrite: false,
    });
    scene.add(new THREE.Points(dustGeo, dustMat));
    disposables.push(dustGeo, dustMat);

    // Raycasting hover & click
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2(-2, -2);
    let hoverId: string | null = null;
    const tmpPoint = new THREE.Vector3();
    const targetModColor = new THREE.Color();

    const setPointer = (ev: PointerEvent) => {
      const r = renderer.domElement.getBoundingClientRect();
      pointer.x = ((ev.clientX - r.left) / r.width) * 2 - 1;
      pointer.y = -((ev.clientY - r.top) / r.height) * 2 + 1;
    };

    const onMove = (ev: PointerEvent) => {
      setPointer(ev);
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (hits.length > 0) {
        const blade = hits[0].object.userData.blade as BladeNode;
        renderer.domElement.style.cursor = "pointer";
        if (hoverId !== blade.id) {
          hoverId = blade.id;
          setHovered(blade);
        }
      } else {
        renderer.domElement.style.cursor = "grab";
        if (hoverId !== null) {
          hoverId = null;
          setHovered(null);
        }
      }
    };

    const onClick = (ev: PointerEvent) => {
      setPointer(ev);
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (hits.length > 0 && onSelectService) {
        const blade = hits[0].object.userData.blade as BladeNode;
        onSelectService(blade.id);
      }
    };

    const onContextLost = (ev: Event) => {
      ev.preventDefault();
      setFallback(true);
    };

    renderer.domElement.addEventListener("pointermove", onMove);
    renderer.domElement.addEventListener("click", onClick);
    renderer.domElement.addEventListener("webglcontextlost", onContextLost);

    const onResize = () => {
      if (!host) return;
      const w = Math.max(host.clientWidth, 300);
      camera.aspect = w / height;
      camera.updateProjectionMatrix();
      renderer.setSize(w, height);
      composer.setSize(w, height);
      bloomPass.resolution.set(w, height);
    };
    window.addEventListener("resize", onResize);

    // Pause cleanly when offscreen or tab hidden
    let inView = true;
    let docVisible = !document.hidden;
    const io = new IntersectionObserver(
      (entries) => {
        inView = entries[0]?.isIntersecting ?? true;
      },
      { threshold: 0.05 },
    );
    io.observe(host);

    const onVis = () => {
      docVisible = !document.hidden;
    };
    document.addEventListener("visibilitychange", onVis);

    const clock = new THREE.Clock();
    let raf = 0;

    const animate = () => {
      raf = requestAnimationFrame(animate);
      if (!inView || !docVisible) return;

      const t = clock.getElapsedTime();
      const activeT = tierRef.current;
      const activeM = modalityRef.current;
      targetModColor.setHex(MODALITY_HEX[activeM]);

      if (camGoalRef.current) {
        camera.position.lerp(camGoalRef.current.pos, 0.055);
        controls.target.lerp(camGoalRef.current.look, 0.055);
        if (
          camera.position.distanceTo(camGoalRef.current.pos) < 0.06 &&
          controls.target.distanceTo(camGoalRef.current.look) < 0.06
        ) {
          camGoalRef.current = null;
        }
      }

      bladeRefs.forEach((br, idx) => {
        const hitTier = activeT === "all" || br.tier === activeT;
        br.shellMat.opacity = hitTier ? 0.9 : 0.22;
        br.slitMat.opacity = hitTier ? (br.isTop ? 0.92 + Math.sin(t * 3.1) * 0.08 : 0.95) : 0.16;
        br.group.position.y = br.baseY + Math.sin(t * 1.15 + idx * 0.85) * 0.025;
      });

      plinthEntries.forEach((pe) => {
        pe.stripMat.opacity = activeT === "all" || pe.tier === activeT ? 0.62 : 0.14;
      });

      edgeRefs.forEach((er) => {
        if (!er.hot) {
          er.mat.color.lerp(targetModColor, 0.06);
          er.pulseMat.color.setRGB(
            targetModColor.r * 2.1,
            targetModColor.g * 2.1,
            targetModColor.b * 2.1,
          );
        }
        er.mat.opacity = activeM !== "all" && !er.hot ? er.baseOp * 1.35 : er.baseOp;
      });

      pulses.forEach((p) => {
        const u = (t * p.speed + p.offset) % 1;
        p.curve.getPointAt(u, tmpPoint);
        p.mesh.position.copy(tmpPoint);
      });

      anomalyRings.forEach((ar) => {
        const ph = (t * 0.52 + ar.phase) % 1;
        ar.mesh.scale.setScalar(0.95 + ph * 1.45);
        ar.mat.opacity = (1 - ph) * 0.72;
      });

      if (topPtLight) {
        topPtLight.intensity = 3.2 + Math.sin(t * 2.8) * 0.9;
      }

      controls.update();
      composer.render();
    };
    animate();

    return () => {
      cancelAnimationFrame(raf);
      io.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("resize", onResize);
      renderer.domElement.removeEventListener("pointermove", onMove);
      renderer.domElement.removeEventListener("click", onClick);
      renderer.domElement.removeEventListener("webglcontextlost", onContextLost);
      controls.dispose();
      bloomPass.dispose();
      composer.dispose();
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      host.innerHTML = "";
    };
  }, [blades, edges, height, onSelectService]);

  if (fallback) {
    return <StaticRackPoster blades={blades} edges={edges} height={height} activeTier={activeTier} />;
  }

  return (
    <div className="relative w-full overflow-hidden rounded-xl" style={{ height }}>
      <div
        ref={hostRef}
        role="img"
        aria-label="Optical Signal Loom 3D microservice glass rack preview (non-causal)"
        style={{ height }}
        className="w-full"
      />
      {hovered && (
        <div className="pointer-events-none absolute top-3 right-3 rounded-lg border border-sky-400/40 bg-[#04070e]/[0.92] px-3 py-2 text-[11px] font-mono backdrop-blur-md shadow-xl">
          <p className="text-ops-text font-semibold">
            {hovered.rank ? `#${hovered.rank} ` : ""}
            {hovered.id}
          </p>
          <p className="text-ops-muted">
            tier={hovered.tier} · score={hovered.score.toFixed(4)}
          </p>
          <p className="text-sky-300/90 text-[10px]">
            in={hovered.inDeg} · out={hovered.outDeg}
          </p>
        </div>
      )}
    </div>
  );
}
