/**
 * GLSL for the hall. Every surface is a real photograph that has been flattened (see
 * scripts/build-hall-images.mjs), so the shaders only decide how much light reaches it:
 * ceiling lamps that can fail one by one, the three signal strands, and the alarm.
 *
 * Units are metres. `s` is the distance down the aisle, so s = -z.
 */

export const RACK = { pitch: 0.5886, height: 2.147, halfAisle: 0.97, ceiling: 3.02, lampPitch: 2.403, lampStart: 1.51 };

export const LIGHT = /* glsl */ `
uniform float uTime;
uniform float uFront;        // lamps further down the aisle than this have failed
uniform float uPanic;        // how much the lamps flicker as the failure reaches them
uniform vec4 uAlarm;         // xyz position, w strength
uniform vec4 uAmber;
uniform vec3 uStrandGain;
uniform vec3 uStrandColor[3];
uniform vec2 uStrandEnd;     // s where the strands leave the aisle, and the s of the cabinet they enter
uniform float uDaylight;     // white light coming in from the far end
uniform float uDayS;

const float LAMP = ${RACK.lampPitch};
const float LAMP0 = ${RACK.lampStart};
const float TWIST = 0.42;

float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }

/** 1 when lamp k is on, 0 when it has failed. */
float lampState(float k) {
  float s = (k + 0.878) * LAMP + LAMP0;
  float ahead = uFront - s;
  float on = smoothstep(-0.15, 0.15, ahead);
  float near = smoothstep(3.4, 0.2, abs(ahead)) * uPanic;
  float spark = step(0.45, hash(k * 7.3 + floor(uTime * 13.0)));
  return on * mix(1.0, 0.25 + 0.75 * spark, near) + (1.0 - on) * near * spark * 0.3;
}

/** Lamp light arriving at distance s, 0..1. */
float lamps(float s) {
  float k = floor((s - LAMP0) / LAMP - 0.378);
  float sum = 0.0, weight = 0.0;
  for (int i = -1; i <= 1; i++) {
    float n = k + float(i);
    float d = (s - ((n + 0.878) * LAMP + LAMP0)) / 1.3;
    float w = exp(-d * d);
    sum += w * lampState(n);
    weight += w;
  }
  return sum / max(weight, 1e-3);
}

/** Centre of strand i at distance s: three fibres that weave around each other. */
vec2 weave(float i, float s) {
  float a = s * TWIST + i * 2.0943951 + uTime * 0.12;
  float r = 0.18 + 0.05 * sin(s * 0.21 + i * 1.7);
  vec2 c = vec2(0.10 * sin(s * 0.23), 0.52 + 0.08 * sin(s * 0.17 + 1.0));
  return c + r * vec2(cos(a), 0.8 * sin(a));
}

/** A bright head with a fading tail, travelling away from the viewer. */
float comet(float i, float s) {
  float p = fract(s / 7.5 - uTime * 0.32 + i * 0.37);
  return 1.7 * pow(p, 9.0) * smoothstep(1.0, 0.90, p);
}

vec3 strandLight(vec3 p, vec3 n) {
  float s = -p.z;
  float reach = 1.0 - smoothstep(uStrandEnd.x - 0.2, uStrandEnd.x + 1.1, s);
  vec3 sum = vec3(0.0);
  if (reach > 0.0) {
    for (int i = 0; i < 3; i++) {
      vec2 d = weave(float(i), s) - p.xy;
      float q = dot(d, d);
      float facing = clamp(dot(vec3(d, 0.0) / sqrt(q + 1e-4), n) * 0.7 + 0.45, 0.0, 1.0);
      sum += uStrandColor[i] * uStrandGain[i] * facing * (0.30 + 2.6 * comet(float(i), s)) / (1.0 + q * 11.0);
    }
  }
  return sum * reach;
}

vec3 pointLight(vec4 light, vec3 color, vec3 p, vec3 n) {
  vec3 d = light.xyz - p;
  float q = dot(d, d);
  float facing = clamp(dot(d / sqrt(q + 1e-4), n) * 0.85 + 0.15, 0.0, 1.0);
  return color * light.w * facing / (0.35 + q * 1.6);
}

vec3 daylight(vec3 p, vec3 n) {
  float d = max(0.0, uDayS + p.z);
  return vec3(1.0, 0.98, 0.94) * uDaylight * (0.35 + 0.65 * max(0.0, -n.z)) * exp(-d * 0.16);
}

const vec3 ALARM = vec3(1.0, 0.075, 0.03);
const vec3 AMBER = vec3(1.0, 0.46, 0.08);
const vec3 NIGHT = vec3(0.030, 0.048, 0.115);

/** Light everything except the lamps themselves gives to a photographed surface. */
vec3 nightLight(vec3 p, vec3 n) {
  return NIGHT + strandLight(p, n) + pointLight(uAlarm, ALARM, p, n) + pointLight(uAmber, AMBER, p, n) + daylight(p, n);
}
`;

