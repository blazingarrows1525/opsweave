import * as THREE from "three";
import { SIGNALS } from "@/lib/signals";
import { FINS } from "./fins";
import {
  BACK_FRAG, CEILING_FRAG, DOOR_FRAG, DRIVE_FRAG, DRIVE_VERT, DUST_FRAG, DUST_VERT, FIN_FRAG, FIN_VERT, FLOOR_FRAG,
  HALO_FRAG, METAL_FRAG, RACK, STRAND_FRAG, STRAND_VERT, SURFACE_VERT, WHITE_FRAG,
} from "./shaders";
import { clamp01, damp, mix, ramp, track, type Key } from "./track";

/** Where things stand in the hall, in metres down the aisle. */
export const PLACE = {
  racks: 48,
  failing: 25, // left-hand cabinet that has failed ("payment" in the demo incident)
  slow: 13, // right-hand cabinet that only looks slow ("checkout")
  wall: 31.7, // the wall of 360 results
  white: 33.2, // the white hall behind it
  whiteEnd: 72,
} as const;

const FAIL_S = PLACE.failing * RACK.pitch;
const FAIL_MID = FAIL_S + RACK.pitch / 2;
const SLOW_MID = (PLACE.slow + 0.5) * RACK.pitch;
const RACK_END = PLACE.racks * RACK.pitch;
const DRIVE = { w: 0.0325, h: 0.186, cols: 16, rows: 10, y: 1.178, red: 4 * 16 + 7 };
const RED_Y = DRIVE.y + (DRIVE.rows / 2 - 0.5 - 4) * DRIVE.h;

type Cam = "x" | "y" | "s" | "yaw" | "pitch" | "fov" | "shift";

/**
 * Camera route. `p` is scroll progress in chapters: 0 arrival, 1 symptom, 2 cause, 3 evidence,
 * 4 the gate, 5 results, 6 the white hall. Yaw is degrees to the left, `shift` raises the horizon.
 */
const WIDE: Key<Cam>[] = [
  { p: 0.0, x: 0.0, y: 1.47, s: -1.3, yaw: 0, pitch: 0, fov: 60, shift: 0.1 },
  { p: 0.45, x: 0.0, y: 1.47, s: 0.5, yaw: 0, pitch: 0, fov: 60, shift: 0.1 },
  { p: 1.0, x: -0.16, y: 1.5, s: 5.2, yaw: -20, pitch: 0, fov: 58, shift: 0.06 },
  { p: 1.45, x: -0.2, y: 1.48, s: 6.5, yaw: -38, pitch: -1, fov: 56, shift: 0.04 },
  { p: 2.0, x: 0.3, y: 1.42, s: 12.4, yaw: 24, pitch: -2, fov: 56, shift: 0.02 },
  { p: 2.4, x: 0.6, y: 1.36, s: 14.7, yaw: 66, pitch: -2, fov: 54, shift: 0 },
  { p: 2.85, x: 0.14, y: 1.32, s: 14.98, yaw: 72, pitch: -1, fov: 52, shift: 0 },
  { p: 3.2, x: 0.84, y: 1.36, s: 15.02, yaw: 90, pitch: 0, fov: 54, shift: 0 },
  { p: 3.85, x: 0.86, y: 1.37, s: 15.0, yaw: 90, pitch: 0, fov: 54, shift: 0 },
  { p: 4.2, x: 0.5, y: 1.32, s: 11.9, yaw: 17, pitch: -6, fov: 54, shift: 0.02 },
  { p: 4.75, x: 0.42, y: 1.34, s: 12.4, yaw: 14, pitch: -5, fov: 54, shift: 0.02 },
  { p: 5.25, x: 0.0, y: 1.5, s: 28.4, yaw: 0, pitch: 0, fov: 52, shift: 0 },
  { p: 5.85, x: 0.0, y: 1.5, s: 28.7, yaw: 0, pitch: 0, fov: 52, shift: 0 },
  { p: 6.25, x: 0.0, y: 1.55, s: 34.0, yaw: 0, pitch: 0, fov: 58, shift: 0.02 },
  { p: 7.0, x: 0.0, y: 1.55, s: 53.0, yaw: 0, pitch: 0, fov: 58, shift: 0.02 },
];

/** Portrait screens see a narrower slice, so the same places need their own framing. */
const TALL: Key<Cam>[] = [
  { p: 0.0, x: 0.0, y: 1.47, s: -1.3, yaw: 0, pitch: 0, fov: 66, shift: 0.02 },
  { p: 0.45, x: 0.0, y: 1.47, s: 0.6, yaw: 0, pitch: 0, fov: 66, shift: 0.02 },
  { p: 1.0, x: -0.5, y: 1.5, s: 5.6, yaw: -24, pitch: 0, fov: 66, shift: 0.1 },
  { p: 1.45, x: -0.55, y: 1.48, s: 6.8, yaw: -48, pitch: 0, fov: 66, shift: 0.12 },
  { p: 2.0, x: 0.45, y: 1.42, s: 12.6, yaw: 28, pitch: 0, fov: 64, shift: 0.1 },
  { p: 2.4, x: 0.72, y: 1.36, s: 14.95, yaw: 86, pitch: 0, fov: 64, shift: 0.12 },
  { p: 2.8, x: 0.34, y: 1.3, s: 15.0, yaw: 90, pitch: 0, fov: 60, shift: 0.14 },
  { p: 3.2, x: 0.88, y: 1.36, s: 15.0, yaw: 90, pitch: 0, fov: 64, shift: 0.0 },
  { p: 3.85, x: 0.88, y: 1.36, s: 15.0, yaw: 90, pitch: 0, fov: 64, shift: 0.0 },
  { p: 4.2, x: 0.5, y: 1.3, s: 11.9, yaw: 17, pitch: -4, fov: 64, shift: 0.16 },
  { p: 4.75, x: 0.42, y: 1.32, s: 12.4, yaw: 14, pitch: -4, fov: 64, shift: 0.16 },
  { p: 5.25, x: 0.0, y: 1.5, s: 28.3, yaw: 0, pitch: 0, fov: 62, shift: 0.1 },
  { p: 5.85, x: 0.0, y: 1.5, s: 28.6, yaw: 0, pitch: 0, fov: 62, shift: 0.1 },
  { p: 6.25, x: 0.0, y: 1.55, s: 34.0, yaw: 0, pitch: 0, fov: 66, shift: 0.02 },
  { p: 7.0, x: 0.0, y: 1.55, s: 53.0, yaw: 0, pitch: 0, fov: 66, shift: 0.02 },
];

