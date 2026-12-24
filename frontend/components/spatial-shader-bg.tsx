"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";

const VERT = /* glsl */ `
  uniform float uTime;
  uniform vec2 uPointer;
  varying vec2 vUv;
  varying float vElevation;

  void main() {
    vUv = uv;
    vec3 pos = position;
    float wave1 = sin(pos.x * 0.42 + uTime * 0.55) * cos(pos.y * 0.35 + uTime * 0.32);
    float wave2 = sin(pos.x * 0.9 - uTime * 0.4 + uPointer.x * 1.4) * 0.35;
    float ridge = exp(-pow(uv.y - 0.52, 2.0) * 18.0) * 0.32;
    pos.z += (wave1 * 0.52 + wave2) * (1.0 - uv.y * 0.35) + ridge;
    vElevation = pos.z;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(pos, 1.0);
  }
`;

const FRAG = /* glsl */ `
  uniform float uTime;
  uniform vec2 uPointer;
  varying vec2 vUv;
  varying float vElevation;

  void main() {
    // Perspective holographic grid floor
    vec2 gUv = vUv * vec2(32.0, 22.0);
    gUv.y -= uTime * 0.45;
    vec2 grid = abs(fract(gUv - 0.5) - 0.5);
    float lw = 0.042 + vUv.y * 0.025;
    float lx = 1.0 - smoothstep(0.0, lw, grid.x);
    float ly = 1.0 - smoothstep(0.0, lw, grid.y);
    float line = max(lx, ly);

    // Sweeping laser pulse travelling along depth
    float pulseWave = exp(-pow(fract(vUv.y - uTime * 0.12) - 0.5, 2.0) * 60.0);

    vec3 cyan = vec3(0.18, 0.72, 1.0);
    vec3 indigo = vec3(0.28, 0.16, 0.85);
    vec3 emerald = vec3(0.06, 0.78, 0.62);

    float mixT = clamp((vElevation + 0.9) * 0.55, 0.0, 1.0);
    vec3 gridCol = mix(indigo, cyan, mixT);
    gridCol = mix(gridCol, emerald, pulseWave * 0.45);

    // Distance fade + side vignette
    float distFade = smoothstep(0.0, 0.25, vUv.y) * (1.0 - smoothstep(0.68, 1.0, vUv.y));
    float sideFade = smoothstep(0.0, 0.18, vUv.x) * (1.0 - smoothstep(0.82, 1.0, vUv.x));
    float alpha = line * distFade * sideFade * (0.28 + pulseWave * 0.36);

    // Subtle glowing surface veil around cursor
    float pDist = length(vUv - vec2(uPointer.x * 0.5 + 0.5, 0.38));
    float cursorGlow = exp(-pDist * pDist * 9.0) * 0.16;

    vec3 finalCol = gridCol * (0.85 + pulseWave * 1.1) + cyan * cursorGlow;
    gl_FragColor = vec4(finalCol, clamp(alpha + cursorGlow * distFade, 0.0, 0.72));
  }
`;

function hasWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return Boolean(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

export function SpatialShaderBg() {
  const hostRef = useRef<HTMLDivElement>(null);
  const [fallback, setFallback] = useState(false);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced || !hasWebGL()) {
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

    const w = window.innerWidth;
    const h = window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    renderer.setSize(w, h);
    host.innerHTML = "";
    host.appendChild(renderer.domElement);
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(54, w / h, 0.1, 80);
    camera.position.set(0, 3.6, 11.2);
    camera.lookAt(0, -1.2, 0);

    // GLSL Holographic Wave Grid Plane
    const planeGeo = new THREE.PlaneGeometry(34, 24, 96, 64);
    const shaderMat = new THREE.ShaderMaterial({
      vertexShader: VERT,
      fragmentShader: FRAG,
      uniforms: {
        uTime: { value: 0 },
        uPointer: { value: new THREE.Vector2(0, 0) },
      },
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const gridMesh = new THREE.Mesh(planeGeo, shaderMat);
    gridMesh.rotation.x = -Math.PI / 2.28;
    gridMesh.position.set(0, -2.55, -2.5);
    scene.add(gridMesh);

    // Thin Blue-Laser Horizon Core (per blue-laser-clean-glass-layout)
    const beamGeo = new THREE.PlaneGeometry(38, 0.08);
    const beamMat = new THREE.MeshBasicMaterial({
      color: 0xbae6fd,
      transparent: true,
      opacity: 0.72,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const beam = new THREE.Mesh(beamGeo, beamMat);
    beam.position.set(0, 0.85, -14);
    scene.add(beam);

    const haloGeo = new THREE.PlaneGeometry(42, 3.2);
    const haloCanvas = document.createElement("canvas");
    haloCanvas.width = 64;
    haloCanvas.height = 128;
    const hctx = haloCanvas.getContext("2d")!;
    const hgrad = hctx.createLinearGradient(0, 0, 0, 128);
    hgrad.addColorStop(0, "rgba(56,189,248,0)");
    hgrad.addColorStop(0.46, "rgba(56,189,248,0.22)");
    hgrad.addColorStop(0.5, "rgba(186,230,253,0.45)");
    hgrad.addColorStop(0.54, "rgba(99,102,241,0.22)");
    hgrad.addColorStop(1, "rgba(99,102,241,0)");
    hctx.fillStyle = hgrad;
    hctx.fillRect(0, 0, 64, 128);
    const haloTex = new THREE.CanvasTexture(haloCanvas);
    const haloMat = new THREE.MeshBasicMaterial({
      map: haloTex,
      transparent: true,
      opacity: 0.65,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const halo = new THREE.Mesh(haloGeo, haloMat);
    halo.position.set(0, 0.85, -14.2);
    scene.add(halo);

    // Subtle 3D Ambient Particle Field
    const pCount = 220;
    const pPos = new Float32Array(pCount * 3);
    for (let i = 0; i < pCount; i++) {
      pPos[i * 3] = (Math.random() - 0.5) * 32;
      pPos[i * 3 + 1] = (Math.random() - 0.5) * 16;
      pPos[i * 3 + 2] = (Math.random() - 0.5) * 20 - 4;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute("position", new THREE.BufferAttribute(pPos, 3));
    const pMat = new THREE.PointsMaterial({
      color: 0x7dd3fc,
      size: 0.09,
      transparent: true,
      opacity: 0.48,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const stars = new THREE.Points(pGeo, pMat);
    scene.add(stars);

    const targetPtr = new THREE.Vector2(0, 0);
    const smoothPtr = new THREE.Vector2(0, 0);
    const onPointer = (e: PointerEvent) => {
      targetPtr.x = (e.clientX / window.innerWidth) * 2 - 1;
      targetPtr.y = -((e.clientY / window.innerHeight) * 2 - 1);
    };
    const onResize = () => {
      const nw = window.innerWidth;
      const nh = window.innerHeight;
      camera.aspect = nw / nh;
      camera.updateProjectionMatrix();
      renderer.setSize(nw, nh);
    };
    const onLost = (e: Event) => {
      e.preventDefault();
      setFallback(true);
    };

    window.addEventListener("pointermove", onPointer, { passive: true });
    window.addEventListener("resize", onResize);
    renderer.domElement.addEventListener("webglcontextlost", onLost);

    const clock = new THREE.Clock();
    let raf = 0;
    const loop = () => {
      raf = requestAnimationFrame(loop);
      if (document.hidden) return;
      const t = clock.getElapsedTime();
      smoothPtr.lerp(targetPtr, 0.04);
      shaderMat.uniforms.uTime.value = t;
      shaderMat.uniforms.uPointer.value.copy(smoothPtr);
      camera.position.x = smoothPtr.x * 1.1;
      camera.position.y = 3.6 + smoothPtr.y * 0.45;
      camera.lookAt(smoothPtr.x * 0.35, -1.2, 0);
      stars.rotation.y = t * 0.015;
      beamMat.opacity = 0.58 + Math.sin(t * 1.6) * 0.14;
      renderer.render(scene, camera);
    };
    loop();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", onPointer);
      window.removeEventListener("resize", onResize);
      renderer.domElement.removeEventListener("webglcontextlost", onLost);
      planeGeo.dispose();
      shaderMat.dispose();
      beamGeo.dispose();
      beamMat.dispose();
      haloGeo.dispose();
      haloTex.dispose();
      haloMat.dispose();
      pGeo.dispose();
      pMat.dispose();
      renderer.dispose();
      host.innerHTML = "";
    };
  }, []);

  return (
    <div
      aria-hidden="true"
      className="fixed inset-0 z-0 pointer-events-none overflow-hidden"
    >
      {/* Static laser-horizon fallback poster underneath / under reduced motion */}
      <div className="absolute inset-0 bg-[#03060d]" />
      <div
        className="absolute inset-x-0 top-[42%] h-[2px] opacity-55"
        style={{
          background:
            "linear-gradient(90deg, transparent 0%, rgba(56,189,248,0.4) 22%, rgba(186,230,253,0.95) 50%, rgba(99,102,241,0.4) 78%, transparent 100%)",
          boxShadow: "0 0 60px 16px rgba(56,189,248,0.22)",
        }}
      />
      <div
        className="absolute inset-0 opacity-60"
        style={{
          backgroundImage:
            "radial-gradient(ellipse 75% 45% at 20% 0%, rgba(56,189,248,0.12), transparent 65%), radial-gradient(ellipse 65% 40% at 85% 15%, rgba(99,102,241,0.11), transparent 60%)",
        }}
      />
      {!fallback && <div ref={hostRef} className="absolute inset-0" />}
    </div>
  );
}