export const FINISH = /* glsl */ `
uniform vec3 uFogColor;
uniform float uFogDensity;
uniform float uExposure;

vec3 finish(vec3 c, float dist) {
  c = mix(c, uFogColor, 1.0 - exp(-dist * uFogDensity));
  c *= uExposure;
  // leave the photograph alone, only roll off what would clip
  vec3 soft = 1.0 - exp(-c * 1.25);
  float m = max(c.r, max(c.g, c.b));
  return mix(c, soft, smoothstep(0.65, 1.6, m));
}
`;

export const SURFACE_VERT = /* glsl */ `
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
void main() {
  vUv = uv;
  vec4 w = modelMatrix * vec4(position, 1.0);
  vWorld = w.xyz;
  vNormalW = normalize(mat3(modelMatrix) * normal);
  vec4 v = viewMatrix * w;
  vDist = length(v.xyz);
  gl_Position = projectionMatrix * v;
}
`;

const FIN_MASK = /* glsl */ `
float bright(vec3 c) { return max(c.r, max(c.g, c.b)); }
/** The painted fins and folded plates, as opposed to the perforated black metal behind them. */
float finMask(sampler2D map, vec2 uv) { return smoothstep(0.030, 0.075, bright(textureLod(map, uv, 2.6).rgb)); }
`;

/** Cabinet doors. The tiny lights that show through the perforated metal really blink. */
export const DOOR_FRAG = /* glsl */ `
uniform sampler2D map;
uniform float uLedColumn;
uniform float uGlow;          // light leaking through the perforations of a cabinet in trouble
uniform vec3 uGlowColor;
uniform vec4 uPatch;          // clean perforated area: corner and size, in door units
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
${LIGHT}
${FINISH}
${FIN_MASK}
void main() {
  vec3 tex = texture2D(map, vUv).rgb;
  vec3 n = normalize(gl_FrontFacing ? vNormalW : -vNormalW);
  float cabinet = floor(vUv.x);
  vec2 q = vec2(fract(vUv.x), vUv.y);
  float s = -vWorld.z;
  float fin = finMask(map, vUv) * step(0.0, uLedColumn) * step(0.105, q.y);
  vec2 clean = uPatch.xy + mod(q, uPatch.zw);
  vec3 mesh = textureGrad(map, clean, dFdx(vUv), dFdy(vUv)).rgb;
  float shade = mix(1.0, 0.45, fin);   // the raised fins keep light off the door behind them
  tex = mix(tex, mesh, fin);
  float lamp = lamps(s) * (0.94 + 0.12 * hash(cabinet + 3.0));
  vec3 c = tex * shade * (lamp + nightLight(vWorld, n)) + 0.012 * (strandLight(vWorld, n) + pointLight(uAlarm, ALARM, vWorld, n) + pointLight(uAmber, AMBER, vWorld, n));
  float led = smoothstep(0.045, 0.02, abs(q.x - uLedColumn)) * smoothstep(0.05, 0.22, bright(tex)) * (1.0 - fin);
  float row = floor(q.y * 42.0);
  float blink = step(0.35, hash(row * 3.1 + cabinet * 17.0 + floor(uTime * (1.5 + 3.0 * hash(row + cabinet)))));
  c += led * tex * blink * 2.4;
  if (uGlow > 0.0) {
    vec2 grid = vec2(q.x * 96.0, q.y * 350.0);
    grid.x += 0.5 * mod(floor(grid.y), 2.0);
    float hole = smoothstep(0.44, 0.20, length(fract(grid) - 0.5));
    hole = mix(hole, 0.30, smoothstep(1.1, 3.2, vDist));
    float body = smoothstep(0.015, 0.05, q.x) * smoothstep(0.915, 0.87, q.x) * smoothstep(0.112, 0.14, q.y) * smoothstep(0.995, 0.965, q.y);
    vec2 d = (q - vec2(0.48, 0.59)) * vec2(1.5, 2.6);
    float core = exp(-dot(d, d));
    float shelf = 0.72 + 0.28 * smoothstep(0.10, 0.22, abs(fract((q.y - 0.108) * 11.4) - 0.5));
    c += uGlowColor * uGlow * hole * body * shelf * (0.16 + 2.1 * core);
  }
  gl_FragColor = vec4(finish(c, vDist), 1.0);
  #include <colorspace_fragment>
}
`;