const CHANNELS: Cam[] = ["x", "y", "s", "yaw", "pitch", "fov", "shift"];
const tracks = (keys: Key<Cam>[]) => Object.fromEntries(CHANNELS.map((c) => [c, track(keys, c)])) as Record<Cam, (p: number) => number>;
const wide = tracks(WIDE);
const tall = tracks(TALL);

/** `pan` slides the picture sideways, as a share of the width, to clear room for copy on the right. */
export interface Pose { x: number; y: number; s: number; yaw: number; pitch: number; fov: number; shift: number; pan: number }

export function poseAt(p: number, aspect: number): Pose {
  const t = clamp01((1.15 - aspect) / 0.45);
  const pose = Object.fromEntries(CHANNELS.map((c) => [c, mix(wide[c](p), tall[c](p), t)])) as unknown as Pose;
  const narrow = clamp01((1.6 - aspect) / 0.3) * 0.03;
  pose.pan = (1 - t) * (ramp(p, 2.35, 2.75) * (1 - ramp(p, 2.95, 3.15)) * narrow + ramp(p, 4.0, 4.3) * (1 - ramp(p, 4.85, 5.1)) * (0.055 + narrow));
  return pose;
}

export interface SceneOptions {
  /** `lite` lowers resolution and drops the small extras for phones and weak graphics chips. */
  quality: "high" | "lite";
  /** One entry per recorded test case, true when the first guess was right. */
  results: boolean[];
  onReady?: () => void;
  onLost?: () => void;
}

export interface Signals { metrics: boolean; logs: boolean; traces: boolean }

/** The visible window: size in px, focal length in px, how portrait it is (0 to 1), and how far down the hall the camera is. */
export interface View { w: number; h: number; f: number; tall: number; s: number }

export interface Placement { x: number; y: number; s: number; yaw: number; pitch?: number; opacity: number }

/** A DOM element that stands in the hall. `place` returns null while it should not be shown. */
export interface Anchor {
  el: HTMLElement;
  /** Width in metres. The element keeps its CSS size, so text stays real text at any distance. */
  width: number | ((v: View) => number);
  place: (p: number, time: number, v: View) => Placement | null;
}

/** One layer of anchored elements: a fixed root with perspective and a child that follows the camera. */
export interface Space { root: HTMLElement; cam: HTMLElement; anchors: Set<Anchor> }

type Uniforms = Record<string, THREE.IUniform>;

/** A four-cornered surface. Corners run bottom-left, bottom-right, top-right, top-left. */
function quad(c: [number, number, number][], uv: [number, number, number, number]): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  const [u0, v0, u1, v1] = uv;
  g.setAttribute("position", new THREE.Float32BufferAttribute(c.flat(), 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute([u0, v0, u1, v0, u1, v1, u0, v1], 2));
  g.setIndex([0, 1, 2, 0, 2, 3]);
  g.computeVertexNormals();
  return g;
}

export class HallScene {
  readonly camera = new THREE.PerspectiveCamera(60, 1, 0.03, 90);
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private readonly dark = new THREE.Group();
  private readonly white = new THREE.Group();
  private readonly owned: { dispose(): void }[] = [];
  private readonly shared: Uniforms;
  private readonly loader = new THREE.TextureLoader();
  private readonly whiteOn = { value: 0 };
  private readonly pixel = { value: 0.001 };
  private readonly background = new THREE.Color(0x05070d);
  private door!: THREE.Group;
  private cabinet!: THREE.Mesh<THREE.InstancedBufferGeometry, THREE.ShaderMaterial>;
  private wall!: THREE.Mesh<THREE.InstancedBufferGeometry, THREE.ShaderMaterial>;
  private strands!: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>;
  private failingDoor!: THREE.ShaderMaterial;
  private halo!: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>;
  private slowDoor!: THREE.ShaderMaterial;
  private back!: THREE.Mesh;
  private dust?: THREE.Points<THREE.BufferGeometry, THREE.ShaderMaterial>;
  private readonly spaces = new Set<Space>();
  private readonly watchers = new Set<(p: number) => void>();
  private readonly sizes = new Map<HTMLElement, number>();
  private readonly view: View = { w: 1, h: 1, f: 1, tall: 0, s: 0 };

  private width = 1;
  private height = 1;
  private target = 0;
  private p = 0;
  private time = 0;
  private last = 0;
  private raf = 0;
  private running = false;
  private disposed = false;
  private paused = false;
  private healthy = false;
  private calm = 0;
  private pointer = { x: 0, y: 0, sx: 0, sy: 0, active: 0, inside: false };
  private gains = { metrics: 1, logs: 1, traces: 1 };
  private signals: Signals = { metrics: true, logs: true, traces: true };
  private hover = -1;
  private slow = 0;
  private dpr = 1;
  /** Reported to the page so it can show which test case is under the pointer. */
  onHoverCase?: (index: number, x: number, y: number) => void;

