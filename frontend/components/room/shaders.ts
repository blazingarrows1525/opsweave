/** GLSL for the machine room. Doors, steel and drives are photographs; see public/photos/ATTRIBUTION.md. */

/** One cabinet in metres. The door leaves out the foot, which stays where it is. */
export const CABINET = { w: 0.5886, h: 2.147, d: 1.02, foot: 0.222, top: 2.135, shelf: 0.12 };

/** What a triangle of a cabinet is made of. */
export const PART = { door: 0, fin: 1, finSide: 2, metal: 3, foot: 4, side: 5, inside: 6, drives: 7, doorBack: 8 } as const;

const COMMON = /* glsl */ `
uniform float uTime;
uniform vec3 uLit;           // how far metrics, logs and traces have been read, 0..1 each
uniform float uVerdict;      // 1 once the services have been ranked
uniform vec3 uSignal[3];
uniform vec3 uBackground;
const vec3 ALARM = vec3(1.0, 0.075, 0.03);
const vec3 PICKED = vec3(1.0, 0.62, 0.02);
float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
`;

export const CABINET_VERT = /* glsl */ `
attribute float aPart;
attribute float aHinged;
attribute vec2 iAt;
attribute vec4 iState;       // door 0..1, lift in metres, picked 0..1, dimmed 0..1
attribute vec4 iShare;       // share of the strongest metrics, logs and traces finding, then 1 for the top candidate
uniform float uMirror;       // -1 draws the reflection in the floor
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
flat varying float vPart;
flat varying vec4 vState;
flat varying vec4 vShare;
flat varying float vSeed;
void main() {
  vec3 p = position, n = normal;
  if (aHinged > 0.5) {
    float a = iState.x * 1.98, c = cos(a), s = sin(a);
    vec2 d = p.xz - vec2(${(-CABINET.w / 2).toFixed(4)}, ${(CABINET.d / 2).toFixed(4)});
    p.xz = vec2(c * d.x - s * d.y, s * d.x + c * d.y) + vec2(${(-CABINET.w / 2).toFixed(4)}, ${(CABINET.d / 2).toFixed(4)});
    n.xz = vec2(c * n.x - s * n.z, s * n.x + c * n.z);
  }
  p.y += iState.y;
  p.xz += iAt;
  p.y *= uMirror;
  n.y *= uMirror;
  vWorld = p;
  vNormalW = n;
  vUv = uv;
  vPart = aPart;
  vState = iState;
  vShare = iShare;
  vSeed = iAt.x * 3.1 + iAt.y * 7.7;
  vec4 v = viewMatrix * vec4(p, 1.0);
  vDist = length(v.xyz);
  gl_Position = projectionMatrix * v;
}
`;