/** The fins as geometry, standing 2 to 5 cm proud of the door and carrying the same photograph. */
export const FIN_VERT = /* glsl */ `
attribute float aCabinet;
attribute float aSideWall;
uniform float uSide;         // -1 left wall, 1 right wall
uniform float uHinged;       // 1 when the mesh hangs on the failing door
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
varying float vWall;
void main() {
  float x = position.x, h = position.z;
  vec3 p = uHinged > 0.5
    ? vec3(h, position.y, ${RACK.pitch} - x)
    : vec3(uSide * (${RACK.halfAisle} - h), position.y, -(aCabinet * ${RACK.pitch} + x));
  vec4 w = modelMatrix * vec4(p, 1.0);
  vWorld = w.xyz;
  vNormalW = normalize(mat3(modelMatrix) * vec3(uHinged > 0.5 ? 1.0 : -uSide, 0.0, 0.0));
  vUv = vec2(aCabinet + x / ${RACK.pitch}, position.y / ${RACK.height});
  vWall = aSideWall;
  vec4 v = viewMatrix * w;
  vDist = length(v.xyz);
  gl_Position = projectionMatrix * v;
}
`;

export const FIN_FRAG = /* glsl */ `
uniform sampler2D map;
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
varying float vWall;
${LIGHT}
${FINISH}
void main() {
  vec3 tex = texture2D(map, vUv).rgb;
  vec3 n = normalize(vNormalW);
  float edge = mix(1.0, 0.22, vWall);
  vec3 c = tex * edge * (lamps(-vWorld.z) + nightLight(vWorld, n) * 1.25);
  gl_FragColor = vec4(finish(c, vDist), 1.0);
  #include <colorspace_fragment>
}
`;

export const FLOOR_FRAG = /* glsl */ `
uniform sampler2D map;
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
${LIGHT}
${FINISH}
void main() {
  vec3 tex = texture2D(map, vUv).rgb;
  float s = -vWorld.z;
  float edge = smoothstep(0.98, 0.80, abs(vWorld.x)) * 0.35 + 0.65;
  vec3 c = tex * (lamps(s) * edge * vec3(0.96, 0.97, 1.02) + nightLight(vWorld, vec3(0.0, 1.0, 0.0)) * 1.15);
  gl_FragColor = vec4(finish(c, vDist), 1.0);
  #include <colorspace_fragment>
}
`;

