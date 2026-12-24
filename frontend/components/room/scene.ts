import * as THREE from "three";
import { FINS } from "@/components/hall/fins";
import { clamp01, damp } from "@/components/hall/track";
import { SIGNALS } from "@/lib/signals";
import type { RoomModel } from "./model";
import {
  CABINET, CABINET_FRAG, CABINET_VERT, CABLE_FRAG, CABLE_VERT, FLOOR_FRAG, FLOOR_VERT, PART, SPILL_FRAG, SPILL_VERT,
} from "./shaders";

export type RoomView = "front" | "above";

export interface RoomEvents {
  onReady: () => void;
  onLost: () => void;
  /** The cabinet under the pointer, or null. */
  onPoint: (index: number | null) => void;
  /** A cabinet was clicked, or the empty floor. */
  onPick: (index: number | null) => void;
  /** Where the label of a cabinet belongs, in pixels, and how near it is (0 far, 1 near). */
  onLabel: (index: number, x: number, y: number, near: number) => void;
}

/** What the page wants to see. Everything moves there smoothly. */
export interface RoomState {
  /** How far the analysis has come: 1 calls, 2 metrics, 3 logs, 4 traces, 5 ranking. */
  stage: number;
  pointed: number | null;
  picked: number | null;
  view: RoomView;
  /** Swaying camera and calls running through the cables. */
  moving: boolean;
}

type Pt = [number, number, number];

/** Collects the four-cornered faces of one cabinet. */
class Mesher {
  readonly position: number[] = [];
  readonly normal: number[] = [];
  readonly uv: number[] = [];
  readonly part: number[] = [];
  readonly hinged: number[] = [];
  readonly index: number[] = [];

  /** Corners run counter-clockwise from the bottom left; `uv` is left, bottom, right, top. */
  quad(c: [Pt, Pt, Pt, Pt], normal: Pt, uv: [number, number, number, number], part: number, hinged = false) {
    const b = this.position.length / 3;
    const [l, bt, r, t] = uv;
    [[l, bt], [r, bt], [r, t], [l, t]].forEach((st, i) => {
      this.position.push(...c[i]);
      this.normal.push(...normal);
      this.uv.push(...st);
      this.part.push(part);
      this.hinged.push(hinged ? 1 : 0);
    });
    this.index.push(b, b + 1, b + 2, b, b + 2, b + 3);
  }

  build(): THREE.InstancedBufferGeometry {
    const g = new THREE.InstancedBufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(this.position, 3));
    g.setAttribute("normal", new THREE.Float32BufferAttribute(this.normal, 3));
    g.setAttribute("uv", new THREE.Float32BufferAttribute(this.uv, 2));
    g.setAttribute("aPart", new THREE.Float32BufferAttribute(this.part, 1));
    g.setAttribute("aHinged", new THREE.Float32BufferAttribute(this.hinged, 1));
    g.setIndex(this.index);
    return g;
  }
}

const { w: W, h: H, d: D, foot, top, shelf } = CABINET;
const L = -W / 2, R = W / 2, F = D / 2, B = -D / 2;

