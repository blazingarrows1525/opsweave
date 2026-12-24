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

export type CameraPreset = "iso" | "top" | "focusTop" | "reset";

interface LayoutNode {
  id: string;
  shortName: string;
  tier: 0 | 1 | 2; // 0 = Edge/Callers (+Y), 1 = Core (0), 2 = Data/Leaves (-Y)
  x: number;
  y: number;
  z: number;
  rank: number | null;
  score: number;
  colorHex: number;
  cssColor: string;
  inDeg: number;
  outDeg: number;
}

function buildLayout(
  edges: DependencyEdge[],
  candidates: RankedCandidate[],
): { nodes: LayoutNode[]; edges: DependencyEdge[] } {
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
  const buckets: [string[], string[], string[]] = [[], [], []];
  for (const id of all) {
    const ind = inDeg.get(id) ?? 0;
    const outd = outDeg.get(id) ?? 0;
    if (ind === 0 && outd > 0) buckets[0].push(id);
    else if (outd === 0 && ind > 0) buckets[2].push(id);
    else buckets[1].push(id);
  }
  // Keep constellation balanced if all nodes land in one tier
  if (buckets[0].length === 0 && buckets[1].length > 2) {
    buckets[0].push(buckets[1].shift() as string);
  }
  const tierY = [2.25, 0.0, -2.25];
  const tierRadius = [3.0, 4.4, 3.2];
  const nodes: LayoutNode[] = [];
  ([0, 1, 2] as const).forEach((t) => {
    const group = buckets[t];
    const n = group.length;
    group.forEach((id, idx) => {
      const angle = n === 1 ? 0 : (idx / n) * Math.PI * 2 + t * 0.55;
      const r = n === 1 ? 0 : tierRadius[t] * (n > 8 ? 1.25 : 1.0);
      const c = candMap.get(id);
      const rank = c?.rank ?? null;
      const score = c?.score ?? 0;
      let colorHex = 0x38bdf8;
      let cssColor = "#38bdf8";
      if (rank === 1) {
        colorHex = 0xfb7185;
        cssColor = "#fb7185";
      } else if (rank === 2 || rank === 3) {
        colorHex = 0xfbbf24;
        cssColor = "#fbbf24";
      } else if (t === 2) {
        colorHex = 0x10b981;
        cssColor = "#10b981";
      } else if (t === 0) {
        colorHex = 0x60a5fa;
        cssColor = "#60a5fa";
      }
      nodes.push({
        id,
        shortName: id.split(":").pop() || id,
        tier: t,
        x: Math.cos(angle) * r,
        y: tierY[t],
        z: Math.sin(angle) * r,
        rank,
        score,
        colorHex,
        cssColor,
        inDeg: inDeg.get(id) ?? 0,
        outDeg: outDeg.get(id) ?? 0,
      });
    });
  });
  return { nodes, edges };
}