/** One photographed ceiling bay: three rows of tiles, then a row with the lamps in it. */
export const CEILING_FRAG = /* glsl */ `
uniform sampler2D map;
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
${LIGHT}
${FINISH}
void main() {
  float s = -vWorld.z;
  float bay = (s - LAMP0) / LAMP;
  float k = floor(bay);
  vec2 q = vec2(vUv.x, 1.0 - fract(bay));
  vec3 tex = texture2D(map, vUv).rgb;
  float x = vUv.x;
  float panel = smoothstep(0.243, 0.238, q.y) * (step(x, 0.172) + step(0.440, x) * step(x, 0.697) + step(0.968, x));
  float on = lampState(k);
  vec3 lamp = tex * on * 1.12 + vec3(0.012, 0.014, 0.02) * (1.0 - on);
  vec3 tile = tex * (lamps(s) + nightLight(vWorld, vec3(0.0, -1.0, 0.0)) * 0.9);
  gl_FragColor = vec4(finish(mix(tile, lamp, panel), vDist), 1.0);
  #include <colorspace_fragment>
}
`;

/** Plain painted metal: cabinet sides, tops, door edges. */
export const METAL_FRAG = /* glsl */ `
uniform vec3 uColor;
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
${LIGHT}
${FINISH}
void main() {
  vec3 n = normalize(gl_FrontFacing ? vNormalW : -vNormalW);
  vec3 c = uColor * (lamps(-vWorld.z) * (0.35 + 0.65 * max(0.0, n.y)) + nightLight(vWorld, n) * 1.5);
  gl_FragColor = vec4(finish(c, vDist), 1.0);
  #include <colorspace_fragment>
}
`;

/** The three signal strands: ribbons that always face the camera, drawn as glowing glass. */
export const STRAND_VERT = /* glsl */ `
attribute float aAlong;
attribute float aSide;
attribute float aStrand;
uniform float uStart;
uniform vec3 uTarget;
uniform float uPixel;       // size of one pixel at one metre
varying float vSide;
varying float vS;
varying float vEnd;
varying float vDist;
varying vec3 vColor;
varying float vGain;
varying float vCore;
varying float vHead;
${LIGHT}
vec3 pathAt(float i, float s) {
  float s1 = uStrandEnd.x;
  if (s <= s1) return vec3(weave(i, s), -s);
  // leave the aisle on a curve and plug into the failing drive
  float e = clamp((s - s1) / 2.2, 0.0, 1.0);
  vec2 w = weave(i, s1);
  vec2 c0 = vec2(0.10 * sin(s1 * 0.23), 0.52 + 0.08 * sin(s1 * 0.17 + 1.0));
  vec3 a = vec3(c0, -s1), b = a + vec3(0.0, 0.10, -1.0);
  vec3 d = uTarget, c = d + vec3(0.75, -0.05, 0.10);
  float u = 1.0 - e;
  vec3 p = u * u * u * a + 3.0 * u * u * e * b + 3.0 * u * e * e * c + e * e * e * d;
  float twist = i * 2.0943951 + s * TWIST + uTime * 0.12;
  float r = 0.17 * pow(1.0 - e, 1.3);
  vec3 off = vec3(cos(twist) * (1.0 - e), 0.8 * sin(twist), cos(twist) * e) * r;
  return mix(vec3(w, -s1) + vec3(0.0, 0.0, -(s - s1)), p + off, smoothstep(0.0, 0.25, e));
}
void main() {
  float s = mix(uStart, uStrandEnd.x + 2.2, aAlong);
  vec3 p = pathAt(aStrand, s);
  vec3 ahead = pathAt(aStrand, s + 0.04);
  vec4 v = viewMatrix * vec4(p, 1.0);
  vec4 v2 = viewMatrix * vec4(ahead, 1.0);
  vec3 side = cross(normalize(v2.xyz - v.xyz + vec3(1e-5)), normalize(-v.xyz));
  float len = length(side);
  side = len > 1e-4 ? side / len : vec3(1.0, 0.0, 0.0);
  float dist = length(v.xyz);
  float glow = max(0.085, uPixel * dist * 5.0);
  v.xyz += side * aSide * glow;
  int i = int(aStrand + 0.5);
  vColor = i == 0 ? uStrandColor[0] : (i == 1 ? uStrandColor[1] : uStrandColor[2]);
  vGain = i == 0 ? uStrandGain.x : (i == 1 ? uStrandGain.y : uStrandGain.z);
  vSide = aSide;
  vHead = comet(aStrand, s);
  vS = s;
  vEnd = smoothstep(uStart, uStart + 1.6, s);
  vCore = clamp(max(0.007, uPixel * dist * 0.75) / glow, 0.0, 1.0);
  vDist = dist;
  gl_Position = projectionMatrix * v;
}
`;