/** Door, its fins in relief, and the foot below it. Both door photographs have their own fins. */
function doorGeometry(side: "l" | "r") {
  const m = new Mesher();
  const t = 0.024, u = (x: number) => (x - L) / W, v = (y: number) => y / H;
  m.quad([[L, foot, F], [R, foot, F], [R, top, F], [L, top, F]], [0, 0, 1], [0, v(foot), 1, v(top)], PART.door, true);
  m.quad([[R, foot, F - t], [L, foot, F - t], [L, top, F - t], [R, top, F - t]], [0, 0, -1], [0, 0, 1, 1], PART.doorBack, true);
  m.quad([[R, foot, F], [R, foot, F - t], [R, top, F - t], [R, top, F]], [1, 0, 0], [0, 0, 1, 1], PART.metal, true);
  m.quad([[L, top, F], [R, top, F], [R, top, F - t], [L, top, F - t]], [0, 1, 0], [0, 0, 1, 1], PART.metal, true);
  m.quad([[L, 0, F], [R, 0, F], [R, foot, F], [L, foot, F]], [0, 0, 1], [0, 0, 1, v(foot)], PART.foot);
  for (const fin of FINS[side]) {
    const at = fin.map(([x, y, h]): Pt => [L + (x / 640) * W, (1 - y / 2336) * H, F + 0.002 + h]);
    // fins that reach below the door stop at its lower edge
    for (const p of at) p[1] = Math.max(p[1], foot);
    const base = m.position.length / 3;
    for (const p of at) {
      m.position.push(...p);
      m.normal.push(0, 0, 1);
      m.uv.push(u(p[0]), v(p[1]));
      m.part.push(PART.fin);
      m.hinged.push(1);
    }
    for (const tri of THREE.ShapeUtils.triangulateShape(fin.map(([x, y]) => new THREE.Vector2(x, y)), [])) m.index.push(...tri.map((i) => base + i));
    at.forEach((a, i) => {
      const b = at[(i + 1) % at.length];
      const dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy) || 1;
      m.quad([[a[0], a[1], F], [b[0], b[1], F], b, a], [dy / len, -dx / len, 0], [u(a[0]), v(a[1]), u(b[0]), v(b[1])], PART.finSide, true);
    });
  }
  return m.build();
}

function bodyGeometry() {
  const m = new Mesher();
  const all: [number, number, number, number] = [0, 0, 1, 1];
  m.quad([[L, 0, B], [L, 0, F], [L, H, F], [L, H, B]], [-1, 0, 0], [0.02, 0, 0.95, 0.97], PART.side);
  m.quad([[R, 0, F], [R, 0, B], [R, H, B], [R, H, F]], [1, 0, 0], [0.95, 0, 0.02, 0.97], PART.side);
  m.quad([[R, 0, B], [L, 0, B], [L, H, B], [R, H, B]], [0, 0, -1], [0.02, 0, 0.95, 0.97], PART.side);
  m.quad([[L, H, F], [R, H, F], [R, H, B], [L, H, B]], [0, 1, 0], all, PART.metal);
  // the opening behind the door
  const y: [number, number, number, number] = [0, foot / H, 1, top / H];
  const f = F - 0.026;
  m.quad([[L + 0.004, foot, f], [L + 0.004, foot, f - shelf], [L + 0.004, top, f - shelf], [L + 0.004, top, f]], [1, 0, 0], y, PART.inside);
  m.quad([[R - 0.004, foot, f - shelf], [R - 0.004, foot, f], [R - 0.004, top, f], [R - 0.004, top, f - shelf]], [-1, 0, 0], y, PART.inside);
  m.quad([[L, foot, f], [R, foot, f], [R, foot, f - shelf], [L, foot, f - shelf]], [0, 1, 0], [0, foot / H, 1, foot / H], PART.inside);
  m.quad([[L, top, f - shelf], [R, top, f - shelf], [R, top, f], [L, top, f]], [0, -1, 0], [0, top / H, 1, top / H], PART.inside);
  return m.build();
}

function shelfGeometry() {
  const m = new Mesher();
  const z = F - 0.026 - shelf;
  m.quad([[L + 0.012, foot, z], [R - 0.012, foot, z], [R - 0.012, top, z], [L + 0.012, top, z]], [0, 0, 1], [0, foot / H, 1, top / H], PART.drives);
  return m.build();
}

