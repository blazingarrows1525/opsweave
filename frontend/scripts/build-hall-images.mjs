/**
 * Turns openly licensed data-centre photographs into the textures used by the 3D hall
 * and the page photos. Run once, by hand, when an image needs to change:
 *
 *   node scripts/build-hall-images.mjs <folder with the originals>
 *
 * The originals are not committed. Sources and licences: public/photos/ATTRIBUTION.md.
 *
 * Both halls were shot straight down an aisle (one-point perspective), so every surface can be
 * flattened from its vanishing point: a point at height y and depth D on a wall X metres to the
 * side lands on pixel (vx + f*X/D, vy - f*y/D). The constants below were measured on the photos.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";

const src = process.argv[2];
if (!src) throw new Error("Pass the folder that holds the original photographs.");
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "public");
const hall = path.join(root, "hall");
const photos = path.join(root, "photos");
fs.mkdirSync(hall, { recursive: true });
fs.mkdirSync(photos, { recursive: true });
sharp.cache(false);

const LIN = Float32Array.from({ length: 256 }, (_, i) => {
  const c = i / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
});
const toSrgb = (l) => {
  const c = Math.min(1, Math.max(0, l));
  return 255 * (c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055);
};

async function load(file) {
  const { data, info } = await sharp(path.join(src, file)).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  return { data, w: info.width, h: info.height };
}

/** Resample `img` into a w*h image; `map(u, v)` returns the source pixel for each target point. */
function warp(img, w, h, map, ss = 3) {
  const data = Buffer.alloc(w * h * 3);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const sum = [0, 0, 0];
      for (let j = 0; j < ss; j++) {
        for (let i = 0; i < ss; i++) {
          const p = map((x + (i + 0.5) / ss) / w, (y + (j + 0.5) / ss) / h);
          const px = Math.min(img.w - 1.001, Math.max(0, p[0]));
          const py = Math.min(img.h - 1.001, Math.max(0, p[1]));
          const x0 = px | 0, y0 = py | 0, fx = px - x0, fy = py - y0;
          const a = (y0 * img.w + x0) * 3, b = a + img.w * 3;
          for (let c = 0; c < 3; c++) {
            sum[c] +=
              (LIN[img.data[a + c]] * (1 - fx) + LIN[img.data[a + 3 + c]] * fx) * (1 - fy) +
              (LIN[img.data[b + c]] * (1 - fx) + LIN[img.data[b + 3 + c]] * fx) * fy;
          }
        }
      }
      const o = (y * w + x) * 3;
      for (let c = 0; c < 3; c++) data[o + c] = toSrgb(sum[c] / (ss * ss));
    }
  }
  return { data, w, h };
}

/** Copy a clean area over a vendor badge or sticker, with soft edges. */
function patch(img, sx, sy, dx, dy, w, h, feather = 10) {
  const from = Buffer.from(img.data);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const a = Math.min(1, Math.min(x, y, w - 1 - x, h - 1 - y) / feather);
      const i = ((sy + y) * img.w + sx + x) * 3, o = ((dy + y) * img.w + dx + x) * 3;
      for (let c = 0; c < 3; c++) img.data[o + c] = from[i + c] * a + img.data[o + c] * (1 - a);
    }
  }
}

/** Mix `b` over `a` where the photo frame cut `a` off. `edge(u, v)` is 0 (keep a) to 1 (use b). */
function fill(a, b, edge) {
  for (let y = 0; y < a.h; y++) {
    for (let x = 0; x < a.w; x++) {
      const k = edge((x + 0.5) / a.w, (y + 0.5) / a.h);
      if (k <= 0) continue;
      const o = (y * a.w + x) * 3;
      for (let c = 0; c < 3; c++) a.data[o + c] = a.data[o + c] * (1 - k) + b.data[o + c] * k;
    }
  }
}