export const CABINET_FRAG = /* glsl */ `
uniform sampler2D map;
uniform vec4 uPatch;         // a clean piece of perforated metal in the door photograph: corner and size
uniform float uMirror;
uniform vec2 uFog;           // where the far end starts to fade, and where it is gone
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
flat varying float vPart;
flat varying vec4 vState;
flat varying vec4 vShare;
flat varying float vSeed;
${COMMON}
float bright(vec3 c) { return max(c.r, max(c.g, c.b)); }

vec3 light(vec3 n) {
  vec3 m = vec3(n.x, n.y * uMirror, n.z);
  float key = max(dot(m, normalize(vec3(0.50, 0.42, 0.76))), 0.0);
  float blue = max(dot(m, normalize(vec3(-0.92, 0.25, 0.28))), 0.0);
  return vec3(1.0, 0.96, 0.89) * key * 1.7 + vec3(0.07, 0.24, 1.0) * blue * 0.9 + vec3(0.34, 0.42, 0.6) * max(m.y, 0.0) * 0.5 + vec3(0.085, 0.10, 0.15);
}

/** The three shelves from top to bottom: which one a height belongs to, and where in it, 0..1. */
vec2 shelfAt(float y) {
  float k = (0.990 - y) / 0.2935;
  return vec2(clamp(floor(k), 0.0, 2.0), 1.0 - fract(k));
}

/** How much of a shelf is lit: its share of the strongest finding, filled in as the signal is read. */
float lit(float shelf) {
  int i = int(shelf);
  return vShare[i] * uLit[i];
}

void main() {
  vec3 n = normalize(vNormalW);
  vec3 l = light(n);
  vec3 c;
  int part = int(vPart + 0.5);
  if (part == ${PART.door} || part == ${PART.fin} || part == ${PART.finSide} || part == ${PART.foot}) {
    vec3 tex = texture2D(map, vUv).rgb;
    float edge = part == ${PART.finSide} ? 0.35 : 1.0;
    c = tex * l * edge * (part == ${PART.fin} ? 1.0 : 0.9);
    if (part == ${PART.door}) {
      // the painted fins stand in front of this surface as geometry, so only the perforated metal is left here
      float painted = smoothstep(0.030, 0.075, bright(textureLod(map, vUv, 2.6).rgb));
      c = mix(c, vec3(0.012, 0.014, 0.019) * l, painted * 0.85);
      // light from the shelves leaks out through the holes: one bar per signal
      vec2 shelf = shelfAt(vUv.y);
      float share = lit(shelf.x);
      vec2 grid = vec2(vUv.x * 96.0, vUv.y * 350.0);
      grid.x += 0.5 * mod(floor(grid.y), 2.0);
      float hole = smoothstep(0.46, 0.20, length(fract(grid) - 0.5));
      hole = mix(hole, 0.34, smoothstep(3.0, 6.5, vDist));
      float x = (vUv.x - 0.035) / 0.88;
      float bar = smoothstep(share + 0.015, share - 0.035, x) * smoothstep(-0.01, 0.03, x) * step(0.004, share);
      float body = smoothstep(0.02, 0.16, shelf.y) * smoothstep(0.99, 0.86, shelf.y);
      // behind the holes stand rows of drives, so the light has their rhythm
      float slot = 0.35 + 0.65 * exp(-pow((fract(x * 13.0) - 0.5) * 3.4, 2.0));
      float row = fract(clamp((shelf.y - 0.045) / 0.93, 0.0, 0.9999) * 3.0);
      float tray = 0.30 + 0.70 * smoothstep(0.02, 0.22, row) * smoothstep(1.0, 0.80, row);
      c += uSignal[int(shelf.x)] * hole * bar * body * slot * tray * 1.9;
    }
    // status strip along the top of the door
    float strip = part == ${PART.door} ? smoothstep(0.9790, 0.9815, vUv.y) * smoothstep(0.9915, 0.989, vUv.y) * smoothstep(0.03, 0.05, vUv.x) * smoothstep(0.93, 0.91, vUv.x) : 0.0;
    vec3 status = mix(ALARM * 2.2 * vShare.w * uVerdict, PICKED * 1.7, vState.z);
    c += strip * status;
  } else if (part == ${PART.side}) {
    c = texture2D(map, vUv).rgb * vec3(0.86, 0.90, 0.80) * (l * 0.62 + vec3(0.10, 0.11, 0.14));
  } else if (part == ${PART.metal}) {
    c = vec3(0.045, 0.049, 0.060) * l;
  } else if (part == ${PART.doorBack}) {
    // the inside of the door: a folded frame around the same perforated metal
    vec2 q = vec2(vUv.x, vUv.y);
    vec3 mesh = textureGrad(map, uPatch.xy + mod(q, uPatch.zw), dFdx(vUv), dFdy(vUv)).rgb;
    vec2 e = min(q, 1.0 - q) * vec2(1.0, 3.25);
    float frame = smoothstep(0.075, 0.060, min(e.x, e.y));
    float rib = max(frame, smoothstep(0.016, 0.010, abs(q.y - 0.5)));
    vec3 spill = vec3(0.0);
    for (int i = 0; i < 3; i++) spill += uSignal[i] * vShare[i] * uLit[i] * exp(-pow((q.y - (0.84 - float(i) * 0.33)) * 4.5, 2.0));
    c = mix(mesh * 2.4, vec3(0.055, 0.060, 0.074), rib) * (l + 0.10) + spill * vState.x * mix(0.030, 0.10, rib) * (0.35 + 0.65 * smoothstep(1.0, 0.0, q.x));
  } else if (part == ${PART.inside}) {
    vec3 spill = vec3(0.0);
    for (int i = 0; i < 3; i++) {
      float at = 0.990 - (float(i) + 0.5) * 0.2935;
      spill += uSignal[i] * vShare[i] * uLit[i] * exp(-pow((vUv.y - at) * 5.0, 2.0));
    }
    c = vec3(0.020, 0.022, 0.028) * l + spill * 0.16 * vState.x;
  } else {
    // 3 shelves of 3 rows of 14 drives: the lit ones are the signal's share of the strongest finding
    vec2 shelf = shelfAt(vUv.y);
    float rows = clamp((shelf.y - 0.045) / 0.93, 0.0, 0.9999) * 3.0;
    float cols = clamp(vUv.x, 0.0, 0.9999) * 14.0;
    float cell = floor(cols) + 14.0 * (2.0 - floor(rows));
    float share = lit(shelf.x);
    float on = step(cell + 0.5, ceil(share * 42.0 - 0.001)) * step(0.0005, share);
    float gap = step(0.045, shelf.y) * step(shelf.y, 0.975);
    float seed = cell + shelf.x * 42.0 + vSeed;
    vec2 q = vec2(clamp(fract(cols), 0.012, 0.988), fract(rows));
    vec3 off = texture2D(map, vec2((16.0 + floor(hash(seed) * 1.99) + q.x) / 20.0, q.y)).rgb;
    vec3 glowing = texture2D(map, vec2((18.0 + q.x) / 20.0, q.y)).rgb;
    vec3 tint = uSignal[int(shelf.x)];
    float body = smoothstep(0.12, 0.17, q.y) * smoothstep(0.985, 0.95, q.y);
    float slot = exp(-pow((q.x - 0.5) * 3.0, 2.0));
    float beat = 0.86 + 0.14 * sin(uTime * 2.1 + seed * 2.4);
    vec3 lamp = (tint * (0.16 + 0.85 * slot) * glowing.r + vec3(0.9) * glowing.g * 0.7) * body * beat;
    c = mix(off * (l * 0.75 + tint * share * 0.10), lamp + off * 0.12, on) * gap;
  }
  c *= mix(0.55, 1.0, smoothstep(0.0, 0.45, abs(vWorld.y)));
  c *= 1.0 - 0.62 * vState.w;
  if (uMirror < 0.0) c *= exp(vWorld.y * 1.15);
  c = mix(c, uBackground, smoothstep(uFog.x, uFog.y, vDist));
  c = mix(c, 1.0 - exp(-c * 1.3), smoothstep(0.6, 1.6, bright(c)));
  gl_FragColor = vec4(c, 1.0);
  #include <colorspace_fragment>
}
`;