export const STRAND_FRAG = /* glsl */ `
uniform float uFogDensity;
uniform float uStrength;
varying float vSide;
varying float vS;
varying float vEnd;
varying float vDist;
varying vec3 vColor;
varying float vGain;
varying float vCore;
varying float vHead;
void main() {
  float x = abs(vSide);
  float core = smoothstep(vCore, vCore * 0.35, x);
  float halo = pow(1.0 - x, 3.0);
  float near = smoothstep(0.12, 0.7, vDist);
  vec3 c = vColor * (core * (1.0 + 1.4 * vHead) + halo * (0.24 + 0.80 * vHead)) + vec3(1.0) * core * (0.10 + 0.70 * vHead);
  c *= vGain * vEnd * near * uStrength * exp(-vDist * uFogDensity * 0.7);
  gl_FragColor = vec4(c, 1.0);
}
`;

/** Hard drives: one photographed drive per instance. Used inside the failing cabinet and for the results wall. */
export const DRIVE_VERT = /* glsl */ `
attribute float aCell;       // index in the grid
uniform vec2 uGrid;          // columns, rows
uniform vec2 uSize;          // size of one drive in metres
uniform float uCount;
uniform float uBuild;        // 0 scattered, 1 assembled
uniform float uBreak;        // 0 assembled, 1 flown apart
uniform vec3 uPointer;       // xy on the wall, z = strength
uniform float uRedCell;      // single red cell, or -1 to use the attribute
uniform float uHover;
attribute float aRed;
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
flat varying float vCell;
flat varying float vRed;
varying float vFace;
varying float vBuild;
${LIGHT}
mat3 rotX(float a) { float c = cos(a), s = sin(a); return mat3(1.0, 0.0, 0.0, 0.0, c, s, 0.0, -s, c); }
mat3 rotY(float a) { float c = cos(a), s = sin(a); return mat3(c, 0.0, -s, 0.0, 1.0, 0.0, s, 0.0, c); }
void main() {
  float col = mod(aCell, uGrid.x), row = floor(aCell / uGrid.x);
  vec2 at = (vec2(col, uGrid.y - 1.0 - row) + 0.5 - uGrid * 0.5) * uSize;
  float r1 = hash(aCell + 1.0), r2 = hash(aCell + 57.0), r3 = hash(aCell + 113.0);
  // each drive slides into its bay on its own beat
  float order = (col / uGrid.x) * 0.55 + r1 * 0.35;
  float b = smoothstep(order, order + 0.10, uBuild);
  float k = 1.0 - pow(1.0 - b, 3.0);
  vec3 off = vec3(0.0, 0.0, (1.0 - k) * (1.2 + 2.4 * r2));
  float spin = 0.0;
  // pointer: neighbouring drives ease out of their bays towards the hand
  vec2 dp = at - uPointer.xy;
  float push = uPointer.z * exp(-dot(dp, dp) / (uSize.y * uSize.y * 0.55));
  off.z += push * 0.24 * (0.6 + 0.4 * r3);
  if (abs(aCell - uHover) < 0.5) off.z += 0.10;
  // break apart: the middle opens first and the drives stream past the camera
  float dist = length(at / vec2(uGrid.x * uSize.x, uGrid.y * uSize.y)) * 1.4;
  float br = smoothstep(dist * 0.45, dist * 0.45 + 0.55, uBreak);
  vec2 dir = normalize(at + vec2(r1 - 0.5, r2 - 0.5) * 0.3 + 1e-3);
  off += vec3(dir * (2.6 + 2.2 * r3) * br * br, (2.0 + 5.0 * r1) * br * br);
  spin = br * (r2 - 0.5) * 7.0;
  mat3 turn = rotY(spin) * rotX(br * (r3 - 0.5) * 6.0);
  vec3 p = turn * (position * vec3(uSize, 1.0)) + vec3(at, 0.0) + off;
  vec4 w = modelMatrix * vec4(p, 1.0);
  vWorld = w.xyz;
  vNormalW = normalize(mat3(modelMatrix) * turn * normal);
  vUv = uv;
  vCell = aCell;
  vRed = uRedCell >= 0.0 ? 1.0 - step(0.5, abs(aCell - uRedCell)) : aRed;
  vFace = normal.z;
  vBuild = k;
  vec4 v = viewMatrix * w;
  vDist = length(v.xyz);
  gl_Position = projectionMatrix * v;
}
`;

