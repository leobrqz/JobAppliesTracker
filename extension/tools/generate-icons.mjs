// Generates the extension toolbar icons as PNGs using only Node built-ins.
// Brand: JobAppliesTracker — rounded mint tile (#68e2bf) with a dark mountain mark (#0b2724),
// matching frontend/apps/web/app/icon.svg.
import { deflateSync } from "node:zlib";
import { writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT = join(__dirname, "..", "icons");

// ---- CRC32 (PNG requires it) ----
const CRC_TABLE = new Int32Array(256);
for (let n = 0; n < 256; n++) {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  CRC_TABLE[n] = c;
}
function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body), 0);
  return Buffer.concat([len, body, crc]);
}
function encodePNG(width, height, rgba) {
  const sig = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 6; // color type RGBA
  // rows with filter byte 0
  const raw = Buffer.alloc((width * 4 + 1) * height);
  let p = 0;
  for (let y = 0; y < height; y++) {
    raw[p++] = 0;
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      raw[p++] = rgba[i];
      raw[p++] = rgba[i + 1];
      raw[p++] = rgba[i + 2];
      raw[p++] = rgba[i + 3];
    }
  }
  const idat = deflateSync(raw, { level: 9 });
  return Buffer.concat([
    sig,
    chunk("IHDR", ihdr),
    chunk("IDAT", idat),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

// ---- geometry ----
const BG = [0x68, 0xe2, 0xbf, 0xff]; // mint
const FG = [0x0b, 0x27, 0x24, 0xff]; // dark teal-ish navy
// Mountain range from icon.svg, in a 36x36 space.
const POLYS = [
  [[6, 22], [16, 7], [22, 7], [12, 22]],
  [[12, 28], [26, 7], [31, 7], [17, 28]],
  [[26, 28], [34, 16], [34, 24], [31, 28]],
];

function insidePoly(px, py, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function render(size) {
  const S = 36; // design space
  const PAD = size * (3.5 / 36); // padding so the badge floats inside the tile
  const radius = size * (10 / 36);
  const rgba = new Uint8ClampedArray(size * size * 4);
  const SS = 3; // supersampling per axis
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      let r = 0, g = 0, b = 0, a = 0;
      for (let sy = 0; sy < SS; sy++) {
        for (let sx = 0; sx < SS; sx++) {
          const fx = x + (sx + 0.5) / SS;
          const fy = y + (sy + 0.5) / SS;
          // rounded-rect test
          let inside = false;
          const nearLeft = fx < radius, nearRight = fx > size - radius;
          const nearTop = fy < radius, nearBottom = fy > size - radius;
          if (nearLeft && nearTop) inside = (fx - radius) ** 2 + (fy - radius) ** 2 <= radius * radius;
          else if (nearLeft && nearBottom) inside = (fx - radius) ** 2 + (fy - (size - radius)) ** 2 <= radius * radius;
          else if (nearRight && nearTop) inside = (fx - (size - radius)) ** 2 + (fy - radius) ** 2 <= radius * radius;
          else if (nearRight && nearBottom) inside = (fx - (size - radius)) ** 2 + (fy - (size - radius)) ** 2 <= radius * radius;
          else inside = true;
          if (!inside) continue;
          // map to design space in the padded area
          const dx = ((fx - PAD) / (size - 2 * PAD)) * S;
          const dy = ((fy - PAD) / (size - 2 * PAD)) * S;
          let fg = false;
          for (const poly of POLYS) if (insidePoly(dx, dy, poly)) { fg = true; break; }
          const [cr, cg, cb, ca] = fg ? FG : BG;
          r += cr * ca; g += cg * ca; b += cb * ca; a += ca * 255;
        }
      }
      const n = SS * SS;
      const idx = (y * size + x) * 4;
      if (a === 0) { rgba[idx + 3] = 0; continue; }
      rgba[idx] = r / n / 255;
      rgba[idx + 1] = g / n / 255;
      rgba[idx + 2] = b / n / 255;
      rgba[idx + 3] = a / n;
    }
  }
  return encodePNG(size, size, rgba);
}

mkdirSync(OUT, { recursive: true });
for (const size of [16, 32, 48, 128]) {
  const png = render(size);
  const file = join(OUT, `icon${size}.png`);
  writeFileSync(file, png);
  console.log(`wrote ${file} (${png.length} bytes)`);
}