export const FLOOR_VERT = /* glsl */ `
varying vec3 vWorld;
void main() {
  vWorld = position;
  gl_Position = projectionMatrix * viewMatrix * vec4(position, 1.0);
}
`;

/** Perforated tiles, see-through enough for the reflections below them. */
export const FLOOR_FRAG = /* glsl */ `
uniform sampler2D map;
uniform float uReach;
varying vec3 vWorld;
${COMMON}
void main() {
  vec3 tex = texture2D(map, vWorld.xz / 1.87).rgb;
  float r = length(vWorld.xz * vec2(0.86, 1.0)) / uReach;
  float pool = exp(-r * r * 6.0);
  vec3 c = tex * (vec3(0.010, 0.012, 0.018) + vec3(0.085, 0.092, 0.115) * pool);
  float edge = smoothstep(0.95, 0.25, r);
  gl_FragColor = vec4(mix(uBackground, c, edge), mix(1.0, 0.60, edge));
  #include <colorspace_fragment>
}
`;

export const SPILL_VERT = /* glsl */ `
attribute vec2 iAt;
attribute vec4 iState;
attribute vec4 iShare;
varying vec2 vAt;
flat varying vec4 vState;
flat varying vec4 vShare;
void main() {
  vAt = position.xz;
  vState = iState;
  vShare = iShare;
  gl_Position = projectionMatrix * viewMatrix * vec4(position.x + iAt.x, 0.003, position.z + iAt.y, 1.0);
}
`;

