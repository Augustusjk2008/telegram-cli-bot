import { reach } from "../girls/reach";
import type { Figure } from "../girls/figure";
import type { Look, Prop } from "../girls/girl";
import { thing as layersOf } from "../girls/things";
import type { Art, Layer } from "../girls/mesh";
import { PATTERN } from "../girls/pattern";
import { FLOATS, KIND, type Batch } from "./batch";
import { penFor, rgb, type Canvas, type Drawing, type Finish, type Tile } from "./card";

/*
 * The stage without a graphics card: the same boxes and girls on a plain canvas. A girl is made here
 * pixel by pixel out of her bent parts, as girls/bend.ts lets the card do it, and gets her finish as
 * in shaders.ts. That takes some milliseconds, so she is only made anew when she has changed.
 */
const [ACROSS, DOWN, TAU] = [2048, 2048, Math.PI * 2];
/** Two of the four numbers of a colour, with room above each to calculate with both at once. */
const [PAIR, HALVES] = [0xff00ff, 0x800080];
const { min, max, floor, ceil, sqrt, abs, imul } = Math;
const seen = new Map<number, string>();
function css(c: number) {
  let s = seen.get(c);
  if (!s) {
    s = `rgba(${c & 255},${c >>> 8 & 255},${c >>> 16 & 255},${(c >>> 24 & 255) / 255})`;
    if (seen.size > 4096) seen.clear();
    seen.set(c, s);
  }
  return s;
}
const clamp = (v: number, a: number, b: number) => min(b, max(a, v));
const ss = (a: number, b: number, x: number) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
/** Two of the four colours of four neighbours, by the part that each of them has in it, and of two copies. The parts are 256 together. */
const four = (p: number, q: number, r: number, s: number, a: number, b: number, c: number, d: number) => imul(p & PAIR, a) + imul(q & PAIR, b) + imul(r & PAIR, c) + imul(s & PAIR, d) + HALVES >>> 8 & PAIR;
const two = (p: number, q: number, a: number, b: number) => imul(p, a) + imul(q, b) + HALVES >>> 8 & PAIR;
const packed = (r: number, g: number, b: number, a: number) => (a * 255 + 0.5) << 24 | (b * 255 + 0.5) << 16 | (g * 255 + 0.5) << 8 | (r * 255 + 0.5);

/** The pixels of a painting and its smaller copies, one behind the other and each with an empty rim; `wide` is a row of each, `from` its first pixel. */
type Painting = { data: Int32Array; wide: number[]; from: number[]; size: readonly [number, number] };

/** One row of a copy: every pixel is the mean of four. */
function halve(data: Int32Array, from: number, row: number, to: number, count: number) {
  for (let i = from, at = to; at < to + count; i += 2, at += 1) {
    const p = data[i], q = data[i + 1], r = data[i + row], s = data[i + row + 1];
    if (p | q | r | s) data[at] = ((p & PAIR) + (q & PAIR) + (r & PAIR) + (s & PAIR) + 0x20002 >>> 2 & PAIR) | ((p >>> 8 & PAIR) + (q >>> 8 & PAIR) + (r >>> 8 & PAIR) + (s >>> 8 & PAIR) + 0x20002 >>> 2 & PAIR) << 8;
  }
}

/** Colours are multiplied by their alpha, or the clear ones would shine through at the edges. Every copy is half as large as the one before. */
function copies(image: ImageBitmap): Painting {
  const { width: w, height: h } = image;
  const ctx = Object.assign(document.createElement("canvas"), { width: w, height: h }).getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(image, 0, 0);
  const own = new Int32Array(ctx.getImageData(0, 0, w, h).data.buffer), sizes = [[w, h]];
  // The first row is empty in every painting. A browser that hides the pixels from pages hands out noise instead: then rather nobody than that.
  if (own.subarray(0, w).some((c) => c >>> 24)) own.fill(0);
  while (min(...sizes.at(-1)!) > 16) sizes.push(sizes.at(-1)!.map((one) => ceil(one / 2)));
  const wide = sizes.map(([one]) => one + 2), from: number[] = [];
  let length = 0;
  sizes.forEach(([, high], n) => { from.push(length + wide[n] + 1); length += wide[n] * (high + 2); });
  const data = new Int32Array(length);
  for (let i = 0; i < own.length; i += 1) {
    const c = own[i], a = c >>> 24;
    if (a) data[from[0] + i + (i / w | 0) * 2] = a === 255 ? c : a << 24 | ((c >>> 16 & 255) * a + 127) / 255 << 16 | ((c >>> 8 & 255) * a + 127) / 255 << 8 | ((c & 255) * a + 127) / 255;
  }
  for (let n = 1; n < sizes.length; n += 1) for (let y = 0; y < sizes[n][1]; y += 1) halve(data, from[n - 1] + y * 2 * wide[n - 1], wide[n - 1], from[n] + y * wide[n], sizes[n][0]);
  return { data, wide, from, size: [w, h] };
}