/** All calls in one mesh: tubes that rise from the caller and drop into the service it calls. */
function cableGeometry({ services, calls }: RoomModel) {
  const position: number[] = [], normal: number[] = [], along: number[] = [], length: number[] = [], ends: number[] = [], index: number[] = [];
  const rings = 40, sides = 7, radius = 0.021;
  const used = new Map<number, number>();
  const plug = (i: number) => {
    const k = used.get(i) ?? 0;
    used.set(i, k + 1);
    return [((k % 4) - 1.5) * 0.11, -0.12 - Math.floor(k / 4) * 0.12];
  };
  for (const call of calls) {
    const a = services[call.from], b = services[call.to];
    const [ax, az] = plug(call.from), [bx, bz] = plug(call.to);
    const p0 = new THREE.Vector3(a.x + ax, H - 0.05, a.z + az), p3 = new THREE.Vector3(b.x + bx, H - 0.05, b.z + bz);
    const rise = 0.42 + p0.distanceTo(p3) * 0.2;
    const curve = new THREE.CubicBezierCurve3(p0, p0.clone().setY(H + rise), p3.clone().setY(H + rise), p3);
    const len = curve.getLength();
    const frames = curve.computeFrenetFrames(rings, false);
    const base = position.length / 3;
    for (let r = 0; r <= rings; r++) {
      const p = curve.getPointAt(r / rings);
      for (let s = 0; s <= sides; s++) {
        const t = (s / sides) * Math.PI * 2;
        const n = frames.normals[r].clone().multiplyScalar(Math.cos(t)).addScaledVector(frames.binormals[r], Math.sin(t));
        position.push(p.x + n.x * radius, p.y + n.y * radius, p.z + n.z * radius);
        normal.push(n.x, n.y, n.z);
        along.push((r / rings) * len);
        length.push(len);
        ends.push(call.from, call.to);
        if (r < rings && s < sides) {
          const i = base + r * (sides + 1) + s;
          index.push(i, i + sides + 1, i + 1, i + 1, i + sides + 1, i + sides + 2);
        }
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(normal, 3));
  g.setAttribute("aAlong", new THREE.Float32BufferAttribute(along, 1));
  g.setAttribute("aLength", new THREE.Float32BufferAttribute(length, 1));
  g.setAttribute("aEnds", new THREE.Float32BufferAttribute(ends, 2));
  g.setIndex(index);
  return g;
}

interface Pose { az: number; el: number; dist: number; x: number; y: number; z: number }
const POSE_KEYS = ["az", "el", "dist", "x", "y", "z"] as const;
const FOV = 30;

export class RoomScene {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(FOV, 1, 0.1, 90);
  private readonly owned: { dispose(): void }[] = [];
  private readonly shared: Record<string, THREE.IUniform>;
  private readonly at: Float32Array;
  private readonly states: Float32Array;
  private readonly stateBuffers: THREE.InstancedBufferAttribute[] = [];
  private calls: THREE.ShaderMaterial | null = null;
  /** Door, lift, picked and dimmed of every cabinet, with the door's speed for its spring. */
  private readonly bodies: Array<{ door: number; speed: number; lift: number; picked: number; dim: number }>;
  private want: RoomState = { stage: 0, pointed: null, picked: null, view: "front", moving: true };
  private stage = 0;
  private readonly pose: Pose = { az: 0.95, el: 0.5, dist: 20, x: 0, y: 1, z: 0 };
  /** What the visitor added by dragging. */
  private readonly drag = { az: 0, el: 0, zoom: 1, vaz: 0, down: false, moved: 0, x: 0, y: 0, id: -1, touches: new Map<number, { x: number; y: number }>(), pinch: 0 };
  private readonly look = { x: 0, y: 0, tx: 0, ty: 0 };
  private width = 1;
  private height = 1;
  /** Part of the height, at the bottom, that something else covers. The cabinets stay above it. */
  private covered = 0;
  private fit = 12;
  private time = 0;
  private sway = 0;
  private last = 0;
  private raf = 0;
  private seen = true;
  private slow = 0;
  private dpr = 1;
  private disposed = false;

  constructor(private readonly canvas: HTMLCanvasElement, private readonly model: RoomModel, private readonly events: RoomEvents) {
    const { services } = model;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: "high-performance", stencil: false });
    const background = new THREE.Color(0x07080b);
    this.renderer.setClearColor(background, 1);
    this.dpr = Math.min(window.devicePixelRatio || 1, 1.75);
    this.renderer.setPixelRatio(this.dpr);
    this.bodies = services.map(() => ({ door: 0, speed: 0, lift: 0, picked: 0, dim: 0 }));
    this.at = Float32Array.from(services.flatMap((s) => [s.x, s.z]));
    this.states = new Float32Array(services.length * 4);
    this.shared = {
      uTime: { value: 0 },
      uLit: { value: new THREE.Vector3() },
      uVerdict: { value: 0 },
      uSignal: { value: SIGNALS.map((s) => new THREE.Color(s.color)) },
      uBackground: { value: background },
      uFog: { value: new THREE.Vector2(20, 40) },
    };
    this.build();
    canvas.addEventListener("webglcontextlost", this.lost);
    canvas.addEventListener("pointerdown", this.onDown);
    canvas.addEventListener("pointermove", this.onMove);
    canvas.addEventListener("pointerup", this.onUp);
    canvas.addEventListener("pointercancel", this.onUp);
    canvas.addEventListener("pointerleave", this.onLeave);
    canvas.addEventListener("wheel", this.onWheel, { passive: false });
  }

  private keep<T extends { dispose(): void }>(thing: T): T {
    this.owned.push(thing);
    return thing;
  }

  private build() {
    const { services, calls } = this.model;
    const names = ["door-l", "door-r", "end-l", "drives", "floor"];
    let waiting = names.length;
    const done = () => {
      if (--waiting === 0 && !this.disposed) {
        this.wake();
        this.events.onReady();
      }
    };
    const loader = new THREE.TextureLoader();
    const [doorL, doorR, steel, drives, tiles] = names.map((name) => {
      const t = this.keep(loader.load(`/hall/${name}.webp`, done, undefined, done));
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
      if (name === "floor") t.wrapS = t.wrapT = THREE.RepeatWrapping;
      return t;
    });
    // the drive strip is read cell by cell, so smaller versions of it would bleed into each other
    drives.generateMipmaps = false;
    drives.minFilter = THREE.LinearFilter;

    const share = services.map((s) => [s.findings.metrics?.share ?? 0, s.findings.logs?.share ?? 0, s.findings.traces?.share ?? 0, s.candidate?.rank === 1 ? 1 : 0]);
    const cabinets = (geometry: THREE.InstancedBufferGeometry, map: THREE.Texture, which: number[], patch = [0, 0, 1, 1]) => {
      const state = new THREE.InstancedBufferAttribute(new Float32Array(which.length * 4), 4);
      state.setUsage(THREE.DynamicDrawUsage);
      state.name = which.join();
      this.stateBuffers.push(state);
      const g = this.keep(geometry);
      g.setAttribute("iAt", new THREE.InstancedBufferAttribute(Float32Array.from(which.flatMap((i) => [this.at[i * 2], this.at[i * 2 + 1]])), 2));
      g.setAttribute("iShare", new THREE.InstancedBufferAttribute(Float32Array.from(which.flatMap((i) => share[i])), 4));
      g.setAttribute("iState", state);
      g.instanceCount = which.length;
      for (const mirror of [-1, 1]) {
        const material = this.keep(new THREE.ShaderMaterial({
          vertexShader: CABINET_VERT, fragmentShader: CABINET_FRAG, side: THREE.DoubleSide,
          uniforms: { ...this.shared, map: { value: map }, uMirror: { value: mirror }, uPatch: { value: new THREE.Vector4(...patch) } },
        }));
        const mesh = new THREE.Mesh(g, material);
        mesh.frustumCulled = false;
        // reflections, floor, light on the floor, then the cabinets themselves
        mesh.renderOrder = mirror < 0 ? 0 : 3;
        this.scene.add(mesh);
      }
    };
    const every = services.map((_, i) => i);
    cabinets(doorGeometry("l"), doorL, every.filter((i) => i % 2 === 0), [0.03, 0.838, 0.17, 0.03]);
    if (services.length > 1) cabinets(doorGeometry("r"), doorR, every.filter((i) => i % 2 === 1), [0.27, 0.905, 0.3, 0.055]);
    cabinets(bodyGeometry(), steel, every);
    cabinets(shelfGeometry(), drives, every);

    const reach = Math.max(7, this.radius() + 5);
    const floor = new THREE.Mesh(
      this.keep(new THREE.PlaneGeometry(reach * 2.6, reach * 2.6).rotateX(-Math.PI / 2)),
      this.keep(new THREE.ShaderMaterial({ vertexShader: FLOOR_VERT, fragmentShader: FLOOR_FRAG, transparent: true, uniforms: { ...this.shared, map: { value: tiles }, uReach: { value: reach } } })),
    );
    floor.renderOrder = 1;
    this.scene.add(floor);

    const spill = this.keep(new THREE.InstancedBufferGeometry());
    const plane = new THREE.PlaneGeometry(2.7, 2.7).rotateX(-Math.PI / 2);
    spill.index = plane.index;
    spill.setAttribute("position", plane.getAttribute("position"));
    spill.setAttribute("iAt", new THREE.InstancedBufferAttribute(this.at, 2));
    spill.setAttribute("iShare", new THREE.InstancedBufferAttribute(Float32Array.from(share.flat()), 4));
    const state = new THREE.InstancedBufferAttribute(this.states, 4);
    state.name = every.join();
    this.stateBuffers.push(state);
    spill.setAttribute("iState", state);
    spill.instanceCount = services.length;
    const light = new THREE.Mesh(spill, this.keep(new THREE.ShaderMaterial({
      vertexShader: SPILL_VERT, fragmentShader: SPILL_FRAG, uniforms: this.shared, transparent: true, depthWrite: false,
      blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
    })));
    light.frustumCulled = false;
    light.renderOrder = 2;
    this.scene.add(light);

    if (calls.length > 0) {
      const material = this.keep(new THREE.ShaderMaterial({
        vertexShader: CABLE_VERT, fragmentShader: CABLE_FRAG,
        uniforms: { ...this.shared, uCalls: { value: 0 }, uPicked: { value: -1 } },
      }));
      const cables = new THREE.Mesh(this.keep(cableGeometry(this.model)), material);
      this.calls = material;
      cables.frustumCulled = false;
      cables.renderOrder = 4;
      this.scene.add(cables);
    }
  }

  private radius() {
    return Math.max(...this.model.services.map((s) => Math.hypot(s.x, s.z)));
  }

  // ------------------------------------------------------------------ the page talks to the scene

  set(state: RoomState) {
    const fresh = state.picked !== this.want.picked || state.view !== this.want.view;
    this.want = state;
    if (fresh) Object.assign(this.drag, { az: 0, el: 0, zoom: 1, vaz: 0 });
    this.wake();
  }

  resize(width: number, height: number, covered: number) {
    if (width < 2 || height < 2) return;
    this.width = width;
    this.height = height;
    this.covered = covered / height;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.setViewOffset(width, height, 0, covered / 2, width, height);
    this.fit = this.distanceFor(0.5, 0.3);
    this.wake();
  }

  setSeen(seen: boolean) {
    this.seen = seen;
    if (seen) this.wake();
  }

  dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.raf);
    const c = this.canvas;
    c.removeEventListener("webglcontextlost", this.lost);
    c.removeEventListener("pointerdown", this.onDown);
    c.removeEventListener("pointermove", this.onMove);
    c.removeEventListener("pointerup", this.onUp);
    c.removeEventListener("pointercancel", this.onUp);
    c.removeEventListener("pointerleave", this.onLeave);
    c.removeEventListener("wheel", this.onWheel);
    for (const thing of this.owned) thing.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  private readonly lost = (e: Event) => {
    e.preventDefault();
    cancelAnimationFrame(this.raf);
    if (!this.disposed) this.events.onLost();
  };

  // ------------------------------------------------------------------ camera

  /** The distance from which every cabinet, with its cables and label, is in the picture. */
  private distanceFor(az: number, el: number): number {
    const forward = new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el));
    const right = new THREE.Vector3(Math.cos(az), 0, -Math.sin(az));
    const up = new THREE.Vector3().crossVectors(forward, right);
    const tan = Math.tan((FOV * Math.PI) / 360) * 0.9;
    const tanY = tan * (1 - this.covered), tanX = tan * (this.width / this.height) * 0.97;
    let dist = 5.2;
    const p = new THREE.Vector3();
    for (const s of this.model.services) {
      for (const x of [-0.45, 0.45]) for (const z of [B, F + 0.1]) for (const y of [-0.1, H + 0.6]) {
        p.set(s.x + x, y - 1.15, s.z + z);
        const depth = p.dot(forward);
        dist = Math.max(dist, depth + Math.abs(p.dot(right)) / tanX, depth + Math.abs(p.dot(up)) / tanY);
      }
    }
    return dist;
  }

  private target(): Pose {
    const { picked, view } = this.want;
    const narrow = clamp01((1.25 - this.width / this.height) / 0.6);
    if (picked !== null) {
      const s = this.model.services[picked];
      // the whole cabinet and its label have to fit between the buttons at the top and the console
      const buttons = 62;
      const scale = (this.height * (1 - this.covered) - buttons) / (H + 0.5); // pixels per metre
      return {
        // stand to the right of the open door, with the cabinet left of the middle where there is room beside it
        az: 0.42,
        el: 0.12,
        dist: this.height / (2 * Math.tan((FOV * Math.PI) / 360) * scale) + 0.4,
        x: s.x + 0.28 * (1 - narrow),
        y: (H + 0.3) / 2 + buttons / 2 / scale,
        z: s.z,
      };
    }
    if (view === "above") return { az: 0.0, el: 1.30, dist: Math.max(this.distanceFor(0, 1.30), 8), x: 0, y: 1.15, z: 0 };
    return { az: 0.5, el: 0.3, dist: this.fit, x: 0, y: 1.15, z: 0 };
  }

  // ------------------------------------------------------------------ pointer

  private where(e: PointerEvent | WheelEvent) {
    const r = this.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  /** The nearest cabinet under a point of the canvas. */
  private hit(x: number, y: number): number | null {
    const ndc = new THREE.Vector3((x / this.width) * 2 - 1, 1 - (y / this.height) * 2, 0.5).unproject(this.camera);
    const o = this.camera.position, d = ndc.sub(o).normalize();
    let best: number | null = null, near = Infinity;
    this.model.services.forEach((s, i) => {
      let t0 = 0, t1 = Infinity;
      for (const [from, dir, lo, hi] of [[o.x, d.x, s.x + L, s.x + R], [o.y, d.y, 0, H + 0.05], [o.z, d.z, s.z + B, s.z + F]]) {
        const a = (lo - from) / dir, b = (hi - from) / dir;
        t0 = Math.max(t0, Math.min(a, b));
        t1 = Math.min(t1, Math.max(a, b));
      }
      if (t0 <= t1 && t0 < near) {
        near = t0;
        best = i;
      }
    });
    return best;
  }

  private readonly onDown = (e: PointerEvent) => {
    if (e.button !== 0) return;
    const p = this.where(e), d = this.drag;
    d.touches.set(e.pointerId, p);
    if (d.touches.size === 2) d.pinch = this.span();
    Object.assign(d, { down: true, moved: 0, x: p.x, y: p.y, id: e.pointerId, vaz: 0 });
  };

  private span() {
    const [a, b] = [...this.drag.touches.values()];
    return Math.hypot(a.x - b.x, a.y - b.y);
  }

  private readonly onMove = (e: PointerEvent) => {
    const p = this.where(e), d = this.drag;
    if (d.touches.has(e.pointerId)) d.touches.set(e.pointerId, p);
    if (d.touches.size === 2) {
      const span = this.span();
      this.zoom(d.pinch / span);
      d.pinch = span;
      d.moved = 99;
    } else if (d.down && e.pointerId === d.id) {
      const dx = p.x - d.x, dy = p.y - d.y;
      d.moved += Math.abs(dx) + Math.abs(dy);
      if (d.moved > 6) {
        if (!this.canvas.hasPointerCapture(e.pointerId)) this.canvas.setPointerCapture(e.pointerId);
        d.az -= dx * 0.0065;
        d.vaz = -dx * 0.0065;
        d.el = Math.min(1.1, Math.max(-0.28, d.el + dy * 0.005));
        this.canvas.style.cursor = "grabbing";
      }
      d.x = p.x;
      d.y = p.y;
      this.wake();
      if (d.moved > 6) return;
    }
    if (e.pointerType === "touch") return;
    this.look.tx = (p.x / this.width) * 2 - 1;
    this.look.ty = (p.y / this.height) * 2 - 1;
    const over = this.hit(p.x, p.y);
    this.canvas.style.cursor = over === null ? "grab" : "pointer";
    if (over !== this.want.pointed) this.events.onPoint(over);
    this.wake();
  };

  private readonly onUp = (e: PointerEvent) => {
    const d = this.drag;
    d.touches.delete(e.pointerId);
    if (!d.down || e.pointerId !== d.id) return;
    d.down = false;
    this.canvas.style.cursor = "grab";
    if (d.moved <= 6 && e.type === "pointerup") {
      const p = this.where(e);
      this.events.onPick(this.hit(p.x, p.y));
    }
  };

  private readonly onLeave = () => {
    this.look.tx = this.look.ty = 0;
    if (this.want.pointed !== null) this.events.onPoint(null);
    this.wake();
  };

  /** The wheel scrolls the page. Pinching on a trackpad, which arrives as ctrl and wheel, zooms. */
  private readonly onWheel = (e: WheelEvent) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    this.zoom(Math.exp(e.deltaY * 0.01));
  };

  private zoom(by: number) {
    this.drag.zoom = Math.min(1.7, Math.max(0.35, this.drag.zoom * by));
    this.wake();
  }

  // ------------------------------------------------------------------ frames

  private wake() {
    if (this.raf || !this.seen || this.disposed) return;
    this.last = performance.now();
    this.raf = requestAnimationFrame(this.tick);
  }

  private readonly tick = (now: number) => {
    const raw = (now - this.last) / 1000;
    this.last = now;
    const dt = Math.min(0.1, Math.max(0.001, raw));
    this.governor(raw);
    const busy = this.step(dt);
    this.draw();
    this.raf = this.seen && (busy || this.want.moving) ? requestAnimationFrame(this.tick) : 0;
  };

  /** Lowers the resolution on machines that cannot keep up. */
  private governor(raw: number) {
    this.slow = raw > 0.024 && raw < 0.25 ? this.slow + 1 : Math.max(0, this.slow - 0.5);
    if (this.slow < 45 || this.dpr <= 1) return;
    this.slow = 0;
    this.dpr = Math.max(1, this.dpr - 0.375);
    this.renderer.setPixelRatio(this.dpr);
    this.renderer.setSize(this.width, this.height, false);
  }

  /** Moves everything a little closer to where it should be. Returns false once all of it is there. */
  private step(dt: number): boolean {
    const { want, drag: d } = this;
    let rest = 0;
    if (want.moving) {
      this.time += dt;
      if (!d.down && want.picked === null) this.sway += dt;
    }
    const stage = damp(this.stage, want.stage, 3.4, dt);
    rest += Math.abs(want.stage - stage);
    this.stage = Math.abs(want.stage - stage) < 0.002 ? want.stage : stage;

    const open = want.pointed ?? want.picked;
    this.bodies.forEach((b, i) => {
      const door = i === open || i === want.picked ? 1 : 0;
      // the door swings on a spring: it goes a little too far and comes back
      const steps = Math.ceil(dt / 0.016);
      for (let k = 0; k < steps; k++) {
        const h = dt / steps;
        b.speed += ((door - b.door) * 62 - b.speed * 10.5) * h;
        b.door = Math.max(0, b.door + b.speed * h);
      }
      b.lift = damp(b.lift, i === want.pointed ? 0.06 : 0, 9, dt);
      b.picked = damp(b.picked, i === want.picked || i === want.pointed ? 1 : 0, 9, dt);
      b.dim = damp(b.dim, open !== null && i !== open && i !== want.picked ? 0.62 : 0, 6, dt);
      rest += Math.abs(door - b.door) + Math.abs(b.speed) * 0.1;
      this.states.set([b.door, b.lift, b.picked, b.dim], i * 4);
    });

    if (!d.down) {
      d.az += d.vaz;
      d.vaz *= Math.exp(-5 * dt);
      rest += Math.abs(d.vaz) * 20;
    }
    this.look.x = damp(this.look.x, this.look.tx, 4, dt);
    this.look.y = damp(this.look.y, this.look.ty, 4, dt);
    rest += Math.abs(this.look.x - this.look.tx) + Math.abs(this.look.y - this.look.ty);
    const goal = this.target();
    for (const k of POSE_KEYS) {
      this.pose[k] = damp(this.pose[k], goal[k], 3.6, dt);
      rest += Math.abs(goal[k] - this.pose[k]);
    }
    return rest > 0.004;
  }

  private draw() {
    const { pose: p, drag: d, camera, shared } = this;
    const az = p.az + d.az + Math.sin(this.sway * 0.22) * 0.13 + this.look.x * 0.05;
    const el = Math.min(1.45, Math.max(0.03, p.el + d.el + this.look.y * 0.03));
    const dist = p.dist * d.zoom;
    camera.position.set(p.x + Math.sin(az) * Math.cos(el) * dist, p.y + Math.sin(el) * dist, p.z + Math.cos(az) * Math.cos(el) * dist);
    camera.lookAt(p.x, p.y, p.z);
    camera.updateMatrixWorld();

    const s = this.stage;
    shared.uTime.value = this.time;
    (shared.uLit.value as THREE.Vector3).set(clamp01(s - 1), clamp01(s - 2), clamp01(s - 3));
    shared.uVerdict.value = clamp01(s - 4);
    const spread = this.radius();
    (shared.uFog.value as THREE.Vector2).set(dist + spread * 0.6, dist + spread * 2.4 + 6);
    if (this.calls) {
      this.calls.uniforms.uCalls.value = clamp01(s);
      this.calls.uniforms.uPicked.value = this.want.pointed ?? this.want.picked ?? -1;
    }
    for (const buffer of this.stateBuffers) {
      if (buffer.array !== this.states) buffer.name.split(",").forEach((i, k) => buffer.array.set(this.states.subarray(+i * 4, +i * 4 + 4), k * 4));
      buffer.needsUpdate = true;
    }
    this.renderer.render(this.scene, camera);

    const at = new THREE.Vector3();
    this.model.services.forEach((service, i) => {
      at.set(service.x, H + 0.13 + this.bodies[i].lift, service.z);
      const far = at.distanceTo(camera.position);
      at.project(camera);
      this.events.onLabel(i, (at.x * 0.5 + 0.5) * this.width, (0.5 - at.y * 0.5) * this.height, clamp01(1 - (far - dist + spread) / (spread * 2 + 0.01)));
    });
  }
}