/** On the floor around a cabinet: its contact shadow, and the light that falls out of it. */
export const SPILL_FRAG = /* glsl */ `
varying vec2 vAt;
flat varying vec4 vState;
flat varying vec4 vShare;
${COMMON}
void main() {
  vec2 half_ = vec2(${(CABINET.w / 2).toFixed(4)}, ${(CABINET.d / 2).toFixed(4)});
  float d = length(max(abs(vAt) - half_, 0.0));
  float edge = smoothstep(1.32, 0.3, length(vAt)); // gone before the light's quad ends
  float shadow = 0.82 * exp(-d * (5.0 - vState.y * 30.0)) * edge;
  vec3 sum = vec3(0.0);
  for (int i = 0; i < 3; i++) sum += uSignal[i] * vShare[i] * uLit[i];
  vec2 f = vec2(vAt.x * 1.5, max(vAt.y - half_.y, 0.0) * 1.5);
  float front = exp(-dot(f, f)) * smoothstep(half_.y - 0.12, half_.y + 0.05, vAt.y);
  vec3 c = sum * front * (0.035 + 0.12 * vState.x);
  c += ALARM * vShare.w * uVerdict * (0.36 * exp(-d * 3.2) + 0.12 * exp(-d * 1.2)) * (0.93 + 0.07 * sin(uTime * 2.2));
  c += PICKED * vState.z * 0.30 * exp(-d * 9.0);
  gl_FragColor = vec4(c * edge * (1.0 - 0.6 * vState.w), shadow);
  #include <colorspace_fragment>
}
`;

export const CABLE_VERT = /* glsl */ `
attribute float aAlong;      // metres from the caller
attribute float aLength;
attribute vec2 aEnds;        // indexes of the caller and the callee
varying float vAlong;
varying float vLength;
varying vec3 vNormalW;
varying float vDist;
flat varying vec2 vEnds;
void main() {
  vAlong = aAlong;
  vLength = aLength;
  vNormalW = normal;
  vEnds = aEnds;
  vec4 v = viewMatrix * vec4(position, 1.0);
  vDist = length(v.xyz);
  gl_Position = projectionMatrix * v;
}
`;

/** Observed calls: a cable from the caller to the service it calls, with the calls running along it. */
export const CABLE_FRAG = /* glsl */ `
uniform float uCalls;        // how much of the wiring has been traced, 0..1
uniform float uPicked;       // index of the service whose calls are shown, or -1
uniform vec2 uFog;
varying float vAlong;
varying float vLength;
varying vec3 vNormalW;
varying float vDist;
flat varying vec2 vEnds;
${COMMON}
void main() {
  if (vAlong > uCalls * vLength) discard;
  vec3 n = normalize(vNormalW);
  float key = max(dot(n, normalize(vec3(0.50, 0.42, 0.76))), 0.0);
  float mine = uPicked < 0.0 ? 0.0 : max(step(abs(vEnds.x - uPicked), 0.5), step(abs(vEnds.y - uPicked), 0.5));
  float dim = uPicked < 0.0 ? 0.0 : 1.0 - mine;
  vec3 skin = mix(vec3(0.30, 0.32, 0.37), vec3(0.95, 0.58, 0.02), mine);
  float p = fract(vAlong / 1.5 - uTime * 0.55 + hash(vEnds.x * 3.7 + vEnds.y));
  float call = pow(p, 14.0) * smoothstep(1.0, 0.93, p);
  vec3 c = skin * (0.14 + 0.75 * key + 0.35 * pow(key, 8.0));
  c += mix(vec3(0.95, 0.93, 0.86), vec3(1.0, 0.78, 0.25), mine) * call * 1.5;
  c *= 1.0 - 0.72 * dim;
  c = mix(c, uBackground, smoothstep(uFog.x, uFog.y, vDist));
  gl_FragColor = vec4(c, 1.0);
  #include <colorspace_fragment>
}
`;