  constructor(private readonly canvas: HTMLCanvasElement, private readonly options: SceneOptions) {
    const high = options.quality === "high";
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: high, alpha: false, powerPreference: "high-performance", stencil: false });
    this.renderer.setClearColor(this.background, 1);
    this.dpr = Math.min(window.devicePixelRatio || 1, high ? 1.75 : 1.25);
    this.renderer.setPixelRatio(this.dpr);
    canvas.addEventListener("webglcontextlost", this.lost);

    const color = (hex: string) => new THREE.Color(hex);
    this.shared = {
      uTime: { value: 0 },
      uFront: { value: 80 },
      uPanic: { value: 0 },
      uAlarm: { value: new THREE.Vector4(-0.82, RED_Y, -FAIL_MID, 0) },
      uAmber: { value: new THREE.Vector4(0.78, 1.25, -SLOW_MID, 0) },
      uStrandGain: { value: new THREE.Vector3(1, 1, 1) },
      uStrandColor: { value: SIGNALS.map((s) => color(s.color)) },
      uStrandEnd: { value: new THREE.Vector2(FAIL_MID - 1.35, FAIL_MID) },
      uDaylight: { value: 0 },
      uDayS: { value: PLACE.wall },
      uFogColor: { value: new THREE.Color(0x03050c) },
      uFogDensity: { value: 0.03 },
      uExposure: { value: 1 },
    };
    this.scene.add(this.dark, this.white);
    this.white.visible = false;

    this.buildDark();
    this.buildStrands();
    this.buildWall();
    this.buildWhite();
  }

  // ------------------------------------------------------------------ building

  private keep<T extends { dispose(): void }>(thing: T): T {
    this.owned.push(thing);
    return thing;
  }

  private texture(name: string, repeat = false, onLoad?: () => void): THREE.Texture {
    const t = this.keep(this.loader.load(`/hall/${name}.webp`, onLoad, undefined, onLoad));
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = Math.min(this.renderer.capabilities.getMaxAnisotropy(), this.options.quality === "high" ? 12 : 4);
    if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
    return t;
  }

  private material(fragmentShader: string, uniforms: Uniforms, extra: Partial<THREE.ShaderMaterialParameters> = {}, vertexShader = SURFACE_VERT) {
    return this.keep(new THREE.ShaderMaterial({ vertexShader, fragmentShader, uniforms: { ...this.shared, ...uniforms }, ...extra }));
  }

  private add(group: THREE.Object3D, geometry: THREE.BufferGeometry, material: THREE.Material): THREE.Mesh {
    const mesh = new THREE.Mesh(this.keep(geometry), material);
    mesh.frustumCulled = false;
    group.add(mesh);
    return mesh;
  }

  private buildDark() {
    let waiting = 6;
    const done = () => { if (--waiting === 0 && !this.disposed) this.options.onReady?.(); };
    const { pitch, height: H, halfAisle: A, ceiling } = RACK;
    const doorL = this.texture("door-l", true, done);
    const doorR = this.texture("door-r", true, done);
    const red = new THREE.Color(1, 0.085, 0.035), amber = new THREE.Color(1, 0.44, 0.07);
    // a clean piece of perforated metal in each photograph, used behind the raised fins
    const skin = {
      l: { map: { value: doorL }, uLedColumn: { value: 0.592 }, uPatch: { value: new THREE.Vector4(0.03, 0.838, 0.17, 0.03) } },
      r: { map: { value: doorR }, uLedColumn: { value: 0.655 }, uPatch: { value: new THREE.Vector4(0.27, 0.905, 0.3, 0.055) } },
    };
    const doors = (k: "l" | "r", color = red) => this.material(DOOR_FRAG, { ...skin[k], uGlow: { value: 0 }, uGlowColor: { value: color } });
    const left = doors("l");
    const right = doors("r");
    const leftRun = (from: number, to: number) => quad([[-A, 0, -from * pitch], [-A, 0, -to * pitch], [-A, H, -to * pitch], [-A, H, -from * pitch]], [from, 0, to, 1]);
    const rightRun = (from: number, to: number) => quad([[A, 0, -to * pitch], [A, 0, -from * pitch], [A, H, -from * pitch], [A, H, -to * pitch]], [to, 0, from, 1]);
    this.add(this.dark, leftRun(0, PLACE.failing), left);
    this.add(this.dark, leftRun(PLACE.failing + 1, PLACE.racks), left);
    this.add(this.dark, rightRun(0, PLACE.slow), right);
    this.add(this.dark, rightRun(PLACE.slow + 1, PLACE.racks), right);
    this.slowDoor = doors("r", amber);
    this.add(this.dark, rightRun(PLACE.slow, PLACE.slow + 1), this.slowDoor);

    const all = Array.from({ length: PLACE.racks }, (_, i) => i);
    this.dark.add(this.fins("l", skin.l.map, all.filter((i) => i !== PLACE.failing)), this.fins("r", skin.r.map, all));

    // floor and ceiling run on past the racks to the results wall
    const floor = this.material(FLOOR_FRAG, { map: { value: this.texture("floor", true, done) } });
    const tile = 1.869, far = PLACE.wall + 0.3;
    this.add(this.dark, quad([[-A * 5, 0, 4], [A * 5, 0, 4], [A * 5, 0, -far], [-A * 5, 0, -far]], [(-A * 5 + 0.945) / 1.882, -4 / tile, (A * 5 + 0.945) / 1.882, far / tile]), floor);
    const roof = this.texture("ceiling", true, done);
    roof.wrapS = THREE.MirroredRepeatWrapping;
    const bay = (s: number) => -(s - RACK.lampStart) / RACK.lampPitch;
    this.add(this.dark, quad([[-6.9, ceiling, -far], [6.9, ceiling, -far], [6.9, ceiling, 4], [-6.9, ceiling, 4]], [-1, bay(far), 2, bay(-4)]), this.material(CEILING_FRAG, { map: { value: roof } }));

    // the two cabinet sides that frame the first view
    const endL = this.texture("end-l", false, done);
    const endR = this.texture("end-r", false, done);
    endL.wrapS = endR.wrapS = THREE.MirroredRepeatWrapping;
    const plain = { uLedColumn: { value: -1 }, uGlow: { value: 0 }, uGlowColor: { value: red }, uPatch: { value: new THREE.Vector4(0, 0, 1, 1) } };
    // plain painted steel, so the lower part of the photograph is stretched over the whole height
    this.add(this.dark, quad([[-3.9, 0, 0], [-A, 0, 0], [-A, H, 0], [-3.9, H, 0]], [1 - (3.9 - A) / 0.49, 0, 1, 0.985]), this.material(DOOR_FRAG, { map: { value: endL }, ...plain }));
    this.add(this.dark, quad([[A, 0, 0], [3.9, 0, 0], [3.9, H, 0], [A, H, 0]], [0, 0, (3.9 - A) / 0.44, 0.97]), this.material(DOOR_FRAG, { map: { value: endR }, ...plain }));

    // the failing cabinet: a real opening, a shelf of drives, and a door on hinges
    const metal = this.material(METAL_FRAG, { uColor: { value: new THREE.Color(0x14161b) } }, { side: THREE.DoubleSide });
    const x0 = -A - 0.13, z0 = -FAIL_S, z1 = -FAIL_S - pitch, y0 = 0.222, y1 = H - 0.012;
    const g = this.dark;
    this.add(g, quad([[-A, 0, z0], [-A, 0, z1], [-A, y0, z1], [-A, y0, z0]], [PLACE.failing, 0, PLACE.failing + 1, y0 / H]), left);
    this.add(g, quad([[-A, y0, z0], [x0, y0, z0], [x0, y1, z0], [-A, y1, z0]], [0, 0, 1, 1]), metal);
    this.add(g, quad([[x0, y0, z1], [-A, y0, z1], [-A, y1, z1], [x0, y1, z1]], [0, 0, 1, 1]), metal);
    this.add(g, quad([[-A, y0, z0], [-A, y0, z1], [x0, y0, z1], [x0, y0, z0]], [0, 0, 1, 1]), metal);
    this.add(g, quad([[x0, y1, z0], [x0, y1, z1], [-A, y1, z1], [-A, y1, z0]], [0, 0, 1, 1]), metal);
    this.add(g, quad([[x0 - 0.02, y0, z0], [x0 - 0.02, y0, z1], [x0 - 0.02, y1, z1], [x0 - 0.02, y1, z0]], [0, 0, 1, 1]), metal);

    this.failingDoor = doors("l");
    this.door = new THREE.Group();
    this.door.position.set(-A, 0, z1);
    const t = 0.022;
    this.add(this.door, quad([[0, y0, pitch], [0, y0, 0], [0, y1, 0], [0, y1, pitch]], [0, y0 / H, 1, y1 / H]), this.failingDoor);
    this.add(this.door, quad([[-t, y0, 0], [-t, y0, pitch], [-t, y1, pitch], [-t, y1, 0]], [0, 0, 1, 1]), metal);
    this.add(this.door, quad([[-t, y0, pitch], [0, y0, pitch], [0, y1, pitch], [-t, y1, pitch]], [0, 0, 1, 1]), metal);
    this.door.add(this.fins("l", skin.l.map, [0], true));
    this.dark.add(this.door);

    this.back = this.add(this.dark, quad([[-5, 0, -PLACE.wall - 0.2], [5, 0, -PLACE.wall - 0.2], [5, ceiling, -PLACE.wall - 0.2], [-5, ceiling, -PLACE.wall - 0.2]], [0, 0, 1, 1]), this.material(BACK_FRAG, {}));

    const drives = this.texture("drives");
    this.cabinet = this.drives(DRIVE.cols * DRIVE.rows, drives, new THREE.Vector2(DRIVE.cols, DRIVE.rows), new THREE.Vector2(DRIVE.w, DRIVE.h), 0.09);
    this.cabinet.material.uniforms.uRedCell.value = DRIVE.red;
    this.cabinet.material.uniforms.uVerdict.value = 1;
    this.cabinet.material.uniforms.uBuild.value = 2;
    this.cabinet.position.set(-A - 0.1, DRIVE.y, -FAIL_MID);
    this.cabinet.rotation.y = Math.PI / 2;
    this.dark.add(this.cabinet);

    this.halo = new THREE.Mesh(this.keep(new THREE.PlaneGeometry(1, 1)), this.material(HALO_FRAG, { uColor: { value: new THREE.Color(1, 0.09, 0.04) }, uStrength: { value: 0 } }, { transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
    this.halo.position.set(-A + 0.02, RED_Y, -FAIL_MID);
    this.halo.scale.setScalar(1.5);
    this.dark.add(this.halo);

    if (this.options.quality === "high") {
      const n = 160, at = new Float32Array(n * 3);
      for (let i = 0; i < n; i++) at.set([(Math.random() - 0.5) * 1.8, 0.2 + Math.random() * 2.5, -Math.random() * 5], i * 3);
      const g = this.keep(new THREE.BufferGeometry());
      g.setAttribute("position", new THREE.BufferAttribute(at, 3));
      this.dust = new THREE.Points(g, this.material(DUST_FRAG, { uPixel: this.pixel, uCam: { value: this.camera.position }, uStrength: { value: 0.3 } }, { transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }, DUST_VERT));
      this.dust.frustumCulled = false;
      this.dust.renderOrder = 6;
      this.dark.add(this.dust);
    }
  }

  /** Raised fins for a run of cabinets, or for the one door that swings open. */
  private fins(side: "l" | "r", map: THREE.IUniform, cabinets: number[], hinged = false) {
    const position: number[] = [], wall: number[] = [], index: number[] = [];
    const at = (x: number, y: number, h: number) => [(x / 640) * RACK.pitch, (1 - y / 2336) * RACK.height, h];
    for (const fin of FINS[side]) {
      const flat = fin.map(([x, y]) => new THREE.Vector2(x, y));
      const base = position.length / 3;
      for (const [x, y, h] of fin) { position.push(...at(x, y, h)); wall.push(0); }
      for (const t of THREE.ShapeUtils.triangulateShape(flat, [])) index.push(base + t[0], base + t[1], base + t[2]);
      fin.forEach(([x, y, h], i) => {
        const [x2, y2, h2] = fin[(i + 1) % fin.length];
        const b = position.length / 3;
        position.push(...at(x, y, h), ...at(x2, y2, h2), ...at(x2, y2, 0), ...at(x, y, 0));
        wall.push(1, 1, 1, 1);
        index.push(b, b + 1, b + 2, b, b + 2, b + 3);
      });
    }
    const g = this.keep(new THREE.InstancedBufferGeometry());
    g.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
    g.setAttribute("aSideWall", new THREE.Float32BufferAttribute(wall, 1));
    g.setAttribute("aCabinet", new THREE.InstancedBufferAttribute(Float32Array.from(cabinets), 1));
    g.setIndex(index);
    g.instanceCount = cabinets.length;
    const mesh = new THREE.Mesh(g, this.material(FIN_FRAG, { map, uSide: { value: side === "l" ? -1 : 1 }, uHinged: { value: hinged ? 1 : 0 } }, { side: THREE.DoubleSide }, FIN_VERT));
    mesh.frustumCulled = false;
    return mesh;
  }

  private drives(count: number, map: THREE.Texture, grid: THREE.Vector2, size: THREE.Vector2, depth: number) {
    const box = this.keep(new THREE.BoxGeometry(1, 1, depth));
    const g = this.keep(new THREE.InstancedBufferGeometry());
    g.index = box.index;
    for (const k of ["position", "normal", "uv"] as const) g.setAttribute(k, box.getAttribute(k));
    g.instanceCount = count;
    g.setAttribute("aCell", new THREE.InstancedBufferAttribute(Float32Array.from({ length: count }, (_, i) => i), 1));
    g.setAttribute("aRed", new THREE.InstancedBufferAttribute(new Float32Array(count), 1));
    const material = this.material(DRIVE_FRAG, {
      map: { value: map }, uGrid: { value: grid }, uSize: { value: size }, uCount: { value: count },
      uBuild: { value: 0 }, uBreak: { value: 0 }, uPointer: { value: new THREE.Vector3() }, uRedCell: { value: -1 },
      uHover: { value: -1 }, uLit: { value: 0 }, uVerdict: { value: 0 },
    }, {}, DRIVE_VERT);
    const mesh = new THREE.Mesh(g, material);
    mesh.frustumCulled = false;
    return mesh;
  }

  private buildStrands() {
    const steps = this.options.quality === "high" ? 460 : 260;
    const along: number[] = [], side: number[] = [], strand: number[] = [], index: number[] = [];
    for (let i = 0; i < 3; i++) {
      const base = along.length;
      for (let k = 0; k <= steps; k++) {
        along.push(k / steps, k / steps);
        side.push(-1, 1);
        strand.push(i, i);
        if (k < steps) { const a = base + k * 2; index.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
      }
    }
    const g = this.keep(new THREE.BufferGeometry());
    g.setAttribute("position", new THREE.Float32BufferAttribute(new Float32Array(along.length * 3), 3));
    g.setAttribute("aAlong", new THREE.Float32BufferAttribute(along, 1));
    g.setAttribute("aSide", new THREE.Float32BufferAttribute(side, 1));
    g.setAttribute("aStrand", new THREE.Float32BufferAttribute(strand, 1));
    g.setIndex(index);
    const m = this.material(STRAND_FRAG, {
      uStart: { value: -3.5 }, uTarget: { value: new THREE.Vector3(-RACK.halfAisle - 0.05, RED_Y, -FAIL_MID + 0.016) }, uPixel: this.pixel, uStrength: { value: 1 },
    }, { transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }, STRAND_VERT);
    this.strands = new THREE.Mesh(g, m);
    this.strands.frustumCulled = false;
    this.strands.renderOrder = 5;
    this.dark.add(this.strands);
  }

  private buildWall() {
    const n = this.options.results.length;
    this.wall = this.drives(n, this.cabinet.material.uniforms.map.value as THREE.Texture, new THREE.Vector2(60, 6), new THREE.Vector2(0.1, 0.52), 0.22);
    const red = this.wall.geometry.getAttribute("aRed") as THREE.InstancedBufferAttribute;
    this.options.results.forEach((ok, i) => red.setX(i, ok ? 0 : 1));
    red.needsUpdate = true;
    this.wall.position.set(0, 1.51, -PLACE.wall);
    this.wall.visible = false;
    this.scene.add(this.wall);
  }

  private buildWhite() {
    const { white: a, whiteEnd: b } = PLACE;
    const A = 1.12, H = 2.15, C = 3.15, pitch = 0.62;
    const span = { value: new THREE.Vector2(a, b) };
    const common = { uWhiteOn: this.whiteOn, uSpan: span };
    const door = this.texture("white-door", true);
    const doors = this.material(WHITE_FRAG, { map: { value: door }, uKind: { value: 0 }, ...common });
    const n = (b - a) / pitch;
    this.add(this.white, quad([[-A, 0, -a], [-A, 0, -b], [-A, H, -b], [-A, H, -a]], [0, 0, n, 1]), doors);
    this.add(this.white, quad([[A, 0, -b], [A, 0, -a], [A, H, -a], [A, H, -b]], [n, 0, 0, 1]), doors);
    const near = PLACE.wall + 0.3, W = 7.2; // everything white starts right behind the results wall
    const floor = this.texture("white-floor");
    this.add(this.white, quad([[-W, 0, -near], [W, 0, -near], [W, 0, -b], [-W, 0, -b]], [-W / 0.6, 0, W / 0.6, (b - near) / 0.6]), this.material(WHITE_FRAG, { map: { value: floor }, uKind: { value: 1 }, ...common }));
    const plaster = this.texture("white-ceiling");
    plaster.wrapS = plaster.wrapT = THREE.MirroredRepeatWrapping;
    this.add(this.white, quad([[-W, C, -b], [W, C, -b], [W, C, -near], [-W, C, -near]], [0, 0, 9, 24]), this.material(WHITE_FRAG, { map: { value: plaster }, uKind: { value: 2 }, ...common }));
    const plain = this.material(WHITE_FRAG, { map: { value: null }, uKind: { value: 3 }, ...common });
    this.add(this.white, quad([[-W, 0, -b], [W, 0, -b], [W, C, -b], [-W, C, -b]], [0, 0, 1, 1]), plain);
    // the partition you walk through: a wall on both sides of the aisle, open above the racks
    this.add(this.white, quad([[-W, 0, -a], [-A, 0, -a], [-A, H, -a], [-W, H, -a]], [0, 0, 1, 1]), plain);
    this.add(this.white, quad([[A, 0, -a], [W, 0, -a], [W, H, -a], [A, H, -a]], [0, 0, 1, 1]), plain);
    this.add(this.white, quad([[-W, H, -b], [-A, H, -b], [-A, H, -a], [-W, H, -a]], [0, 0, 1, 1]), plain);
    this.add(this.white, quad([[A, H, -b], [W, H, -b], [W, H, -a], [A, H, -a]], [0, 0, 1, 1]), plain);
    for (const x of [-W, W]) this.add(this.white, quad([[x, 0, x < 0 ? -near : -b], [x, 0, x < 0 ? -b : -near], [x, C, x < 0 ? -b : -near], [x, C, x < 0 ? -near : -b]], [0, 0, 1, 1]), plain);
    for (let s = a + 1; s < b; s += 5.4) {
      const beam = this.add(this.white, new THREE.BoxGeometry(W * 2, 0.26, 0.34), plain);
      beam.position.set(0, C - 0.13, -s);
    }
    // the lamps, and the yellow pipe that runs along this ceiling in the photograph
    const lamp = this.keep(new THREE.MeshBasicMaterial({ color: 0xffffff }));
    for (let s = a + 0.8; s < b; s += 1.9) {
      const tube = this.add(this.white, new THREE.BoxGeometry(0.14, 0.05, 1.2), lamp);
      tube.position.set(0, 2.72, -s);
    }
    const tube = new THREE.CylinderGeometry(0.035, 0.035, b - a, 20, 1, true);
    const n3 = tube.getAttribute("normal"), shade = new Float32Array(n3.count * 3), base = new THREE.Color();
    for (let i = 0; i < n3.count; i++) {
      // after the turn below, the cylinder's own z axis points down: light above, shadow underneath
      base.set(0xffcf1f).multiplyScalar(0.62 - 0.38 * n3.getZ(i)).toArray(shade, i * 3);
    }
    tube.setAttribute("color", new THREE.BufferAttribute(shade, 3));
    const pipe = this.add(this.white, tube, this.keep(new THREE.MeshBasicMaterial({ vertexColors: true })));
    pipe.rotation.x = Math.PI / 2;
    pipe.position.set(-0.62, 2.62, -(a + b) / 2);
    this.white.traverse((o) => { o.frustumCulled = false; });
  }

  // ------------------------------------------------------------------ page interface

  setProgress(p: number) { this.target = p; }
  jump(p: number) { this.target = this.p = p; }
  get progress() { return this.p; }

  /** The point of the story at which the camera walks past `s` metres inside the white hall. */
  progressAt(s: number): number {
    let a = 6, b = 7;
    for (let i = 0; i < 24; i++) {
      const m = (a + b) / 2;
      if (poseAt(m, this.width / this.height).s < s) a = m; else b = m;
    }
    return a;
  }

  setSignals(s: Signals) { this.signals = s; }

  /** Shows the hall during a healthy hour: no alarm, no red drive. */
  setHealthy(healthy: boolean) { this.healthy = healthy; }

  setPointer(clientX: number, clientY: number, inside = true) {
    this.pointer.x = (clientX / this.width) * 2 - 1;
    this.pointer.y = 1 - (clientY / this.height) * 2;
    this.pointer.inside = inside;
  }

  addSpace(space: Space) {
    this.spaces.add(space);
    return () => { this.spaces.delete(space); };
  }

  /** Called after every drawn frame with the smoothed progress. */
  onFrame(watch: (p: number) => void) {
    this.watchers.add(watch);
    watch(this.p);
    return () => { this.watchers.delete(watch); };
  }

  /** Stops everything that moves on its own. Scrolling still moves the camera. */
  setPaused(paused: boolean) { this.paused = paused; }

  resize(width: number, height: number) {
    this.width = Math.max(1, width);
    this.height = Math.max(1, height);
    this.renderer.setSize(this.width, this.height, false);
    this.camera.aspect = this.width / this.height;
    this.sizes.clear();
    const grid = this.wall.material.uniforms.uGrid.value as THREE.Vector2;
    const size = this.wall.material.uniforms.uSize.value as THREE.Vector2;
    const aspect = this.camera.aspect; // always 360 drives, laid out so the wall reaches both edges of the screen
    if (aspect < 0.62) { grid.set(30, 12); size.set(0.066, 0.29); }
    else if (aspect < 0.9) { grid.set(40, 9); size.set(0.086, 0.385); }
    else { grid.set(60, 6); size.set(0.1, 0.52); }
  }

  start() {
    if (this.running || this.disposed) return;
    this.running = true;
    this.last = performance.now();
    this.raf = requestAnimationFrame(this.tick);
  }

  stop() {
    this.running = false;
    cancelAnimationFrame(this.raf);
  }

  /** Draw one frame at a fixed progress, for posters and reduced motion. */
  still(p: number, time = 2.6) {
    this.jump(p);
    this.time = time;
    this.frame(0);
  }

  async warmUp() {
    this.white.visible = this.wall.visible = true;
    await this.renderer.compileAsync(this.scene, this.camera).catch(() => undefined);
  }

  dispose() {
    this.disposed = true;
    this.stop();
    this.canvas.removeEventListener("webglcontextlost", this.lost);
    for (const o of this.owned) o.dispose();
    this.renderer.dispose();
  }

  private lost = (e: Event) => {
    e.preventDefault();
    this.stop();
    this.options.onLost?.();
  };

  // ------------------------------------------------------------------ every frame

  private tick = (now: number) => {
    if (!this.running) return;
    this.raf = requestAnimationFrame(this.tick);
    const raw = (now - this.last) / 1000;
    this.last = now;
    this.govern(raw);
    // every smoothing step is exponential, so long frames are safe: a slow machine catches up in the same time
    this.frame(Math.min(raw, 0.25));
  };

  /** If frames stay slow, trade resolution for smoothness instead of removing the scene. */
  private govern(raw: number) {
    if (raw > 0.25) return;
    this.slow = damp(this.slow, raw > 1 / 42 ? 1 : 0, 1.2, raw);
    if (this.slow > 0.75 && this.dpr > 0.8) {
      this.dpr = Math.max(0.8, this.dpr * 0.82);
      this.renderer.setPixelRatio(this.dpr);
      this.renderer.setSize(this.width, this.height, false);
      this.slow = 0;
    }
  }

  private frame(dt: number) {
    if (!this.paused) this.time += dt;
    if (dt > 0) this.p = Math.abs(this.target - this.p) < 1e-4 ? this.target : damp(this.p, this.target, 5.2, dt);
    const p = this.p, u = this.shared, time = this.time;
    const pt = this.pointer;
    if (dt > 0) {
      pt.sx = damp(pt.sx, pt.x, 4, dt);
      pt.sy = damp(pt.sy, pt.y, 4, dt);
      pt.active = damp(pt.active, pt.inside && !this.paused ? 1 : 0, 4, dt);
    }

    // --- light
    u.uTime.value = time;
    u.uExposure.value = mix(0.5, 1, ramp(p, 0.1, 0.6));
    u.uFront.value = p < 0.7 ? 80 : mix(38, -7, ramp(p, 0.7, 1.45));
    u.uPanic.value = ramp(p, 0.68, 0.8) * (1 - ramp(p, 1.5, 1.6));
    const flicker = 0.88 + 0.12 * Math.sin(time * 7.3) * Math.sin(time * 3.1);
    const open = ramp(p, 2.3, 2.62);
    this.calm = damp(this.calm, this.healthy ? 1 : 0, 5, Math.max(dt, 1e-3));
    const alarm = ramp(p, 1.15, 1.7) * (1 - 0.75 * ramp(p, 4.95, 5.3)) * (1 - this.calm);
    for (const k of ["metrics", "logs", "traces"] as const) this.gains[k] = damp(this.gains[k], this.signals[k] ? 1 : 0.02, 6, Math.max(dt, 1e-3));
    const heard = clamp01((this.gains.metrics + this.gains.logs + this.gains.traces) / 3);
    (u.uAlarm.value as THREE.Vector4).w = alarm * mix(0.55, 1.05, open) * flicker * mix(0.35, 1, heard);
    const amber = ramp(p, 0.66, 1.05) * (1 - 0.85 * ramp(p, 1.75, 2.1)) * (1 + 0.12 * Math.sin(time * 2.2));
    (u.uAmber.value as THREE.Vector4).w = amber * 0.42;
    this.slowDoor.uniforms.uGlow.value = amber * 1.5;
    const strandsIn = 1 - ramp(p, 4.9, 5.2);
    (u.uStrandGain.value as THREE.Vector3).set(this.gains.metrics, this.gains.logs, this.gains.traces).multiplyScalar(mix(0.75, 1.15, ramp(p, 1.2, 1.9)) * strandsIn);
    u.uDaylight.value = ramp(p, 5.8, 6.1) * 2.6;
    const white = ramp(p, 5.95, 6.2);
    (u.uFogColor.value as THREE.Color).setRGB(mix(0.0012, 0.75, white), mix(0.0022, 0.77, white), mix(0.006, 0.8, white));
    u.uFogDensity.value = mix(0.022, 0.045, ramp(p, 0.8, 1.6));
    this.background.setRGB(mix(0.0012, 0.86, white), mix(0.0022, 0.87, white), mix(0.006, 0.89, white));
    this.renderer.setClearColor(this.background, 1);
    this.whiteOn.value = ramp(p, 5.85, 6.45);
    this.back.visible = p < 4.9;
    if (this.dust) this.dust.visible = p < 5.8;
    this.dark.visible = p < 6.3;
    this.white.visible = p > 5.6;

    // --- the failing cabinet
    this.door.rotation.y = -THREE.MathUtils.degToRad(118) * open;
    this.failingDoor.uniforms.uGlow.value = alarm * (1 - 0.4 * open) * flicker * 2.2;
    this.cabinet.visible = p > 1.9 && p < 5.2;
    this.cabinet.material.uniforms.uLit.value = ramp(p, 2.2, 2.45) * mix(0.5, 1, heard);
    this.cabinet.material.uniforms.uVerdict.value = 1 - this.calm;
    this.halo.material.uniforms.uStrength.value = alarm * mix(0.35, 0.5, open) * flicker * mix(0.3, 1, heard);

    // --- the results wall
    const w = this.wall.material.uniforms;
    this.wall.visible = p > 4.6 && p < 6.5;
    w.uBuild.value = ramp(p, 4.95, 5.4) * 1.05;
    w.uLit.value = ramp(p, 5.0, 5.35);
    w.uVerdict.value = ramp(p, 5.42, 5.5);
    w.uBreak.value = clamp01((p - 5.9) / 0.38);

    // --- camera
    const aspect = this.width / this.height;
    const pose = poseAt(p, aspect);
    const sway = 1 - ramp(p, 2.2, 2.5) * 0.65;
    this.camera.position.set(pose.x + pt.sx * 0.16 * sway * pt.active, pose.y + pt.sy * 0.07 * sway * pt.active, -pose.s);
    this.camera.rotation.set(THREE.MathUtils.degToRad(pose.pitch), THREE.MathUtils.degToRad(pose.yaw - pt.sx * 2.2 * pt.active), 0, "YXZ");
    this.camera.fov = pose.fov;
    this.camera.updateProjectionMatrix();
    this.camera.projectionMatrix.elements[9] = -pose.shift * 2; // raise the horizon without tilting the walls
    this.camera.projectionMatrix.elements[8] = pose.pan * 2;
    this.camera.projectionMatrixInverse.copy(this.camera.projectionMatrix).invert();
    this.camera.updateMatrixWorld(true);
    this.pixel.value = (2 * Math.tan(THREE.MathUtils.degToRad(pose.fov / 2))) / this.height;
    this.halo.quaternion.copy(this.camera.quaternion);

    this.pointAtWall(p);
    this.renderer.render(this.scene, this.camera);
    this.placeDom(p, pose);
    for (const watch of this.watchers) watch(p);
  }

  private readonly ray = new THREE.Raycaster();
  private readonly wallPlane = new THREE.Plane(new THREE.Vector3(0, 0, 1), PLACE.wall);
  private readonly hit = new THREE.Vector3();
  private readonly ndc = new THREE.Vector2();

  private pointAtWall(p: number) {
    const w = this.wall.material.uniforms;
    const live = p > 5.3 && p < 5.9 && this.pointer.inside;
    let found = -1;
    if (live) {
      this.ray.setFromCamera(this.ndc.set(this.pointer.x, this.pointer.y), this.camera);
      if (this.ray.ray.intersectPlane(this.wallPlane, this.hit)) {
        const grid = w.uGrid.value as THREE.Vector2, size = w.uSize.value as THREE.Vector2;
        const x = this.hit.x - this.wall.position.x, y = this.hit.y - this.wall.position.y;
        const col = Math.floor(x / size.x + grid.x / 2), row = grid.y - 1 - Math.floor(y / size.y + grid.y / 2);
        if (col >= 0 && col < grid.x && row >= 0 && row < grid.y) found = row * grid.x + col;
        (w.uPointer.value as THREE.Vector3).set(x, y, 1);
      }
    } else (w.uPointer.value as THREE.Vector3).z = 0;
    w.uHover.value = found;
    if (found !== this.hover) {
      this.hover = found;
      this.onHoverCase?.(found, this.pointer.x, this.pointer.y);
    }
  }

  // ------------------------------------------------------------------ real DOM elements standing in the hall

  private readonly m = new THREE.Matrix4();
  private readonly e = new THREE.Euler();
  private readonly q = new THREE.Quaternion();
  private readonly v = new THREE.Vector3();
  private readonly k = new THREE.Vector3();

  private placeDom(p: number, pose: Pose) {
    const v = this.view;
    v.w = this.width;
    v.h = this.height;
    v.f = this.height / 2 / Math.tan(THREE.MathUtils.degToRad(pose.fov / 2));
    v.tall = clamp01((1.15 - v.w / v.h) / 0.45);
    v.s = pose.s;
    const r = (x: number) => (Math.abs(x) < 1e-10 ? 0 : x);
    const c = this.camera.matrixWorldInverse.elements;
    const follow = `translateZ(${v.f}px) matrix3d(${r(c[0])},${r(-c[1])},${r(c[2])},${r(c[3])},${r(c[4])},${r(-c[5])},${r(c[6])},${r(c[7])},${r(c[8])},${r(-c[9])},${r(c[10])},${r(c[11])},${r(c[12])},${r(-c[13])},${r(c[14])},${r(c[15])}) translate(${v.w / 2}px,${v.h / 2}px)`;
    for (const space of this.spaces) {
      let shown = false;
      for (const a of space.anchors) {
        const at = a.place(p, this.time, v);
        const el = a.el.style;
        if (!at || at.opacity <= 0.01) {
          if (el.opacity !== "0") { el.opacity = "0"; el.pointerEvents = "none"; }
          continue;
        }
        shown = true;
        let px = this.sizes.get(a.el);
        if (!px) this.sizes.set(a.el, (px = a.el.offsetWidth || 1));
        const scale = (typeof a.width === "number" ? a.width : a.width(v)) / px;
        this.e.set(THREE.MathUtils.degToRad(at.pitch ?? 0), THREE.MathUtils.degToRad(at.yaw), 0, "YXZ");
        this.m.compose(this.v.set(at.x, at.y, -at.s), this.q.setFromEuler(this.e), this.k.setScalar(scale));
        const o = this.m.elements;
        el.opacity = at.opacity.toFixed(3);
        el.pointerEvents = at.opacity > 0.5 ? "auto" : "none";
        el.transform = `translate(-50%,-50%) matrix3d(${r(o[0])},${r(o[1])},${r(o[2])},${r(o[3])},${r(-o[4])},${r(-o[5])},${r(-o[6])},${r(-o[7])},${r(o[8])},${r(o[9])},${r(o[10])},${r(o[11])},${r(o[12])},${r(o[13])},${r(o[14])},${r(o[15])})`;
      }
      if (!shown) continue;
      const root = space.root.style;
      root.perspective = `${v.f}px`;
      root.transform = `translate(${(-pose.pan * v.w).toFixed(2)}px,${(-pose.shift * v.h).toFixed(2)}px)`;
      space.cam.style.transform = follow;
    }
  }
}
