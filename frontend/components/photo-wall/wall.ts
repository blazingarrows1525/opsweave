/**
 * A wall of server drives that carries a photograph. Drives slide out towards the pointer, and a
 * new photograph arrives by turning every drive around, in a wave that starts at the menu.
 * Plain WebGL 2: one box, drawn once per drive.
 */
const VERTEX = `#version 300 es
precision highp float;
in vec3 aPos;
in vec4 aFace; // normal, and 0 front, 1 back, 2 sides
in vec3 aCell; // column, row, random
uniform vec2 uGrid;
uniform float uAspect, uDepth, uFlip, uWave;
uniform vec3 uEye, uTouch;
out vec2 vPhoto, vFace;
out vec3 vNormal;
flat out float vKind, vRandom;
out float vShade, vOut, vNear;
const float PI = 3.14159265;

float height(vec2 at) {
  float d = distance(at, uTouch.xy);
  return uTouch.z * exp(-d * d * 10.0) * 0.34 + exp(-pow((at.x - uWave) * 3.0, 2.0)) * 0.2;
}

void main() {
  vec2 cell = vec2(uAspect, 1.0) / uGrid;
  vec2 centre = (aCell.xy + 0.5) * cell - vec2(uAspect, 1.0) * 0.5;
  float wait = aCell.x / uGrid.x * 0.6 + aCell.z * 0.12;
  float t = clamp((uFlip - wait) / 0.28, 0.0, 1.0);
  t = t * t * (3.0 - 2.0 * t);
  float turn = t * PI;
  float lift = height(centre);
  float push = lift + sin(turn) * (uDepth * 0.5 + 0.16);
  mat2 r = mat2(cos(turn), -sin(turn), sin(turn), cos(turn));
  vec3 p = aPos * vec3(cell - 0.0035, uDepth);
  p.xz = r * p.xz;
  p.z += push - uDepth * 0.5;
  p.xy += centre;
  vec3 n = aFace.xyz;
  n.xz = r * n.xz;
  vNormal = n;
  vKind = aFace.w;
  vRandom = aCell.z;
  vOut = p.z;
  vNear = uTouch.z * exp(-dot(centre - uTouch.xy, centre - uTouch.xy) * 14.0);
  // drives standing further out keep the light off their neighbours
  vShade = 1.0 - clamp((height(centre + vec2(-0.09, 0.12)) - lift) * 3.2, 0.0, 0.62);
  float side = aFace.w == 1.0 ? -aPos.x : aPos.x;
  vPhoto = (aCell.xy + 0.5 + vec2(side, aPos.y)) / uGrid;
  vFace = vec2(side, aPos.y) + 0.5;
  // the front of the wall is a window: it stays put on screen, only what leaves it moves with the eye
  float w = uEye.z - p.z;
  vec2 onWindow = uEye.xy * w + (p.xy - uEye.xy) * uEye.z;
  gl_Position = vec4(onWindow / (vec2(uAspect, 1.0) * 0.5), w * 1.02 - 0.202, w);
}`;

const FRAGMENT = `#version 300 es
precision highp float;
in vec2 vPhoto, vFace;
in vec3 vNormal;
flat in float vKind, vRandom;
in float vShade, vOut, vNear;
uniform sampler2D uOld, uNew;
uniform vec4 uOldFit, uNewFit;
uniform float uTime, uPixel, uDepth;
out vec4 colour;

void main() {
  float light = 0.22 + 0.78 * max(dot(normalize(vNormal), vec3(-0.42, 0.56, 0.71)), 0.0) / 0.71;
  if (vKind > 1.5) {
    vec3 tint = texture(uOld, vPhoto * uOldFit.xy + uOldFit.zw).rgb;
    float slats = 0.86 + 0.14 * step(0.45, fract(vFace.y * 9.0));
    vec3 metal = mix(vec3(0.17, 0.18, 0.21), tint, 0.3) * slats;
    colour = vec4(metal * light * smoothstep(-uDepth * 0.9, 0.02, vOut) * 1.25, 1.0);
    return;
  }
  vec3 photo = vKind < 0.5 ? texture(uOld, vPhoto * uOldFit.xy + uOldFit.zw).rgb : texture(uNew, vPhoto * uNewFit.xy + uNewFit.zw).rgb;
  vec2 px = max(fwidth(vFace), 1e-5) / uPixel;
  vec2 near = min(vFace, 1.0 - vFace) / px;
  float seam = smoothstep(0.2, 1.3, min(near.x, near.y));
  float rim = (1.0 - smoothstep(1.0, 2.4, (1.0 - vFace.y) / px.y)) * seam;
  photo *= mix(0.25, 1.0, seam) * light * vShade * (1.0 + vNear * 0.55);
  photo += rim * vec3(0.10, 0.11, 0.13) * (0.5 + vNear * 2.0);
  vec2 lamp = abs(vFace - vec2(0.5, 0.075)) / px;
  float lit = step(0.35, fract(vRandom * 7.0 + floor(uTime * (1.0 + vRandom * 3.0)) * 0.37 * step(0.7, vRandom)));
  float led = (1.0 - smoothstep(1.2, 2.2, lamp.x)) * (1.0 - smoothstep(2.6, 3.6, lamp.y));
  photo += led * mix(vec3(0.04, 0.32, 0.9) * lit, vec3(1.0, 0.86, 0.35), clamp(vNear * 1.6, 0.0, 1.0));
  colour = vec4(photo, 1.0);
}`;