/** How much of a painting is at a point of it, from 0 to 1, read in its copy `n`. */
function alphaAt({ data, wide, from }: Painting, n: number, u: number, v: number) {
  const x = u / (1 << n) - 0.5, y = v / (1 << n) - 0.5, i = from[n] + floor(y) * wide[n] + floor(x), fx = x - floor(x), fy = y - floor(y);
  const upper = (data[i] >>> 24) * (1 - fx) + (data[i + 1] >>> 24) * fx, lower = (data[i + wide[n]] >>> 24) * (1 - fx) + (data[i + wide[n] + 1] >>> 24) * fx;
  return (upper * (1 - fy) + lower * fy) / 255;
}

/** `count` points round a pixel, `far` pixels away: where each begins to read in rows so `wide`, and how much it takes from four pixels there. */
function ring(count: number, far: number, wide: number, turn = 0) {
  const at = new Int32Array(count), part = new Float32Array(count * 4);
  for (let i = 0; i < count; i += 1) {
    const a = i * TAU / count + turn, [x, y] = [Math.cos(a) * far, Math.sin(a) * far], [u, v] = [x - floor(x), y - floor(y)];
    at[i] = floor(y) * wide + floor(x);
    part.set([(1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v], i * 4);
  }
  return { at, part };
}
const read = (plane: Float32Array, at: number, { part }: ReturnType<typeof ring>, i: number, wide: number) =>
  plane[at] * part[i * 4] + plane[at + 1] * part[i * 4 + 1] + plane[at + wide] * part[i * 4 + 2] + plane[at + wide + 1] * part[i * 4 + 3];

function shape(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  if (r <= 0) { ctx.rect(x, y, w, h); return; }
  const q = Math.min(r, w / 2, h / 2);
  ctx.moveTo(x + q, y);
  ctx.arcTo(x + w, y, x + w, y + h, q); ctx.arcTo(x + w, y + h, x, y + h, q);
  ctx.arcTo(x, y + h, x, y, q); ctx.arcTo(x, y, x + w, y, q);
  ctx.closePath();
}

export class Flat implements Drawing {
  readonly slow = true;
  readonly lost = false;
  /** What every browser can do. */
  readonly limit = 16384;
  fine = 1;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly tiles = document.createElement("canvas");
  private readonly tctx: CanvasRenderingContext2D;
  private readonly runsCanvas = document.createElement("canvas");
  private rctx: CanvasRenderingContext2D | null = null;
  private readonly pictures = new Map<Art, ImageBitmap | Painting>();
  private readonly shelves: { x: number; y: number; h: number }[] = [];
  private readonly spare: Tile[] = [];
  private width = 0;
  private height = 0;
  /** The girl who is being made, `wide` pixels to a row and with an empty rim, and what the finish reads of her: alpha, and brightness or the number of the part. */
  private body = new Int32Array(0);
  private alphas = new Float32Array(0);
  private lights = new Float32Array(0);
  private corners = new Float64Array(0);
  private readonly own = new Float64Array(3);
  private wide = 0;
  private high = 0;
  private sheet = new ImageData(1, 1);
  private fill = "";
  private stroke = "";
  private line = 0;
  private alpha = 1;

  constructor(private readonly canvas: Canvas) {
    const ctx = (canvas as HTMLCanvasElement).getContext("2d", { alpha: true });
    if (!ctx) throw new Error("2D is missing");
    this.ctx = ctx;
    this.tiles.width = ACROSS; this.tiles.height = DOWN;
    this.tctx = this.tiles.getContext("2d", { willReadFrequently: true })!;
  }

  load(art: Art, image: ImageBitmap) { this.pictures.set(art, image); }
  holds(art: Art) { return this.pictures.has(art); }
  has(look: Look) { return look.pictures.every((art) => this.pictures.has(art)); }
  runs(w: number, h: number) {
    this.runsCanvas.width = w; this.runsCanvas.height = h;
    this.rctx = this.runsCanvas.getContext("2d")!;
  }
  write(page: Canvas, x: number, y: number, w: number, h: number) {
    this.rctx?.clearRect(x, y, w, h);
    this.rctx?.drawImage(page as CanvasImageSource, 0, 0, w, h, x, y, w, h);
  }

  private take(w: number, h: number): Tile | null {
    const [wide, high] = [Math.ceil(w / 32) * 32, Math.ceil(h / 32) * 32];
    const old = this.spare.findIndex((tile) => tile.wide === wide && tile.high === high);
    if (old >= 0) return this.spare.splice(old, 1)[0];
    let shelf = this.shelves.find((item) => item.h === high && item.x + wide <= ACROSS);
    if (!shelf) {
      const y = (this.shelves.at(-1)?.y ?? 0) + (this.shelves.at(-1)?.h ?? 0);
      if (y + high > DOWN || wide > ACROSS) {
        const loose = this.spare.findIndex((tile) => tile.wide >= wide && tile.high >= high);
        return loose >= 0 ? this.spare.splice(loose, 1)[0] : null;
      }
      this.shelves.push(shelf = { x: 0, y, h: high });
    }
    const tile: Tile = { x: shelf.x, y: shelf.y, wide, high, w: 0, h: 0, left: 0, top: 0, u0: 0, v0: 0, u1: 0, v1: 0 };
    shelf.x += wide;
    return tile;
  }
  give(tile: Tile | null) { if (tile) this.spare.push(tile); }
  sweep() { this.shelves.length = 0; this.spare.length = 0; this.tctx.clearRect(0, 0, ACROSS, DOWN); }

  // ------------------------------------------------------------------ girls and things

  press(tile: Tile | null, girl: Figure, k: number, dx: number, dy: number, look: Finish): Tile | null {
    const { squash } = girl.q;
    return this.print(tile, reach(girl), girl.m * k / sqrt(squash), k * squash, dx, dy, look, girl.look, girl.parts(), girl.desk);
  }

  thing(tile: Tile | null, look: Look, prop: Prop, k: number, wide: number, finish: Finish): Tile | null {
    return this.print(tile, [-wide, -wide, wide, wide], k, k, 0, 0, finish, look, layersOf(look.puppet, prop));
  }

  private print(tile: Tile | null, [a, y0, b, y1]: readonly [number, number, number, number], kx: number, ky: number, dx: number, dy: number, finish: Finish, look: Look, layers: readonly Layer[], cut = false): Tile | null {
    const [x0, x1] = kx < 0 ? [b, a] : [a, b];
    const edge = ceil(this.fine * 1.5) + 1;
    const [left, top] = [floor(x0 * kx + dx) - edge, floor(y0 * ky + dy) - edge];
    const [w, h] = [min(ACROSS, ceil(x1 * kx + dx) + edge - left), min(DOWN, cut ? Math.round(y1 * ky + dy) - top : ceil(y1 * ky + dy) + edge - top)];
    if (!(w > 0 && h > 0)) return tile;
    let place = tile;
    if (!place || place.wide < w || place.high < h) {
      this.give(place);
      place = this.take(max(w, tile?.wide ?? 0), max(h, tile?.high ?? 0));
      if (!place) return null;
    }
    const { x, y } = place;
    Object.assign(place, { w, h, left, top, u0: x / ACROSS, v0: y / DOWN, u1: (x + w) / ACROSS, v1: (y + h) / DOWN });
    // The finish looks for her edge some pixels away, also beyond the tile.
    const rim = ceil(this.fine * 3.2) + 2;
    this.wide = w + rim * 2; this.high = h + rim * 2;
    const size = this.wide * this.high;
    if (this.body.length < size) { this.body = new Int32Array(size); this.alphas = new Float32Array(size); this.lights = new Float32Array(size); }
    this.body.fill(0, 0, size);
    const pattern = finish.ghost > 0;
    for (const layer of layers) this.lay(layer, look, kx, ky, dx - left + rim, dy - top + rim, pattern);
    if (this.sheet.width < w || this.sheet.height < h) this.sheet = new ImageData(max(w, this.sheet.width), max(h, this.sheet.height));
    const to = new Int32Array(this.sheet.data.buffer), pen = penFor(this.fine, ky);
    if (pattern) this.draft(to, w, h, rim, pen, finish);
    else this.shade(to, w, h, rim, pen, finish);
    this.tctx.putImageData(this.sheet, x, y, 0, 0, w, h);
    return place;
  }

  /** A painting is read when somebody is made of it for the first time. */
  private painting(art: Art): Painting | null {
    const known = this.pictures.get(art);
    if (!known) return null;
    if ("data" in known) return known;
    const made = copies(known);
    this.pictures.set(art, made);
    return made;
  }

  /** Lays one bent part over what is there already, painted or as it is in her `pattern`. */
  private lay({ mesh, mask, tint = {}, sort = "skin" }: Layer, look: Look, kx: number, ky: number, ox: number, oy: number, pattern: boolean) {
    if (pattern && sort === "none") return;
    const art = look.pictures[mesh.picture] ?? look.pictures[0], from = this.painting(art), cutter = mask && mesh.mask ? this.painting(look.pictures[mask === "own" ? 0 : 1]) : null;
    if (!from) return;
    const { corners: count, index, out, uv } = mesh, { body, wide, high } = this, { data } = from;
    const { light = 1, alpha = 1 } = tint, flat = tint.flat ? rgb(tint.flat) : null, outfit = tint.cloth && look.outfit;
    const [dr, dg, db] = flat ?? tint.gain ?? [1, 1, 1], [cloth, trim] = outfit ? [rgb(outfit.cloth), rgb(outfit.trim)] : [null, null];
    const told = pattern ? PATTERN[sort] : undefined, plain = !pattern && !cutter && !flat && !tint.gain && !cloth && light === 1 && alpha === 1;
    // Where each corner lies: on her, in the painting, and in that of what cuts it off.
    if (this.corners.length < count * 6) this.corners = new Float64Array(count * 6);
    const c = this.corners, shift = mesh.shared ? 2 : 0;
    for (let i = 0, j = 0; i < count * 2; i += 2, j += 6) {
      c[j] = out[i] * kx + ox; c[j + 1] = out[i + 1] * ky + oy;
      c[j + 2] = clamp(uv[i] - shift, 0, 1) * from.size[0]; c[j + 3] = clamp(uv[i + 1], 0, 1) * from.size[1];
      if (cutter) { c[j + 4] = clamp(mesh.mask![i], 0, 1) * cutter.size[0]; c[j + 5] = clamp(mesh.mask![i + 1], 0, 1) * cutter.size[1]; }
    }
    // The card takes a painting that is a little finer than the size asks for; so small girls stay sharp.
    const spread = (n: number) => {
      let sum = 0;
      for (let t = 0; t < index.length; t += 3) { const p = index[t] * 6, q = index[t + 1] * 6, r = index[t + 2] * 6; sum += abs((c[q + n] - c[p + n]) * (c[r + n + 1] - c[p + n + 1]) - (c[r + n] - c[p + n]) * (c[q + n + 1] - c[p + n + 1])); }
      return sum;
    };
    const space = spread(0) || 1, finer = (n: number, most: number) => clamp(Math.log2(spread(n) / space * 0.49 + 1e-6) / 2, 0, most);
    const scale = finer(2, from.wide.length - 1.001), cutCopy = cutter ? floor(finer(4, cutter.wide.length - 1) + 0.5) : 0;
    const copy = floor(scale), more = floor((scale - copy) * 256 + 0.5), less = 256 - more, unit = 65536 / (1 << copy);
    const w0 = from.wide[copy], w1 = from.wide[copy + 1], at0 = from.from[copy], at1 = from.from[copy + 1];
    for (let t = 0; t < index.length; t += 3) {
      let p = index[t] * 6, q = index[t + 1] * 6, r = index[t + 2] * 6, s = p;
      if (c[q + 1] < c[p + 1]) { s = p; p = q; q = s; }
      if (c[r + 1] < c[p + 1]) { s = p; p = r; r = s; }
      if (c[r + 1] < c[q + 1]) { s = q; q = r; r = s; }
      const first = max(0, ceil(c[p + 1] - 0.5)), last = min(high, ceil(c[r + 1] - 0.5));
      if (first >= last) continue;
      const px = c[p], py = c[p + 1], qx = c[q] - px, qy = c[q + 1] - py, rx = c[r] - px, ry = c[r + 1] - py, area = qx * ry - rx * qy;
      if (abs(area) < 1e-6) continue;
      const u0 = c[p + 2], v0 = c[p + 3], qu = c[q + 2] - u0, qv = c[q + 3] - v0, ru = c[r + 2] - u0, rv = c[r + 3] - v0, per = unit / area;
      const ux = (qu * ry - ru * qy) * per, uy = (ru * qx - qu * rx) * per, vx = (qv * ry - rv * qy) * per, vy = (rv * qx - qv * rx) * per, stepU = ux | 0, stepV = vx | 0;
      // Neighbours walk along the same edge from the same end, so every pixel belongs to exactly one of them.
      const long = rx / ry, upper = qx / qy, lower = (c[r] - c[q]) / (c[r + 1] - c[q + 1]);
      for (let y = first; y < last; y += 1) {
        const dy = y + 0.5 - py, one = px + dy * long, other = dy < qy ? px + dy * upper : c[q] + (y + 0.5 - c[q + 1]) * lower;
        const start = max(0, ceil(min(one, other) - 0.5)), end = min(wide, ceil(max(one, other) - 0.5)), dx = start + 0.5 - px;
        let u = u0 * unit + dx * ux + dy * uy | 0, v = v0 * unit + dx * vx + dy * vy | 0;
        for (let at = y * wide + start, stop = y * wide + end; at < stop; at += 1, u += stepU, v += stepV) {
          // Four pixels of the smaller copy and four of the larger one, two colours at a time.
          let x = (u >> 1) - 32768, z = (v >> 1) - 32768, i = at1 + (z >> 16) * w1 + (x >> 16), fx = x >> 12 & 15, fz = z >> 12 & 15;
          let p0 = data[i], p1 = data[i + 1], p2 = data[i + w1], p3 = data[i + w1 + 1];
          if (!(p0 | p1 | p2 | p3)) continue;
          let d = fx * fz, b = (fx << 4) - d, e = (fz << 4) - d, a = 256 - b - d - e;
          let rb = four(p0, p1, p2, p3, a, b, e, d), ga = four(p0 >>> 8, p1 >>> 8, p2 >>> 8, p3 >>> 8, a, b, e, d);
          x = u - 32768; z = v - 32768; i = at0 + (z >> 16) * w0 + (x >> 16); fx = x >> 12 & 15; fz = z >> 12 & 15;
          p0 = data[i]; p1 = data[i + 1]; p2 = data[i + w0]; p3 = data[i + w0 + 1];
          d = fx * fz; b = (fx << 4) - d; e = (fz << 4) - d; a = 256 - b - d - e;
          rb = two(four(p0, p1, p2, p3, a, b, e, d), rb, less, more); ga = two(four(p0 >>> 8, p1 >>> 8, p2 >>> 8, p3 >>> 8, a, b, e, d), ga, less, more);
          let cover = ga >>> 16;
          if (!cover) continue;
          if (!plain) {
            let strong = alpha;
            if (cutter) {
              // How far the pixel lies towards the second and the third corner.
              const right = at % wide + 0.5 - px, toQ = (right * ry - dy * rx) / area, toR = (dy * qx - right * qy) / area, rest = 1 - toQ - toR;
              strong *= ss(0.35, 0.65, alphaAt(cutter, cutCopy, c[p + 4] * rest + c[q + 4] * toQ + c[r + 4] * toR, c[p + 5] * rest + c[q + 5] * toQ + c[r + 5] * toR));
            }
            let red = rb & 255, green = ga & 255, blue = rb >>> 16;
            if (pattern && !told) {
              // Ink lies on whatever part is there.
              const under = body[at], ink = (sort === "ink" ? cover : cover - red * 0.3 - green * 0.59 - blue * 0.11) * strong;
              body[at] = under & 0xff00ffff | min(255, (under >>> 16 & 255) + ink + 0.5) << 16;
              continue;
            }
            if (told) { red = told[0] * cover; green = told[1] * cover; blue = 0; }
            else if (flat) { red = dr * cover; green = dg * cover; blue = db * cover; }
            else if (tint.gain) { red = min(red * dr, cover); green = min(green * dg, cover); blue = min(blue * db, cover); }
            else if (cloth && trim && cover > 2) {
              const most = max(red, green, blue) / cover, rich = (most - min(red, green, blue) / cover) / max(most, 0.01), grey = red * 0.3 + green * 0.59 + blue * 0.11;
              const isTrim = ss(0.5, 0.62, rich) * ss(0.5, 0.66, most), isCloth = ss(0.5, 0.36, most) * (1 - isTrim), own = (1 - isCloth) * (1 - isTrim);
              const inCloth = grey * 4.6 * isCloth * (1 - isTrim), inTrim = grey * 1.75 * isTrim;
              red = min(red * own + cloth[0] * inCloth + trim[0] * inTrim, cover);
              green = min(green * own + cloth[1] * inCloth + trim[1] * inTrim, cover);
              blue = min(blue * own + cloth[2] * inCloth + trim[2] * inTrim, cover);
            }
            const lit = told ? strong : light * strong;
            cover = cover * strong + 0.5 | 0;
            if (!cover) continue;
            rb = (blue * lit + 0.5) << 16 | (red * lit + 0.5); ga = cover << 16 | (green * lit + 0.5);
          }
          if (cover < 255) {
            const under = body[at], rest = 255 - cover, l = imul(under & PAIR, rest) + HALVES, h = imul(under >>> 8 & PAIR, rest) + HALVES;
            rb += l + (l >>> 8 & PAIR) >>> 8 & PAIR; ga += h + (h >>> 8 & PAIR) >>> 8 & PAIR;
          }
          body[at] = rb | ga << 8;
        }
      }
    }
  }

  /** What `drawn` in FINISH_FRAGMENT does with every pixel of her pattern; see there. One look at each has to do here, and nothing glides, so she is either painted or drawn. */
  private draft(to: Int32Array, w: number, h: number, rim: number, fine: number, { dark, pen, paper }: Finish) {
    const { body, alphas, lights: numbers, wide, high } = this, across = this.sheet.width;
    for (let i = 0; i < wide * high; i += 1) { alphas[i] = (body[i] >>> 24) / 255; numbers[i] = (body[i] >>> 8 & 255) / 255; }
    const [nearAt, farAt] = [ring(8, 0.85 * fine, wide), ring(8, 1.5 * fine, wide)];
    for (let y = 0; y < h; y += 1) for (let x = 0, at = (y + rim) * wide + rim, o = y * across; x < w; x += 1, at += 1, o += 1) {
      const c = body[at], a0 = (c >>> 24) / 255;
      if (!a0) { to[o] = 0; continue; }
      const own = numbers[at] / a0;
      let inner = 1, low = own, most = own, sum = own;
      for (let i = 0; i < 8; i += 1) {
        inner = min(inner, read(alphas, at + farAt.at[i], farAt, i, wide));
        const a = read(alphas, at + nearAt.at[i], nearAt, i, wide), part = a > 0.5 ? read(numbers, at + nearAt.at[i], nearAt, i, wide) / a : own;
        low = min(low, part); most = max(most, part); sum += part;
      }
      const apart = most - low, seam = ss(0.04, 0.08, apart) * (1 - ss(0.1, 0.4, abs(sum / 9 - (most + low) / 2) / max(apart, 0.01)));
      const tone = (c & 255) / 255 / a0, face = (c >>> 16 & 255) / 255, wash = dark ? a0 * (0.74 - sqrt(tone) * 0.59) * (1 - face * 0.9) : max(face * 0.8, a0 * (0.05 + tone * 0.19));
      const ink = min(1, max(a0 * ss(0.1, 0.62, a0 - inner) * 0.9, a0 * seam * 0.62, wash));
      to[o] = packed(paper[0] + (pen[0] - paper[0]) * ink, paper[1] + (pen[1] - paper[1]) * ink, paper[2] + (pen[2] - paper[2]) * ink, a0);
    }
  }

  /** What FINISH_FRAGMENT does with every pixel of her paint; see there. The colours it leaves are not multiplied by alpha. */
  private shade(to: Int32Array, w: number, h: number, rim: number, fine: number, { finish, dark, rim: lined = 0, pen, paper }: Finish) {
    const { body, alphas, lights, wide, high } = this, across = this.sheet.width;
    const whole = finish >= 0.95 && !lined, ground = paper[0] * 0.3 + paper[1] * 0.59 + paper[2] * 0.11;
    for (let i = 0; i < wide * high && !whole; i += 1) {
      const c = body[i];
      alphas[i] = (c >>> 24) / 255; lights[i] = ((c & 255) * 0.3 + (c >>> 8 & 255) * 0.59 + (c >>> 16 & 255) * 0.11) / 255;
    }
    const [nearAt, farAt] = [ring(8, 1.05 * fine, wide), ring(8, 2.6 * fine, wide, TAU / 16)];
    const reach = ceil(2.6 * fine) + 1;
    const worn = 1 - ss(0.36, 0.95, finish), printed = 1 - ss(0.3, 0.42, finish), age = 1 - ss(0, 0.36, finish), breath = (1 - age) ** 2 * 0.3;
    for (let y = 0; y < h; y += 1) for (let x = 0, at = (y + rim) * wide + rim, o = y * across, solid = 0; x < w; x += 1, at += 1, o += 1) {
      // Inside, where nothing near is clear, there is no edge to look for.
      let column = -1;
      for (let i = at + reach - reach * wide, last = at + reach + reach * wide; i <= last && !whole; i += wide) column &= body[i];
      solid = column >>> 24 === 255 ? solid + 1 : 0;
      const c = body[at], a0 = (c >>> 24) / 255;
      if (!a0) { to[o] = 0; continue; }
      const own = this.own;
      own[0] = (c & 255) / 255 / a0; own[1] = (c >>> 8 & 255) / 255 / a0; own[2] = (c >>> 16 & 255) / 255 / a0;
      if (whole) { to[o] = a0 === 1 ? c : packed(own[0], own[1], own[2], a0); continue; }
      let inner = 1, nearLight = 0, farLight = 0, nearAlpha = 8, farAlpha = 8;
      for (let i = 0; i < 8; i += 1) { nearLight += read(lights, at + nearAt.at[i], nearAt, i, wide); farLight += read(lights, at + farAt.at[i], farAt, i, wide); }
      if (solid <= reach * 2) {
        nearAlpha = farAlpha = 0;
        for (let i = 0; i < 8; i += 1) {
          const n = read(alphas, at + nearAt.at[i], nearAt, i, wide), f = read(alphas, at + farAt.at[i], farAt, i, wide);
          inner = min(inner, n); nearAlpha += n; farAlpha += f;
        }
      }
      const l0 = lights[at] / a0, light = (lights[at] * 2 + nearLight) / (a0 * 2 + nearAlpha), around = (nearLight + farLight) / max(nearAlpha + farAlpha, 0.01);
      const edge = a0 * ss(0.1, 0.62, a0 - inner);
      const seam = lined ? edge * (1 - ss(0.12, 0.3, l0 - ground)) : 0;
      for (let n = 0; n < 3 && seam > 0; n += 1) own[n] += (paper[n] + (pen[n] - paper[n]) * lined - own[n]) * seam;
      const line = a0 * ss(0.05, 0.26, (around - l0 * 0.75 - light * 0.25) / max(around, 0.12));
      // How much of the lines comes through the paint; on dark paper hers stay dark and only the one round her is light.
      const [free, drawn] = dark ? [line * worn * 0.7, edge * worn * 0.5] : [0, max(edge * 0.85, line * 0.7) * worn];
      const sharp = l0 + (l0 - around) * 0.9;
      const wash = dark ? ss(0, 0.95, sharp) * (0.95 - age * 0.25) : max(ss(0.03, 1, 1 - sharp) * (0.95 - age * 0.27), edge * 0.8, line * (0.75 - age * 0.15));
      const print = dark ? wash + (1 - wash) * edge * 0.55 : wash;
      for (let n = 0; n < 3; n += 1) {
        const mine = own[n], sheet = paper[n], ink = pen[n];
        let fill = mine + (sheet - mine) * worn * 0.3;
        fill += (sheet - fill) * free; fill += (ink - fill) * drawn;
        if (printed) { const inked = sheet + (ink - sheet) * print; fill += (inked + (mine - inked) * breath - fill) * printed; }
        own[n] = fill;
      }
      to[o] = packed(own[0], own[1], own[2], a0);
    }
  }

  // ------------------------------------------------------------------ the page

  resize(w: number, h: number) {
    if (this.width === w && this.height === h) return;
    this.width = this.canvas.width = w; this.height = this.canvas.height = h;
    this.fill = this.stroke = ""; this.line = 0; this.alpha = 1;
  }

  begin() {
    const { ctx, width, height } = this;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
    ctx.clearRect(0, 0, width, height);
    ctx.imageSmoothingEnabled = true; ctx.lineCap = "butt"; ctx.lineJoin = "miter";
    this.fill = this.stroke = ""; this.line = 0; this.alpha = 1;
  }

  draw(batch: Batch) {
    if (!batch.count) return;
    const ctx = this.ctx, floats = batch.floats, colors = new Uint32Array(floats.buffer), e = this;
    const fillStyle = (c: number) => { e.alpha1(); const s = css(c); if (s !== e.fill) { ctx.fillStyle = s; e.fill = s; } };
    const strokeStyle = (c: number, lw: number) => {
      e.alpha1(); const s = css(c);
      if (s !== e.stroke) { ctx.strokeStyle = s; e.stroke = s; }
      if (lw !== e.line) { ctx.lineWidth = lw; e.line = lw; }
    };
    const reset = () => { e.fill = e.stroke = ""; e.line = 0; e.alpha = 1; ctx.globalAlpha = 1; };
    for (let i = 0; i < batch.count; i += 1) {
      const at = i * FLOATS, x = floats[at], y = floats[at + 1], hw = floats[at + 2], hh = floats[at + 3];
      const [a, b, c, d] = [floats[at + 4], floats[at + 5], floats[at + 6], floats[at + 7]];
      const color = colors[at + 8], kind = floats[at + 9], turn = floats[at + 10], p = floats[at + 11], q = floats[at + 12];
      if (kind === KIND.fill) {
        fillStyle(color); ctx.beginPath(); shape(ctx, x - hw, y - hh, hw * 2, hh * 2, p); ctx.fill();
      } else if (kind === KIND.edge) {
        const lw = Math.max(0.1, p), [bw, bh] = [hw * 2 - lw, hh * 2 - lw];
        if (bw <= 0 || bh <= 0) continue;
        strokeStyle(color, lw); ctx.beginPath(); shape(ctx, x - hw + lw / 2, y - hh + lw / 2, bw, bh, Math.max(0, q - lw / 2)); ctx.stroke();
      } else if (kind === KIND.line) {
        const len = hw * 2, lw = hh * 2;
        if (len <= 0 || lw <= 0) continue;
        strokeStyle(color, lw);
        const [cos, sin] = [Math.cos(turn), Math.sin(turn)];
        ctx.beginPath();
        if (a <= 0) { ctx.moveTo(x - cos * hw, y - sin * hw); ctx.lineTo(x + cos * hw, y + sin * hw); } else {
          for (let pos = 0, phase = ((c % a) + a) % a; pos < len;) {
            if (phase >= b) { const skip = Math.min(a - phase, len - pos); pos += skip; phase = (phase + skip) % a; } else {
              const take = Math.min(b - phase, len - pos);
              ctx.moveTo(x + cos * (pos - hw), y + sin * (pos - hw));
              ctx.lineTo(x + cos * (pos + take - hw), y + sin * (pos + take - hw));
              pos += take; phase = (phase + take) % a;
            }
          }
        }
        ctx.stroke();
      } else if (kind === KIND.arc) {
        strokeStyle(color, Math.max(0.1, p)); ctx.beginPath(); ctx.arc(x, y, Math.max(0, a), b - Math.PI / 2, c - Math.PI / 2); ctx.stroke();
      } else if (kind === KIND.hatch) {
        const [l, t, r, btm] = [x - hw, y - hh, x + hw, y + hh], step = Math.max(0.5, p);
        ctx.save(); ctx.beginPath(); ctx.rect(l, t, r - l, btm - t); ctx.clip();
        strokeStyle(color, Math.max(0.1, q)); ctx.beginPath();
        for (let line = x + y + floor((l + t - x - y) / step) * step; line <= r + btm; line += step) { ctx.moveTo(l, line - l); ctx.lineTo(r, line - r); }
        ctx.stroke(); ctx.restore(); reset();
      } else if (kind === KIND.oval) {
        if (p > 0) {
          strokeStyle(color, Math.max(0.1, p)); ctx.beginPath();
          ctx.ellipse(x, y, Math.max(0, hw - p / 2), Math.max(0, hh - p / 2), 0, 0, TAU); ctx.stroke();
        } else {
          fillStyle(color); ctx.beginPath(); ctx.ellipse(x, y, Math.max(0, hw), Math.max(0, hh), 0, 0, TAU); ctx.fill();
        }
      } else if (kind === KIND.tile || kind === KIND.run) {
        // Here whoever turns pale does shine through: a canvas cannot mix her with the paper without a second one.
        const source = kind === KIND.tile ? this.tiles : this.runsCanvas, alpha = (color >>> 24 & 255) / 255 * (kind === KIND.tile ? 1 - p : 1);
        const [sx, sy, sw, sh] = [a * source.width, b * source.height, (c - a) * source.width, (d - b) * source.height];
        if (!alpha || sw <= 0 || sh <= 0) continue;
        if (turn === 0) {
          if (alpha !== e.alpha) { ctx.globalAlpha = alpha; e.alpha = alpha; }
          ctx.drawImage(source, sx, sy, sw, sh, x - hw, y - hh, hw * 2, hh * 2);
        } else {
          ctx.save(); ctx.translate(x, y); ctx.rotate(turn); ctx.globalAlpha = alpha;
          ctx.drawImage(source, sx, sy, sw, sh, -hw, -hh, hw * 2, hh * 2); ctx.restore(); reset();
        }
      }
    }
  }

  private alpha1() { if (this.alpha !== 1) { this.ctx.globalAlpha = 1; this.alpha = 1; } }
}