function makeGlowTexture(hexColor: string): THREE.CanvasTexture {
  const size = 128;
  const c = document.createElement("canvas");
  c.width = size;
  c.height = size;
  const ctx = c.getContext("2d")!;
  const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  grad.addColorStop(0, `${hexColor}ff`);
  grad.addColorStop(0.28, `${hexColor}99`);
  grad.addColorStop(0.62, `${hexColor}22`);
  grad.addColorStop(1, `${hexColor}00`);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

function makeLabelSprite(node: LayoutNode): THREE.Sprite {
  const text = node.rank ? `#${node.rank} ${node.shortName}` : node.shortName;
  const padX = 18;
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d")!;
  ctx.font = "600 22px ui-monospace, SFMono-Regular, Menlo, monospace";
  const tw = Math.ceil(ctx.measureText(text).width);
  canvas.width = tw + padX * 2;
  canvas.height = 42;
  ctx.fillStyle = "rgba(6, 11, 22, 0.88)";
  ctx.strokeStyle = node.rank === 1 ? "rgba(251, 113, 133, 0.85)" : "rgba(56, 189, 248, 0.42)";
  ctx.lineWidth = 2;
  const r = 10;
  ctx.beginPath();
  ctx.moveTo(r, 1);
  ctx.lineTo(canvas.width - r, 1);
  ctx.quadraticCurveTo(canvas.width - 1, 1, canvas.width - 1, r);
  ctx.lineTo(canvas.width - 1, canvas.height - r);
  ctx.quadraticCurveTo(canvas.width - 1, canvas.height - 1, canvas.width - r, canvas.height - 1);
  ctx.lineTo(r, canvas.height - 1);
  ctx.quadraticCurveTo(1, canvas.height - 1, 1, canvas.height - r);
  ctx.lineTo(1, r);
  ctx.quadraticCurveTo(1, 1, r, 1);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  ctx.font = "600 22px ui-monospace, SFMono-Regular, Menlo, monospace";
  ctx.fillStyle = node.rank === 1 ? "#f2b8c3" : "#c8d6ea";
  ctx.textBaseline = "middle";
  ctx.textAlign = "center";
  ctx.fillText(text, canvas.width / 2, canvas.height / 2 + 1);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false });
  const sp = new THREE.Sprite(mat);
  const scale = 0.0135;
  sp.scale.set(canvas.width * scale, canvas.height * scale, 1);
  sp.position.set(0, 0.68, 0);
  sp.renderOrder = 20;
  return sp;
}

function canUseWebGL(): boolean {
  try {
    const test = document.createElement("canvas");
    const gl =
      test.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
      test.getContext("webgl", { failIfMajorPerformanceCaveat: false });
    return Boolean(gl);
  } catch {
    return false;
  }
}