/** The six faces of a unit box: corner positions, normal and kind. */
function box(): Float32Array {
  const out: number[] = [];
  const face = (n: number[], u: number[], v: number[], kind: number) => {
    for (const [a, b] of [[-1, -1], [1, -1], [1, 1], [-1, -1], [1, 1], [-1, 1]]) {
      for (let i = 0; i < 3; i++) out.push((n[i] + u[i] * a + v[i] * b) / 2);
      out.push(...n, kind);
    }
  };
  face([0, 0, 1], [1, 0, 0], [0, 1, 0], 0);
  face([0, 0, -1], [-1, 0, 0], [0, 1, 0], 1);
  face([1, 0, 0], [0, 0, -1], [0, 1, 0], 2);
  face([-1, 0, 0], [0, 0, 1], [0, 1, 0], 2);
  face([0, 1, 0], [1, 0, 0], [0, 0, -1], 2);
  face([0, -1, 0], [1, 0, 0], [0, 0, 1], 2);
  return new Float32Array(out);
}

interface Photo {
  texture: WebGLTexture;
  aspect: number;
  focus: number;
}

const UNIFORMS = ["uGrid", "uAspect", "uDepth", "uFlip", "uWave", "uEye", "uTouch", "uOld", "uNew", "uOldFit", "uNewFit", "uTime", "uPixel"] as const;

export class Wall {
  private readonly gl: WebGL2RenderingContext;
  private readonly at: Record<(typeof UNIFORMS)[number], WebGLUniformLocation | null>;
  private readonly cells: WebGLBuffer;
  private count = 0;
  private grid = [1, 1];
  private width = 1;
  private height = 1;
  private pixel = 1;
  private old: Photo | null = null;
  private next: Photo | null = null;
  private flip = 0;
  private wave = -9;
  private touch = { x: 0, y: 0, toX: 0, toY: 0, on: 0, toOn: 0 };
  private eye = { x: 0, y: 0 };
  private awake = 0;
  private raf = 0;
  private last = 0;
  private time = 0;
  private wanted = "";
  private seen = true;