/** Remove slow brightness changes so a repeated tile does not show its period. */
async function flatten(img, strength) {
  const blur = await sharp(img.data, { raw: { width: img.w, height: img.h, channels: 3 } })
    .resize(48, 48, { fit: "fill" }).blur(6).resize(img.w, img.h, { fit: "fill", kernel: "cubic" }).raw().toBuffer();
  const mean = [0, 0, 0];
  for (let i = 0; i < blur.length; i++) mean[i % 3] += blur[i] / (img.w * img.h);
  for (let i = 0; i < blur.length; i++) {
    img.data[i] = Math.min(255, img.data[i] * (1 - strength + (strength * mean[i % 3]) / Math.max(8, blur[i])));
  }
}

async function save(img, name, { width, quality = 80 } = {}) {
  let s = sharp(img.data, { raw: { width: img.w, height: img.h, channels: 3 } });
  if (width) s = s.resize(width);
  const info = await s.webp({ quality, effort: 6 }).toFile(path.join(hall, name));
  console.log("hall/" + name, `${info.width}x${info.height}`, Math.round(info.size / 1024) + " KB");
}
const clamp01 = (x) => Math.min(1, Math.max(0, x));

// ---------------------------------------------------------------- dark hall (Sierra)
{
  const img = await load("sierra.jpg");
  const vx = 2758, vy = 1583, f = 2600;
  // Cabinet edges are evenly spaced in 1/(distance from the vanishing point).
  const side = {
    l: { s: -1, start: 7.587e-4, step: 2.334e-4, top: 0.668, bottom: 1.5455 },
    r: { s: 1, start: 7.315e-4, step: 2.36e-4, top: 0.652, bottom: 1.53 },
  };
  for (const [name, k] of Object.entries(side)) {
    const cabinet = (n) => (u, v) => {
      const t = 1 / (k.start + (n + u - 2) * k.step);
      return [vx + k.s * t, vy + (-k.top + v * (k.top + k.bottom)) * t];
    };
    const door = warp(img, 640, 2336, cabinet(1));
    const next = warp(img, 640, 2336, cabinet(2));
    const first = cabinet(1);
    fill(door, next, (u, v) => clamp01((first(u, v)[1] - 3480) / 110));
    if (name === "l") patch(door, 14, 305, 62, 158, 134, 78);
    else patch(door, 268, 165, 438, 163, 128, 66);
    await save(door, `door-${name}.webp`, { quality: 78 });
  }
  const top = 4.6 - (148 / 1300) * 2.7, bottom = 4.6 - (1046 / 1300) * 2.7;
  const floor = warp(img, 1024, 1024, (u, v) => {
    const x = -0.945 + u * 1.882;
    const d = top + v * (bottom - top) - 0.0197 * x; // the right-hand side sits about 1 degree lower
    return [vx + (f * x) / d, vy + (f * 1.47) / d];
  });
  await flatten(floor, 0.85);
  await save(floor, "floor.webp", { quality: 74 });
  const ceiling = warp(img, 1280, 672, (u, v) => {
    const x = Math.max(-2.27, Math.min(2.22, -2.3 + u * 4.6)), d = 2.871 + v * 2.403;
    return [vx + (f * x) / d, vy - (f * 1.55) / d];
  });
  await save(ceiling, "ceiling.webp", { quality: 82 });
  const endL = warp(img, 384, 1792, (u, v) => [u * 728, 216 + v * 3412], 2);
  await save(endL, "end-l.webp", { quality: 80 });
  const endR = warp(img, 384, 1792, (u, v) => [4785 + u * 655, 205 + v * 1500], 2); // above the vendor logo
  await save(endR, "end-r.webp", { quality: 80 });
}

