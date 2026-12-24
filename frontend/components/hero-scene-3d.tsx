"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";

function hasWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return Boolean(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

function makeGlowSprite(hex: string, size = 128): THREE.CanvasTexture {
  const cv = document.createElement("canvas");
  cv.width = size;
  cv.height = size;
  const ctx = cv.getContext("2d")!;
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  g.addColorStop(0, `${hex}ff`);
  g.addColorStop(0.25, `${hex}aa`);
  g.addColorStop(0.6, `${hex}28`);
  g.addColorStop(1, `${hex}00`);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  const t = new THREE.CanvasTexture(cv);
  t.needsUpdate = true;
  return t;
}

export function HeroScene3D() {
  const hostRef = useRef<HTMLDivElement>(null);
  const [fallback, setFallback] = useState(false);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (!hasWebGL()) {
      setFallback(true);
      return;
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      setFallback(true);
      return;
    }

    const w = Math.max(host.clientWidth, 320);
    const h = Math.max(host.clientHeight, 360);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.25;
    host.innerHTML = "";
    host.appendChild(renderer.domElement);
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 80);
    camera.position.set(0, 0.4, 9.8);

    const disposables: Array<{ dispose: () => void }> = [];

    // Lights
    scene.add(new THREE.AmbientLight(0x1e3a5f, 1.5));
    const key = new THREE.DirectionalLight(0xe0f2fe, 2.2);
    key.position.set(7, 9, 8);
    scene.add(key);
    const rim = new THREE.PointLight(0x38bdf8, 4.5, 22);
    rim.position.set(-4.5, 2.5, 4);
    scene.add(rim);
    const alertPt = new THREE.PointLight(0xfb7185, 3.0, 18);
    alertPt.position.set(5.2, -1.8, 3);
    scene.add(alertPt);

    // Master 3D Observatory Rig positioned on the right side of the wide hero viewport
    const rig = new THREE.Group();
    const shiftRig = () => {
      rig.position.x = window.innerWidth >= 1024 ? 2.55 : 0;
      rig.scale.setScalar(window.innerWidth >= 1024 ? 1.05 : 0.72);
    };
    shiftRig();
    scene.add(rig);

    // 1. Translucent Glowing Geodesic Inner Core
    const innerGeo = new THREE.IcosahedronGeometry(1.38, 2);
    const innerMat = new THREE.MeshPhysicalMaterial({
      color: 0x0ea5e9,
      emissive: 0x0369a1,
      emissiveIntensity: 0.72,
      roughness: 0.18,
      metalness: 0.35,
      transmission: 0.2,
      transparent: true,
      opacity: 0.62,
      flatShading: true,
    });
    const innerMesh = new THREE.Mesh(innerGeo, innerMat);
    rig.add(innerMesh);
    disposables.push(innerGeo, innerMat);

    // 2. Outer Wireframe Geodesic Cage
    const cageGeo = new THREE.IcosahedronGeometry(2.15, 2);
    const wireGeo = new THREE.WireframeGeometry(cageGeo);
    const wireMat = new THREE.LineBasicMaterial({
      color: 0x7dd3fc,
      transparent: true,
      opacity: 0.34,
    });
    const cage = new THREE.LineSegments(wireGeo, wireMat);
    rig.add(cage);
    disposables.push(cageGeo, wireGeo, wireMat);

    // Core additive bloom sprite
    const coreTex = makeGlowSprite("#38bdf8", 256);
    const coreSpriteMat = new THREE.SpriteMaterial({
      map: coreTex,
      transparent: true,
      opacity: 0.55,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const coreGlow = new THREE.Sprite(coreSpriteMat);
    coreGlow.scale.setScalar(5.8);
    rig.add(coreGlow);
    disposables.push(coreTex, coreSpriteMat);

    // 3. Three Tilted Gyro Orbital Telemetry Rings
    const rings: THREE.Mesh[] = [];
    const ringSpecs = [
      { r: 2.75, tube: 0.018, col: 0x38bdf8, rx: 1.15, ry: 0.2, op: 0.72 },
      { r: 3.35, tube: 0.014, col: 0x10b981, rx: -0.78, ry: 0.65, op: 0.54 },
      { r: 3.92, tube: 0.012, col: 0xa78bfa, rx: 0.32, ry: -1.1, op: 0.42 },
    ];
    for (const s of ringSpecs) {
      const rGeo = new THREE.TorusGeometry(s.r, s.tube, 12, 120);
      const rMat = new THREE.MeshBasicMaterial({
        color: s.col,
        transparent: true,
        opacity: s.op,
        blending: THREE.AdditiveBlending,
      });
      const rMesh = new THREE.Mesh(rGeo, rMat);
      rMesh.rotation.set(s.rx, s.ry, 0);
      rig.add(rMesh);
      rings.push(rMesh);
      disposables.push(rGeo, rMat);
    }

    // 4. Orbiting Service Satellites & Bezier Telemetry Arcs to Core
    const satGeo = new THREE.OctahedronGeometry(0.16, 0);
    const pulseGeo = new THREE.SphereGeometry(0.055, 10, 10);
    disposables.push(satGeo, pulseGeo);

    const satSpecs = [
      { r: 2.75, angle: 0.4, yOff: 0.9, col: 0xfb7185, hex: "#fb7185", hot: true },
      { r: 2.85, angle: 2.1, yOff: -0.6, col: 0x38bdf8, hex: "#38bdf8", hot: false },
      { r: 3.3, angle: 3.8, yOff: 1.25, col: 0x10b981, hex: "#10b981", hot: false },
      { r: 3.15, angle: 5.1, yOff: -1.15, col: 0xfbbf24, hex: "#fbbf24", hot: false },
      { r: 3.7, angle: 1.35, yOff: -0.2, col: 0x60a5fa, hex: "#60a5fa", hot: false },
      { r: 3.55, angle: 4.5, yOff: 0.55, col: 0xa78bfa, hex: "#a78bfa", hot: false },
    ];
    const satNodes: THREE.Group[] = [];
    const pulses: Array<{
      curve: THREE.CatmullRomCurve3;
      mesh: THREE.Mesh;
      speed: number;
      phase: number;
    }> = [];
    const satAnchorGroup = new THREE.Group();
    rig.add(satAnchorGroup);

    const satPositions = satSpecs.map((s) => {
      const p = new THREE.Vector3(Math.cos(s.angle) * s.r, s.yOff, Math.sin(s.angle) * s.r);
      const grp = new THREE.Group();
      grp.position.copy(p);

      const m = new THREE.MeshStandardMaterial({
        color: s.col,
        emissive: s.col,
        emissiveIntensity: s.hot ? 1.5 : 0.85,
        metalness: 0.5,
        roughness: 0.2,
      });
      const sat = new THREE.Mesh(satGeo, m);
      sat.scale.setScalar(s.hot ? 1.45 : 1.0);
      grp.add(sat);

      const stex = makeGlowSprite(s.hex, 96);
      const smat = new THREE.SpriteMaterial({
        map: stex,
        transparent: true,
        opacity: s.hot ? 0.95 : 0.6,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const sg = new THREE.Sprite(smat);
      sg.scale.setScalar(s.hot ? 1.45 : 0.95);
      grp.add(sg);

      satAnchorGroup.add(grp);
      satNodes.push(grp);
      disposables.push(m, stex, smat);
      return { p, s };
    });

    satPositions.forEach(({ p, s }, idx) => {
      const mid = p.clone().multiplyScalar(0.5);
      mid.y += idx % 2 === 0 ? 0.55 : -0.55;
      const curve = new THREE.CatmullRomCurve3([new THREE.Vector3(0, 0, 0), mid, p]);
      const tGeo = new THREE.TubeGeometry(curve, 24, s.hot ? 0.022 : 0.014, 8, false);
      const tMat = new THREE.MeshBasicMaterial({
        color: s.col,
        transparent: true,
        opacity: s.hot ? 0.72 : 0.36,
        blending: THREE.AdditiveBlending,
      });
      satAnchorGroup.add(new THREE.Mesh(tGeo, tMat));
      disposables.push(tGeo, tMat);

      const pm = new THREE.MeshBasicMaterial({ color: s.hot ? 0xfecdd3 : 0xbae6fd });
      const pMesh = new THREE.Mesh(pulseGeo, pm);
      satAnchorGroup.add(pMesh);
      pulses.push({ curve, mesh: pMesh, speed: s.hot ? 0.62 : 0.36 + (idx % 3) * 0.06, phase: idx * 0.19 });
      disposables.push(pm);
    });

    // Inter-satellite laser mesh
    for (let i = 0; i < satPositions.length; i++) {
      const a = satPositions[i].p;
      const b = satPositions[(i + 1) % satPositions.length].p;
      const mid = a.clone().add(b).multiplyScalar(0.55);
      const c = new THREE.CatmullRomCurve3([a, mid, b]);
      const lg = new THREE.TubeGeometry(c, 20, 0.01, 6, false);
      const lm = new THREE.MeshBasicMaterial({
        color: 0x38bdf8,
        transparent: true,
        opacity: 0.22,
        blending: THREE.AdditiveBlending,
      });
      satAnchorGroup.add(new THREE.Mesh(lg, lm));
      disposables.push(lg, lm);
    }

    const target = new THREE.Vector2(0, 0);
    const smooth = new THREE.Vector2(0, 0);
    const onPtr = (e: PointerEvent) => {
      target.x = (e.clientX / window.innerWidth) * 2 - 1;
      target.y = -((e.clientY / window.innerHeight) * 2 - 1);
    };
    const onResize = () => {
      if (!host) return;
      const nw = Math.max(host.clientWidth, 320);
      const nh = Math.max(host.clientHeight, 360);
      camera.aspect = nw / nh;
      camera.updateProjectionMatrix();
      renderer.setSize(nw, nh);
      shiftRig();
    };
    const onLost = (e: Event) => {
      e.preventDefault();
      setFallback(true);
    };

    window.addEventListener("pointermove", onPtr, { passive: true });
    window.addEventListener("resize", onResize);
    renderer.domElement.addEventListener("webglcontextlost", onLost);

    const clock = new THREE.Clock();
    let raf = 0;
    const animate = () => {
      raf = requestAnimationFrame(animate);
      if (document.hidden) return;
      const t = reduced ? 0 : clock.getElapsedTime();
      smooth.lerp(target, 0.05);

      innerMesh.rotation.y = t * 0.28 + smooth.x * 0.35;
      innerMesh.rotation.x = t * 0.14 - smooth.y * 0.25;
      cage.rotation.y = -t * 0.18 + smooth.x * 0.25;
      cage.rotation.z = t * 0.09;
      satAnchorGroup.rotation.y = t * 0.16 + smooth.x * 0.42;
      satAnchorGroup.rotation.x = Math.sin(t * 0.25) * 0.12 - smooth.y * 0.22;

      rings[0].rotation.z = t * 0.28;
      rings[1].rotation.z = -t * 0.2;
      rings[2].rotation.y = t * 0.15;

      satNodes.forEach((g, idx) => {
        g.rotation.y = t * 1.1 + idx;
        g.rotation.x = t * 0.7;
      });
      for (const p of pulses) {
        const u = (t * p.speed + p.phase) % 1;
        p.curve.getPointAt(u, p.mesh.position);
      }

      camera.position.x = smooth.x * 0.85;
      camera.position.y = 0.4 + smooth.y * 0.55;
      camera.lookAt(0, 0, 0);
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", onPtr);
      window.removeEventListener("resize", onResize);
      renderer.domElement.removeEventListener("webglcontextlost", onLost);
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      host.innerHTML = "";
    };
  }, []);

  if (fallback) {
    return (
      <div
        aria-hidden="true"
        className="absolute inset-0 pointer-events-none flex items-center justify-end pr-12 opacity-60"
      >
        <div
          className="h-72 w-72 rounded-full border border-sky-400/40"
          style={{
            background:
              "radial-gradient(circle, rgba(56,189,248,0.28) 0%, rgba(99,102,241,0.12) 45%, transparent 72%)",
            boxShadow: "0 0 80px rgba(56,189,248,0.25)",
          }}
        />
      </div>
    );
  }

  return <div ref={hostRef} aria-hidden="true" className="absolute inset-0 pointer-events-none" />;
}