  constructor(private readonly canvas: HTMLCanvasElement, onLost: () => void) {
    const gl = canvas.getContext("webgl2", { antialias: true, alpha: false, powerPreference: "low-power" });
    if (!gl) throw new Error("WebGL 2 is not available");
    this.gl = gl;
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
      const shader = gl.createShader(type);
      if (!shader) throw new Error("No shader");
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) ?? "Link failed");
    gl.useProgram(program);
    this.at = Object.fromEntries(UNIFORMS.map((n) => [n, gl.getUniformLocation(program, n)])) as typeof this.at;

    const attribute = (name: string, size: number, stride: number, offset: number, perDrive: boolean) => {
      const i = gl.getAttribLocation(program, name);
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i, size, gl.FLOAT, false, stride, offset);
      gl.vertexAttribDivisor(i, perDrive ? 1 : 0);
    };
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, box(), gl.STATIC_DRAW);
    attribute("aPos", 3, 28, 0, false);
    attribute("aFace", 4, 28, 12, false);
    this.cells = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.cells);
    attribute("aCell", 3, 0, 0, true);
    gl.enable(gl.DEPTH_TEST);
    gl.clearColor(0.012, 0.014, 0.02, 1);
    gl.uniform1i(this.at.uOld, 0);
    gl.uniform1i(this.at.uNew, 1);
    canvas.addEventListener("webglcontextlost", onLost, { once: true });
  }

  resize(width: number, height: number) {
    if (width < 2 || height < 2) return;
    const gl = this.gl;
    this.pixel = Math.min(1.75, window.devicePixelRatio || 1);
    this.width = width;
    this.height = height;
    this.canvas.width = Math.round(width * this.pixel);
    this.canvas.height = Math.round(height * this.pixel);
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    const cols = Math.max(8, Math.round(width / 29));
    const rows = Math.max(3, Math.round(height / 60));
    if (cols !== this.grid[0] || rows !== this.grid[1]) {
      this.grid = [cols, rows];
      this.count = cols * rows;
      const cells = new Float32Array(this.count * 3);
      for (let i = 0; i < this.count; i++) {
        const n = Math.sin(i * 127.1 + 311.7) * 43758.5453;
        cells.set([i % cols, Math.floor(i / cols), n - Math.floor(n)], i * 3);
      }
      gl.bindBuffer(gl.ARRAY_BUFFER, this.cells);
      gl.bufferData(gl.ARRAY_BUFFER, cells, gl.STATIC_DRAW);
    }
    this.wake(0.1);
  }

  /** Brings a photograph in. The first one is simply there, with a wave as a greeting; later ones turn in. */
  async show(url: string, focus: number): Promise<void> {
    if (url === this.wanted) return;
    this.wanted = url;
    const blob = await (await fetch(url)).blob();
    const image = await createImageBitmap(blob, { imageOrientation: "flipY" });
    if (url !== this.wanted) return image.close();
    const gl = this.gl;
    const texture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const photo = { texture, aspect: image.width / image.height, focus };
    image.close();
    if (!this.old) {
      this.old = photo;
      this.wave = -this.width / this.height / 2 - 0.7;
    } else {
      this.settle();
      this.next = photo;
      this.flip = 0.0001;
    }
    this.wake(1);
  }

  /** Pointer position over the wall in pixels, or `null` when it has left. */
  point(x: number, y: number, inside: boolean) {
    const t = this.touch;
    t.toOn = inside ? 1 : 0;
    if (inside) {
      t.toX = (x - this.width / 2) / this.height;
      t.toY = 0.5 - y / this.height;
      if (t.on < 0.02) Object.assign(t, { x: t.toX, y: t.toY });
    }
    if (inside || t.on > 0.002) this.wake(0.6);
  }

  setSeen(seen: boolean) {
    this.seen = seen;
    if (seen) this.wake(0.1);
  }

  dispose() {
    cancelAnimationFrame(this.raf);
    this.gl.getExtension("WEBGL_lose_context")?.loseContext();
  }

  /** A turn that is still going when the next page opens ends at once. */
  private settle() {
    if (!this.next) return;
    this.gl.deleteTexture(this.old?.texture ?? null);
    this.old = this.next;
    this.next = null;
    this.flip = 0;
  }

  private wake(seconds: number) {
    this.awake = Math.max(this.awake, performance.now() + seconds * 1000);
    if (this.raf || !this.seen || !this.old) return;
    this.last = performance.now();
    this.raf = requestAnimationFrame(this.tick);
  }

  private readonly tick = (now: number) => {
    const dt = Math.min(0.05, Math.max(0, (now - this.last) / 1000));
    this.last = now;
    this.time += dt;
    const t = this.touch;
    const ease = 1 - Math.exp(-9 * dt);
    t.x += (t.toX - t.x) * ease;
    t.y += (t.toY - t.y) * ease;
    t.on += (t.toOn - t.on) * (1 - Math.exp(-(t.toOn ? 7 : 3.5) * dt));
    const half = this.width / this.height / 2;
    this.eye.x += (0.34 + (t.toOn ? (t.x / half) * 0.7 : 0) - this.eye.x) * (1 - Math.exp(-4 * dt));
    this.eye.y += (0.16 + (t.toOn ? t.y * 0.5 : 0) - this.eye.y) * (1 - Math.exp(-4 * dt));
    if (this.wave < half + 0.9) this.wave += dt * (half * 2 + 1.6) * 0.75;
    if (this.next) {
      this.flip += dt / 1.15;
      if (this.flip >= 1) this.settle();
    }
    this.draw();
    const busy = this.next || this.wave < half + 0.9 || t.on > 0.002 || now < this.awake;
    this.raf = busy && this.seen ? requestAnimationFrame(this.tick) : 0;
  };

  /** How to lay a photograph over the wall so that it covers it, around its point of interest. */
  private fit(photo: Photo): [number, number, number, number] {
    const wall = this.width / this.height;
    const sx = Math.min(1, wall / photo.aspect);
    const sy = Math.min(1, photo.aspect / wall);
    return [sx, sy, (1 - sx) / 2, (1 - sy) * (1 - photo.focus)];
  }

  private draw() {
    if (!this.old) return;
    const { gl, at } = this;
    const next = this.next ?? this.old;
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.old.texture);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, next.texture);
    gl.uniform4fv(at.uOldFit, this.fit(this.old));
    gl.uniform4fv(at.uNewFit, this.fit(next));
    gl.uniform2f(at.uGrid, this.grid[0], this.grid[1]);
    gl.uniform1f(at.uAspect, this.width / this.height);
    gl.uniform1f(at.uDepth, 0.34);
    gl.uniform1f(at.uFlip, this.flip);
    gl.uniform1f(at.uWave, this.wave);
    gl.uniform3f(at.uEye, this.eye.x, this.eye.y, 1.9);
    gl.uniform3f(at.uTouch, this.touch.x, this.touch.y, this.touch.on);
    gl.uniform1f(at.uTime, this.time);
    gl.uniform1f(at.uPixel, 1 / this.pixel);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.drawArraysInstanced(gl.TRIANGLES, 0, 36, this.count);
  }
}