// ---------------------------------------------------------------- drive shelves (NOIRLab)
{
  const img = await load("noirlab-drives.jpg");
  const at = (x, y) => {
    const px = 3961 - 1 / (2.49e-4 + (x / 2400) * 4.255e-4);
    return [px, 1216 + (-0.36 + (y / 1700) * 0.76) * (3961 - px)];
  };
  const A = 318, B = 878; // top of the two shelves in the flattened strip
  const lit = [[A, 286], [A, 384], [A, 484], [A, 584], [A, 682], [A, 802], [A, 902], [A, 1002], [A, 1104], [B, 186], [B, 284], [B, 478], [B, 798], [B, 896], [B, 1000], [B, 1100]];
  const cells = [...lit.map(([y, x]) => [y, x, 98]), [A, 1202, 98], [A, 1300, 98], [B, 655, 112], [B, 655, 112]];
  const cw = 80, ch = 456;
  const atlas = { data: Buffer.alloc(cells.length * cw * ch * 3), w: cells.length * cw, h: ch };
  cells.forEach(([y0, x0, w], n) => {
    const cell = warp(img, cw, ch, (u, v) => at(x0 + u * w, y0 + v * 560), 2);
    for (let y = 0; y < ch; y++) cell.data.copy(atlas.data, (y * atlas.w + n * cw) * 3, y * cw * 3, (y + 1) * cw * 3);
  });
  await save(atlas, "drives.webp", { quality: 80 }); // cells 0-15 lit, 16-17 dark, 18-19 the red slot
}

// ---------------------------------------------------------------- white hall (Amravati)
{
  const img = await load("amravati.jpg");
  const vx = 3018, vy = 2036, f = 2737;
  const cabinet = (n) => (u, v) => {
    const t = 1 / (6.25e-4 + (n + u - 2) * 3.487e-4);
    return [vx - t, vy + (-1.19 + v * 3.339) * t];
  };
  const door = warp(img, 640, 2336, cabinet(2));
  const third = cabinet(3);
  const next = warp(img, 640, 2336, (u, v) => third((165 + (u * 640 - 106) / 1.114) / 640, v));
  const first = cabinet(2);
  fill(door, next, (u, v) => clamp01((first(u, v)[1] - 3850) / 110));
  patch(door, 178, 62, 300, 2, 150, 58, 6); // cabinet number and maker's oval
  patch(door, 178, 62, 80, 26, 70, 40, 6); // rating label
  patch(door, 66, 960, 66, 868, 74, 76); // certification sticker
  await save(door, "white-door.webp", { quality: 76 });
  const tile = (x0, x1, d0, d1) => (u, v) => {
    const x = x0 + u * (x1 - x0), d = d0 + v * (d1 - d0);
    return [vx + (f * x) / d, vy + (f * 1.35) / d];
  };
  const depth = (y) => 4.6 - (y / 1500) * 2.7, across = (x) => -0.72 + (x / 1000) * 1.44;
  const plain = warp(img, 512, 512, tile(across(62), across(486), depth(893), depth(1238)));
  const grille = warp(img, 512, 512, tile(across(62), across(486), depth(549), depth(893)));
  await flatten(plain, 0.8);
  const both = { data: Buffer.alloc(1024 * 512 * 3), w: 1024, h: 512 };
  for (let y = 0; y < 512; y++) {
    plain.data.copy(both.data, y * 1024 * 3, y * 512 * 3, (y + 1) * 512 * 3);
    grille.data.copy(both.data, (y * 1024 + 512) * 3, y * 512 * 3, (y + 1) * 512 * 3);
  }
  await save(both, "white-floor.webp", { quality: 78 });
  const plaster = warp(img, 256, 256, (u, v) => [2590 + u * 115, 130 + v * 280], 2);
  await flatten(plaster, 0.9);
  await save(plaster, "white-ceiling.webp", { quality: 80 });
}

// ---------------------------------------------------------------- page photos
const pages = ["fermilab", "discover", "noirlab-blue", "noirlab-mixed", "noirlab-rack", "noirlab-drives", "wikimedia-bays", "suiren2", "tryton", "fibre-spin"];
for (const name of pages) {
  const file = path.join(src, `${name}.jpg`);
  const big = await sharp(file).resize({ width: 1600, withoutEnlargement: true }).webp({ quality: 74, effort: 6 }).toFile(path.join(photos, `${name}.webp`));
  const small = await sharp(file).resize({ width: 640, height: 420, fit: "cover" }).webp({ quality: 70, effort: 6 }).toFile(path.join(photos, `${name}-card.webp`));
  console.log("photos/" + name, `${big.width}x${big.height}`, Math.round(big.size / 1024) + " KB, card", Math.round(small.size / 1024) + " KB");
}