export const DRIVE_FRAG = /* glsl */ `
uniform sampler2D map;
uniform float uLit;          // how awake the drive lights are
uniform float uVerdict;      // results wall: 0 all blue, 1 misses shown in red
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
flat varying float vCell;
flat varying float vRed;
varying float vFace;
varying float vBuild;
${LIGHT}
${FINISH}
void main() {
  vec3 n = normalize(vNormalW);
  float red = vRed * uVerdict;
  float cell = red > 0.5 ? 18.0 : floor(hash(vCell * 1.7 + 5.0) * 15.99);
  vec2 uv = vec2((cell + clamp(vUv.x, 0.012, 0.988)) / 20.0, vUv.y);
  vec3 tex = texture2D(map, uv).rgb;
  vec3 c;
  if (vFace > 0.5) {
    float led = smoothstep(0.055, 0.03, abs(vUv.y - 0.146)) * smoothstep(0.25, 0.65, tex.b);
    float beat = 0.55 + 0.45 * step(0.3, hash(vCell + floor(uTime * (2.0 + 5.0 * hash(vCell * 3.0)))));
    c = tex * (0.30 * uLit + lamps(-vWorld.z) * 0.8 + nightLight(vWorld, n));
    c += tex * led * uLit * beat * 2.4;
    if (red > 0.5) {
      // a failed bay glows from its slot, darker towards the edges, so it still reads as hardware
      float slot = exp(-pow((vUv.x - 0.5) * 3.4, 2.0)) * smoothstep(0.02, 0.16, vUv.y) * smoothstep(1.0, 0.72, vUv.y);
      float pulse = 0.88 + 0.12 * sin(uTime * 2.4 + vCell);
      c = (tex * 0.42 + ALARM * (0.10 + 0.55 * slot) * pulse) * uLit;
    }
  } else {
    // folded steel tray: rounded edges catch a little light, everything else stays dark
    float rim = smoothstep(0.10, 0.0, min(min(vUv.x, 1.0 - vUv.x), min(vUv.y, 1.0 - vUv.y)));
    c = vec3(0.020, 0.021, 0.026) * (0.5 + min(nightLight(vWorld, n) * 6.0, vec3(2.6)) * (0.55 + 0.45 * abs(n.y)) + 1.6 * rim) + (red > 0.5 ? ALARM * 0.35 * uLit : vec3(0.0));
  }
  gl_FragColor = vec4(finish(c * vBuild, vDist), 1.0);
  #include <colorspace_fragment>
}
`;