export function Topology3D({
  edges,
  candidates,
  height = 460,
  autoRotate = true,
  preset = "iso",
  presetSeq = 0,
  showLabels = true,
  selectedService = null,
  replayProgress = 1,
  onSelectService,
  ariaLabel = "Interactive 3D microservice call topology (non-causal)",
}: {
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
  const containerRef = useRef<HTMLDivElement>(null);
  const [fallback2d, setFallback2d] = useState(false);
  const [hovered, setHovered] = useState<LayoutNode | null>(null);
  const camTargetRef = useRef<{ pos: THREE.Vector3; look: THREE.Vector3 } | null>(null);
  const layout = useMemo(() => buildLayout(edges, candidates), [edges, candidates]);
  const selectedRef = useRef<string | null>(selectedService);
  const autoRotateRef = useRef<boolean>(autoRotate);
  const replayRef = useRef<number>(replayProgress);
  selectedRef.current = selectedService;
  autoRotateRef.current = autoRotate;
  replayRef.current = Math.max(0, Math.min(1, replayProgress));

  // Respond to camera preset changes smoothly
  useEffect(() => {
    const top = layout.nodes.find((n) => n.rank === 1);
    if (preset === "top") {
      camTargetRef.current = { pos: new THREE.Vector3(0, 12.2, 0.01), look: new THREE.Vector3(0, 0, 0) };
    } else if (preset === "focusTop" && top) {
      camTargetRef.current = {
        pos: new THREE.Vector3(top.x + 3.6, top.y + 2.1, top.z + 3.8),
        look: new THREE.Vector3(top.x, top.y, top.z),
      };
    } else {
      camTargetRef.current = { pos: new THREE.Vector3(9.4, 5.8, 10.8), look: new THREE.Vector3(0, 0, 0) };
    }
  }, [preset, presetSeq, layout.nodes]);

  useEffect(() => {
    const host = containerRef.current;
    if (!host || layout.nodes.length === 0) return;

    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

    if (!canUseWebGL()) {
      setFallback2d(true);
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
      setFallback2d(true);
      return;
    }

    setFallback2d(false);
    const width = Math.max(host.clientWidth, 300);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    renderer.setPixelRatio(dpr);
    renderer.setSize(width, height);
    renderer.setClearColor(0x03050a, 1);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.18;
    host.innerHTML = "";
    host.appendChild(renderer.domElement);
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.cursor = "grab";

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x03050a, 0.038);

    const camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 100);
    camera.position.set(9.4, 5.8, 10.8);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.06;
    controls.enablePan = false;
    controls.minDistance = 3.2;
    controls.maxDistance = 19;
    controls.autoRotate = autoRotateRef.current && !reducedMotion;
    controls.autoRotateSpeed = 0.65;

    const composer = new EffectComposer(renderer);
    composer.setPixelRatio(dpr);
    composer.setSize(width, height);
    composer.addPass(new RenderPass(scene, camera));
    const bloomPass = new UnrealBloomPass(new THREE.Vector2(width, height), 0.34, 0.38, 0.88);
    composer.addPass(bloomPass);
    composer.addPass(new OutputPass());

    // Lighting — crisp key + cyan rim + coral anomaly accent
    scene.add(new THREE.AmbientLight(0x385173, 1.35));
    const keyLight = new THREE.DirectionalLight(0xdbeafe, 1.8);
    keyLight.position.set(8, 12, 10);
    scene.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0x38bdf8, 1.1);
    rimLight.position.set(-10, -4, -8);
    scene.add(rimLight);

    const disposables: Array<{ dispose: () => void }> = [];

    // Tier reference orbital rings (Edge / Core / Data)
    [
      { y: 2.25, r: 3.4, c: 0x60a5fa, op: 0.18 },
      { y: 0.0, r: 4.9, c: 0x38bdf8, op: 0.22 },
      { y: -2.25, r: 3.6, c: 0x10b981, op: 0.18 },
    ].forEach((tier) => {
      const ringGeo = new THREE.RingGeometry(tier.r - 0.03, tier.r, 96);
      const ringMat = new THREE.MeshBasicMaterial({
        color: tier.c,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: tier.op,
      });
      const ring = new THREE.Mesh(ringGeo, ringMat);
      ring.rotation.x = Math.PI / 2;
      ring.position.y = tier.y;
      scene.add(ring);
      disposables.push(ringGeo, ringMat);

      const gridGeo = new THREE.RingGeometry(tier.r * 0.45 - 0.015, tier.r * 0.45, 72);
      const gridMat = new THREE.MeshBasicMaterial({
        color: tier.c,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: tier.op * 0.45,
      });
      const inner = new THREE.Mesh(gridGeo, gridMat);
      inner.rotation.x = Math.PI / 2;
      inner.position.y = tier.y;
      scene.add(inner);
      disposables.push(gridGeo, gridMat);
    });

    // Ambient telemetry dust field
    const dustCount = 260;
    const dustPos = new Float32Array(dustCount * 3);
    for (let i = 0; i < dustCount; i++) {
      dustPos[i * 3] = (Math.random() - 0.5) * 26;
      dustPos[i * 3 + 1] = (Math.random() - 0.5) * 14;
      dustPos[i * 3 + 2] = (Math.random() - 0.5) * 26;
    }
    const dustGeo = new THREE.BufferGeometry();
    dustGeo.setAttribute("position", new THREE.BufferAttribute(dustPos, 3));
    const dustTex = makeGlowTexture("#7dd3fc");
    const dustMat = new THREE.PointsMaterial({
      size: 0.14,
      map: dustTex,
      transparent: true,
      opacity: 0.42,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    scene.add(new THREE.Points(dustGeo, dustMat));
    disposables.push(dustGeo, dustTex, dustMat);

    // Build service nodes
    const nodePos = new Map<string, THREE.Vector3>();
    const pickables: THREE.Mesh[] = [];
    const nodeGroups = new Map<
      string,
      { group: THREE.Group; core: THREE.Mesh; halo: THREE.Mesh; mat: THREE.MeshPhysicalMaterial; rank: number | null }
    >();
    const blastRings: Array<{ mesh: THREE.Mesh; phase: number }> = [];

    const coreGeo = new RoundedBoxGeometry(0.56, 0.56, 0.56, 3, 0.09);
    const haloGeo = new THREE.TorusGeometry(0.49, 0.018, 12, 48);
    disposables.push(coreGeo, haloGeo);

    for (const n of layout.nodes) {
      const grp = new THREE.Group();
      grp.position.set(n.x, n.y, n.z);
      nodePos.set(n.id, grp.position.clone());

      const mat = new THREE.MeshPhysicalMaterial({
        color: n.rank === 1 ? 0x3b0f1e : 0x0a162b,
        emissive: n.colorHex,
        emissiveIntensity: n.rank === 1 ? 1.15 : 0.55,
        metalness: 0.65,
        roughness: 0.18,
        clearcoat: 1.0,
        clearcoatRoughness: 0.14,
      });
      const core = new THREE.Mesh(coreGeo, mat);
      const scale = n.rank === 1 ? 1.38 : n.rank && n.rank <= 3 ? 1.15 : 0.95;
      core.scale.setScalar(scale);
      core.userData = { node: n };
      grp.add(core);
      pickables.push(core);

      const haloMat = new THREE.MeshBasicMaterial({
        color: n.colorHex,
        transparent: true,
        opacity: n.rank === 1 ? 0.85 : 0.42,
      });
      const halo = new THREE.Mesh(haloGeo, haloMat);
      halo.scale.setScalar(scale);
      halo.rotation.x = Math.PI / 2 + 0.35;
      grp.add(halo);
      disposables.push(mat, haloMat);

      const glowTex = makeGlowTexture(n.cssColor);
      const glowMat = new THREE.SpriteMaterial({
        map: glowTex,
        transparent: true,
        opacity: n.rank === 1 ? 0.9 : 0.48,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      });
      const glow = new THREE.Sprite(glowMat);
      glow.scale.setScalar(n.rank === 1 ? 2.15 : 1.35);
      grp.add(glow);
      disposables.push(glowTex, glowMat);

      if (showLabels) {
        const label = makeLabelSprite(n);
        grp.add(label);
        if (label.material.map) disposables.push(label.material.map);
        disposables.push(label.material);
      }

      if (n.rank === 1) {
        const ptLight = new THREE.PointLight(0xfb7185, 2.2, 6.5);
        grp.add(ptLight);
        for (let b = 0; b < 2; b++) {
          const bGeo = new THREE.RingGeometry(0.55, 0.62, 48);
          const bMat = new THREE.MeshBasicMaterial({
            color: 0xfb7185,
            side: THREE.DoubleSide,
            transparent: true,
            opacity: 0.7,
          });
          const br = new THREE.Mesh(bGeo, bMat);
          br.rotation.x = Math.PI / 2;
          grp.add(br);
          blastRings.push({ mesh: br, phase: b * 0.5 });
          disposables.push(bGeo, bMat);
        }
      }

      scene.add(grp);
      nodeGroups.set(n.id, { group: grp, core, halo, mat, rank: n.rank });
    }

    // Curved call conduits + animated data-packet pulses
    const topSvc = layout.nodes.find((n) => n.rank === 1)?.id ?? null;
    const pulseGeo = new THREE.SphereGeometry(0.075, 10, 10);
    disposables.push(pulseGeo);
    const pulses: Array<{
      curve: THREE.CatmullRomCurve3;
      mesh: THREE.Mesh;
      speed: number;
      offset: number;
    }> = [];
    const edgeMeshes: Array<{
      caller: string;
      callee: string;
      mat: THREE.MeshBasicMaterial;
      baseOp: number;
    }> = [];

    layout.edges.forEach((e, idx) => {
      const a = nodePos.get(e.caller_service_id);
      const b = nodePos.get(e.callee_service_id);
      if (!a || !b) return;
      const mid = a.clone().add(b).multiplyScalar(0.5);
      const dist = a.distanceTo(b);
      mid.y += Math.min(1.4, dist * 0.16);
      // Slight lateral arch so bidirectional edges don't collide
      mid.x += Math.sin(idx * 2.1) * 0.25;
      const curve = new THREE.CatmullRomCurve3([a, mid, b]);
      const isHot =
        topSvc !== null && (e.caller_service_id === topSvc || e.callee_service_id === topSvc);
      const tubeGeo = new THREE.TubeGeometry(curve, 24, isHot ? 0.032 : 0.02, 8, false);
      const baseOp = isHot ? 0.68 : 0.3;
      const tubeMat = new THREE.MeshBasicMaterial({
        color: isHot ? 0xfb7185 : 0x38bdf8,
        transparent: true,
        opacity: baseOp,
      });
      scene.add(new THREE.Mesh(tubeGeo, tubeMat));
      edgeMeshes.push({ caller: e.caller_service_id, callee: e.callee_service_id, mat: tubeMat, baseOp });
      disposables.push(tubeGeo, tubeMat);

      const pMat = new THREE.MeshBasicMaterial({ color: isHot ? 0xfda4af : 0x7dd3fc });
      const pMesh = new THREE.Mesh(pulseGeo, pMat);
      scene.add(pMesh);
      pulses.push({
        curve,
        mesh: pMesh,
        speed: isHot ? 0.42 : 0.22 + (idx % 4) * 0.04,
        offset: (idx * 0.27) % 1,
      });
      disposables.push(pMat);
    });

    // Raycasting for hover & click inspection
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2(-2, -2);
    let activeHoverId: string | null = null;

    function updatePointer(ev: PointerEvent) {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
    }

    function onMove(ev: PointerEvent) {
      updatePointer(ev);
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (hits.length > 0) {
        const node = hits[0].object.userData.node as LayoutNode;
        renderer.domElement.style.cursor = "pointer";
        if (activeHoverId !== node.id) {
          activeHoverId = node.id;
          setHovered(node);
        }
      } else {
        renderer.domElement.style.cursor = "grab";
        if (activeHoverId !== null) {
          activeHoverId = null;
          setHovered(null);
        }
      }
    }

    function onClick(ev: PointerEvent) {
      updatePointer(ev);
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      if (hits.length > 0 && onSelectService) {
        const node = hits[0].object.userData.node as LayoutNode;
        onSelectService(node.id);
      }
    }

    renderer.domElement.addEventListener("pointermove", onMove);
    const onContextLost = (ev: Event) => { ev.preventDefault(); setFallback2d(true); };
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
    let inView = true;
    let docVisible = !document.hidden;
    const io = new IntersectionObserver((ents) => { inView = ents[0]?.isIntersecting ?? true; }, { threshold: 0.05 });
    io.observe(host);
    const onVis = () => { docVisible = !document.hidden; };
    document.addEventListener("visibilitychange", onVis);

    const clock = new THREE.Clock();
    let raf = 0;

    const animate = () => {
      raf = requestAnimationFrame(animate);
      if (!inView || !docVisible) return;
      const t = clock.getElapsedTime();
      const rp = replayRef.current;
      controls.autoRotate = autoRotateRef.current && !reducedMotion;

      // Smooth camera preset transition
      if (camTargetRef.current) {
        camera.position.lerp(camTargetRef.current.pos, 0.08);
        controls.target.lerp(camTargetRef.current.look, 0.08);
        if (
          camera.position.distanceTo(camTargetRef.current.pos) < 0.05 &&
          controls.target.distanceTo(camTargetRef.current.look) < 0.05
        ) {
          camTargetRef.current = null;
        }
      }

      // Highlight selected ego-network
      const sel = selectedRef.current;
      edgeMeshes.forEach((em) => {
        if (!sel) {
          em.mat.opacity = em.baseOp;
        } else {
          const hit = em.caller === sel || em.callee === sel;
          em.mat.opacity = hit ? 0.9 : 0.08;
        }
      });

      nodeGroups.forEach((entry, id) => {
        entry.core.rotation.y = t * 0.45;
        entry.halo.rotation.z = t * 0.7;
        const rankWeight = entry.rank === 1 ? Math.max(0.18, rp) : entry.rank && entry.rank <= 3 ? Math.max(0.28, rp * 0.85) : 0.42;
        entry.mat.emissiveIntensity =
          sel === id ? 1.45 : id === topSvc ? rankWeight * (1.05 + Math.sin(t * 3.2) * 0.28) : rankWeight * 0.72;
      });

      if (!reducedMotion) {
        for (const p of pulses) {
          const u = (t * p.speed + p.offset) % 1;
          p.curve.getPointAt(u, p.mesh.position);
        }
        for (const br of blastRings) {
          const ph = (t * 0.55 + br.phase) % 1;
          br.mesh.scale.setScalar(1 + ph * (1.0 + rp * 1.4));
          (br.mesh.material as THREE.MeshBasicMaterial).opacity = rp < 0.25 ? 0 : (1 - ph) * Math.min(0.8, rp * 0.8);
        }
      } else {
        for (const p of pulses) {
          p.curve.getPointAt(p.offset, p.mesh.position);
        }
      }

      controls.update();
      composer.render();
    };
    animate();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", onResize);
      renderer.domElement.removeEventListener("pointermove", onMove);
      io.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      renderer.domElement.removeEventListener("click", onClick);
      renderer.domElement.removeEventListener("webglcontextlost", onContextLost);
      controls.dispose();
      bloomPass.dispose();
      composer.dispose();
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      host.innerHTML = "";
    };
  }, [layout, height, showLabels, onSelectService]);

  // Crisp Canvas 2D fallback (zero WebGL console errors in restricted browsers/CI)
  if (fallback2d) {
    return (
      <div
        role="img"
        aria-label={ariaLabel}
        style={{ height }}
        className="relative w-full overflow-hidden rounded-xl ops-grid-backdrop bg-[#03050a] flex items-center justify-center p-4"
      >
        <svg viewBox="0 0 800 420" className="w-full h-full">
          {layout.edges.map((e, i) => {
            const a = layout.nodes.find((n) => n.id === e.caller_service_id);
            const b = layout.nodes.find((n) => n.id === e.callee_service_id);
            if (!a || !b) return null;
            const ax = 400 + a.x * 58;
            const ay = 210 - a.y * 55 + a.z * 14;
            const bx = 400 + b.x * 58;
            const by = 210 - b.y * 55 + b.z * 14;
            return (
              <line
                key={i}
                x1={ax}
                y1={ay}
                x2={bx}
                y2={by}
                stroke={a.rank === 1 || b.rank === 1 ? "#fb7185" : "#38bdf8"}
                strokeOpacity={0.55}
                strokeWidth={1.6}
              />
            );
          })}
          {layout.nodes.map((n) => {
            const x = 400 + n.x * 58;
            const y = 210 - n.y * 55 + n.z * 14;
            return (
              <g
                key={n.id}
                onClick={() => onSelectService?.(n.id)}
                className="cursor-pointer"
              >
                <circle cx={x} cy={y} r={n.rank === 1 ? 15 : 10} fill={n.cssColor} fillOpacity={0.85} />
                <text x={x} y={y - 18} textAnchor="middle" fill="#e5ecf6" fontSize={11} fontFamily="monospace">
                  {n.shortName}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    );
  }

  return (
    <div className="relative w-full overflow-hidden rounded-xl" style={{ height }}>
      <div
        ref={containerRef}
        role="img"
        aria-label={ariaLabel}
        style={{ height }}
        className="w-full"
      />
      {hovered && (
        <div className="pointer-events-none absolute top-3 right-3 rounded-lg border border-sky-400/40 bg-[#03050a]/90 px-3 py-2 text-[11px] font-mono backdrop-blur">
          <p className="text-ops-text font-semibold">
            {hovered.rank ? `#${hovered.rank} ` : ""}
            {hovered.id}
          </p>
          <p className="text-ops-muted">
            score={hovered.score.toFixed(4)} · in={hovered.inDeg} · out={hovered.outDeg}
          </p>
        </div>
      )}
    </div>
  );
}