export const WHITE_FRAG = /* glsl */ `
uniform sampler2D map;
uniform float uKind;         // 0 door, 1 floor, 2 ceiling, 3 plain
uniform float uWhiteOn;      // lights come up along the aisle
uniform vec2 uSpan;          // where the white hall starts and ends
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
uniform float uTime;
uniform float uExposure;
float hash(float n) { return fract(sin(n * 127.1) * 43758.5453); }
void main() {
  float s = -vWorld.z;
  vec3 tex;
  if (uKind < 0.5) tex = texture2D(map, vUv, 0.9 * smoothstep(1.0, 3.0, vDist)).rgb;
  else if (uKind < 1.5) {
    vec2 id = floor(vUv);
    float grille = step(0.72, hash(id.x * 3.0 + id.y * 17.0));
    vec2 q = clamp(fract(vUv), 0.004, 0.996);
    vec2 g = vec2(q.x * 0.5 + 0.5 * grille, q.y);
    tex = textureGrad(map, g, dFdx(vUv) * vec2(0.5, 1.0), dFdy(vUv) * vec2(0.5, 1.0)).rgb;
  } else if (uKind < 2.5) tex = texture2D(map, vUv).rgb;
  else tex = vec3(0.80, 0.81, 0.825) * (0.90 + 0.10 * smoothstep(0.0, 2.6, vWorld.y));
  float front = mix(uSpan.x - 2.0, uSpan.y + 6.0, uWhiteOn);
  float on = smoothstep(front + 1.5, front - 1.5, s);
  float under = 0.5 + 0.5 * cos((s - uSpan.x) * 6.2831853 / 1.9);
  vec3 c = pow(tex, vec3(1.18)) * (0.10 + on * (1.04 + 0.18 * under));
  if (uKind > 0.5 && uKind < 1.5) c += on * 0.10 * under;
  c = mix(c, vec3(0.93, 0.94, 0.95), (1.0 - exp(-vDist * 0.020)) * on);
  gl_FragColor = vec4(min(c * uExposure, 1.0), 1.0);
  #include <colorspace_fragment>
}
`;

/** The end wall. */
export const BACK_FRAG = /* glsl */ `
varying vec2 vUv;
varying vec3 vWorld;
varying vec3 vNormalW;
varying float vDist;
${LIGHT}
${FINISH}
void main() {
  vec3 wash = mix(vec3(0.34, 0.27, 0.16), vec3(0.28, 0.24, 0.52), smoothstep(0.9, 2.2, vWorld.y));
  vec3 c = wash * lamps(-vWorld.z) * 1.5 + vec3(0.02, 0.03, 0.08) * nightLight(vWorld, vec3(0.0, 0.0, 1.0));
  gl_FragColor = vec4(finish(c, vDist * 0.4), 1.0);
  #include <colorspace_fragment>
}
`;

/** Motes of dust that only show close to the camera. */
export const DUST_VERT = /* glsl */ `
uniform float uPixel;
uniform float uTime;
uniform vec3 uCam;
varying float vFade;
void main() {
  vec3 p = position;
  p.x += 0.05 * sin(uTime * 0.3 + position.y * 9.0);
  p.y += 0.04 * sin(uTime * 0.23 + position.x * 7.0);
  p.z = uCam.z - mod(uCam.z - p.z, 5.0);     // the cloud travels with the camera
  vec4 v = viewMatrix * vec4(p, 1.0);
  float d = length(v.xyz);
  vFade = smoothstep(0.35, 0.9, d) * smoothstep(4.6, 2.2, d);
  gl_PointSize = clamp(0.0065 / (uPixel * d), 1.0, 14.0);
  gl_Position = projectionMatrix * v;
}
`;

export const DUST_FRAG = /* glsl */ `
uniform float uStrength;
varying float vFade;
void main() {
  float a = pow(clamp(1.0 - length(gl_PointCoord - 0.5) * 2.0, 0.0, 1.0), 1.6);
  gl_FragColor = vec4(vec3(0.70, 0.80, 1.0) * a * vFade * uStrength, 1.0);
}
`;

/** Soft light sprite used for halos: additive, no depth write. */
export const HALO_FRAG = /* glsl */ `
uniform vec3 uColor;
uniform float uStrength;
varying vec2 vUv;
void main() {
  float d = length(vUv - 0.5) * 2.0;
  float a = pow(clamp(1.0 - d, 0.0, 1.0), 2.6);
  gl_FragColor = vec4(uColor * a * uStrength, 1.0);
}
`;
