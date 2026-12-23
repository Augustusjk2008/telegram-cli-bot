import { COLUMN, EAVE, OVERHANG, ROOF, type House, type Storey } from "../stage/layout";
import { cloud, path, ring, rings, sea } from "./press";

/* The house from outside: a pavilion between the river and the moon, drawn in lines. */

export type Outdoors = {
  /** From far away from the moon to right beside it. */
  sky: readonly string[];
  moon: string;
  wall: string;
  roof: string;
  water: string;
  ripple: string;
  line: string;
  /** Lines of ornament, and of what is far away. */
  faint: string;
};

type Pen = { c: CanvasRenderingContext2D; colors: Outdoors; fine: number };

function line({ c, fine }: Pen, shape: Path2D, color: string, width = 0) {
  c.strokeStyle = color;
  c.lineWidth = Math.max(fine, width);
  c.lineCap = "round";
  c.lineJoin = "round";
  c.stroke(shape);
}

function fill({ c }: Pen, shape: Path2D, color: string) {
  c.fillStyle = color;
  c.fill(shape);
}

/** Rings of light around the moon, and the clouds that drift through them. */
function drawSky(pen: Pen, house: House, moon: { x: number; y: number; r: number }) {
  const { colors } = pen;
  const steps = colors.sky.length;
  fill(pen, path(`M0 0H${house.width}V${house.height}H0Z`), colors.sky[0]);
  for (let index = 1; index < steps; index += 1) {
    fill(pen, ring(moon.x, moon.y, moon.r * (1 + 0.62 * (steps - index) ** 1.42)), colors.sky[index]);
  }
  fill(pen, ring(moon.x, moon.y, moon.r), colors.moon);
}

function drawClouds(pen: Pen, house: House, moon: { x: number; y: number; r: number }, portrait: boolean) {
  const bank = (x: number, y: number, size: number, flip: number) => {
    line(pen, cloud(x, y, size, flip), pen.colors.faint, 0.9);
    line(pen, path(`M${x - size * 1.5 * flip} ${y + size * 0.5}H${x - size * 3.4 * flip}M${x + size * 1.2 * flip} ${y + size * 0.42}H${x + size * 2.6 * flip}M${x - size * 0.9 * flip} ${y + size * 0.82}H${x + size * 1.7 * flip}`), pen.colors.faint, 0.9);
  };
  const [top] = house.storeys;
  const { x, y, r } = moon;
  const free = house.width - top.x - top.width - OVERHANG;
  bank(x + r * 0.9, y + r * 0.62, r * 0.42, 1);
  // The other side of the sky stays empty: the inscription is written there.
  if (free > 170) bank(x * 0.5, y + r * 2.4, r * 0.26, -1);
  else if (!portrait) {
    bank(house.width * 0.36, y - r * 0.4, r * 0.26, -1);
    bank(house.width * 0.62, y + r * 0.2, r * 0.36, -1);
  }
}

/** Far hills: rings again, sunk into the ground. */
function drawHills(pen: Pen, house: House) {
  const { width, ground } = house;
  for (const [x, r] of [[0.02, 150], [0.13, 104], [0.9, 128], [1, 176]]) {
    pen.c.save();
    pen.c.beginPath();
    pen.c.rect(0, 0, width, ground);
    pen.c.clip();
    fill(pen, ring(width * x, ground + r * 0.34, r), pen.colors.sky[1]);
    line(pen, rings(width * x, ground + r * 0.34, r, 5), pen.colors.faint, 0.7);
    pen.c.restore();
  }
}

/** A roof edge between two storeys, or under the ridge: tiles, drip ends, and corners that turn up. */
function drawEave(pen: Pen, lower: Storey, top: number, from: number, to: number) {
  const { colors, c } = pen;
  const bottom = lower.y;
  const left = lower.x - OVERHANG;
  const right = lower.x + lower.width + OVERHANG;
  const edge = bottom - 5;
  const shape = path(
    `M${from} ${top}H${to}C${to + (right - to) * 0.34} ${top + (edge - top) * 0.72} ${right - 26} ${edge - 1} ${right} ${edge - 12}`
    + `C${right - 4} ${edge - 4} ${right - 12} ${edge + 4} ${right - 26} ${edge + 4}H${left + 26}C${left + 12} ${edge + 4} ${left + 4} ${edge - 4} ${left} ${edge - 12}`
    + `C${left + 26} ${edge - 1} ${from - (from - left) * 0.34} ${top + (edge - top) * 0.72} ${from} ${top}Z`,
  );
  fill(pen, shape, colors.roof);
  c.save();
  c.clip(shape);
  const tiles = new Path2D();
  const drips = new Path2D();
  // As many rows of tiles as still stay apart at the upper end.
  const count = Math.round(Math.min((right - left) / 9, (to - from) / 6.4));
  for (let index = 1; index < count; index += 1) {
    const x = left + (right - left) * index / count;
    const u = from + (to - from) * index / count;
    tiles.moveTo(u, top);
    tiles.quadraticCurveTo(u + (x - u) * 0.62, top + (edge - top) * 0.7, x, edge);
    drips.moveTo(x + 2.5, edge + 0.6);
    drips.arc(x, edge + 0.6, 2.5, 0, Math.PI * 2);
  }
  line(pen, tiles, colors.faint, 0.6);
  fill(pen, path(`M${left} ${edge - 2}H${right}V${edge + 5}H${left}Z`), colors.roof);
  line(pen, drips, colors.faint, 0.6);
  c.restore();
  line(pen, shape, colors.line, 0.9);
  for (const [x, side] of [[left, -1], [right, 1]]) {
    line(pen, path(`M${x} ${edge - 12}C${x + side * 5} ${edge - 15} ${x + side * 6} ${edge - 21} ${x + side * 1.6} ${edge - 21.6}`), colors.line, 1.3);
    // A bell under every corner.
    line(pen, path(`M${x - side * 7} ${edge - 5}V${edge + 5}M${x - side * 7 - 3} ${edge + 12}C${x - side * 7 - 3} ${edge + 4} ${x - side * 7 + 3} ${edge + 4} ${x - side * 7 + 3} ${edge + 12}ZM${x - side * 7} ${edge + 12}V${edge + 15}`), colors.line, 0.8);
  }
}

function drawTopRoof(pen: Pen, storey: Storey) {
  const { colors } = pen;
  const middle = storey.x + storey.width / 2;
  const eave = storey.y - EAVE - 1;
  const half = Math.min(storey.width / 2 - 8, Math.max(66, storey.width * 0.27));
  const ridge = storey.y - ROOF + 30;
  const skirt = storey.width / 2 + 2;
  drawEave(pen, storey, eave, storey.x + 6, storey.x + storey.width - 6);
  // The upper part, up to the ridge.
  const shape = path(
    `M${middle - half} ${ridge}H${middle + half}C${middle + half + 4} ${ridge + 18} ${middle + skirt - 22} ${eave - 3} ${middle + skirt} ${eave - 5}`
    + `C${middle + skirt - 4} ${eave} ${middle + skirt - 10} ${eave + 3} ${middle + skirt - 18} ${eave + 3}H${middle - skirt + 18}C${middle - skirt + 10} ${eave + 3} ${middle - skirt + 4} ${eave} ${middle - skirt} ${eave - 5}`
    + `C${middle - skirt + 22} ${eave - 3} ${middle - half - 4} ${ridge + 18} ${middle - half} ${ridge}Z`,
  );
  fill(pen, shape, colors.roof);
  pen.c.save();
  pen.c.clip(shape);
  const tiles = new Path2D();
  const count = Math.round(Math.min(2 * skirt / 9, 2 * half / 5.6));
  for (let index = 1; index < count; index += 1) {
    const u = -1 + 2 * index / count;
    tiles.moveTo(middle + half * u, ridge);
    tiles.quadraticCurveTo(middle + (half + (skirt - half) * 0.32) * u, ridge + (eave - ridge) * 0.62, middle + skirt * u, eave + 1);
  }
  line(pen, tiles, colors.faint, 0.6);
  pen.c.restore();
  line(pen, shape, colors.line, 0.9);
  // The ridge with its two dragons' tails, and a pearl of rings in the middle.
  const beam = path(`M${middle - half - 5} ${ridge + 3}V${ridge - 5}H${middle + half + 5}V${ridge + 3}Z`);
  fill(pen, beam, colors.roof);
  line(pen, beam, colors.line, 0.9);
  for (const side of [-1, 1]) {
    const x = middle + side * (half + 4);
    const tail = path(`M${x} ${ridge + 3}C${x + side * 7} ${ridge - 2} ${x + side * 8} ${ridge - 13} ${x + side * 2} ${ridge - 19}C${x - side * 3} ${ridge - 23} ${x - side * 9} ${ridge - 19} ${x - side * 7} ${ridge - 14}C${x - side * 5} ${ridge - 11} ${x - side * 1} ${ridge - 13} ${x - side * 2} ${ridge - 16}M${x - side * 9} ${ridge - 5}C${x - side * 6} ${ridge - 8} ${x - side * 3} ${ridge - 8} ${x} ${ridge - 6}`);
    line(pen, tail, colors.line, 1.3);
  }
  const pearl = ridge - 15;
  fill(pen, ring(middle, pearl, 8.5), colors.roof);
  line(pen, rings(middle, pearl, 8.5, 3), colors.line, 0.9);
  line(pen, path(`M${middle} ${pearl - 8.5}V${pearl - 17}M${middle - 6} ${ridge - 5}C${middle - 4} ${ridge - 9} ${middle + 4} ${ridge - 9} ${middle + 6} ${ridge - 5}`), colors.line, 1.1);
}

/** Columns between the rooms and the rail in front of them. */
function drawStorey(pen: Pen, house: House, storey: Storey) {
  const { colors } = pen;
  const { roomHeight, roomWidth, plate } = house;
  const foot = storey.y + roomHeight;
  fill(pen, path(`M${storey.x} ${storey.y - 2}H${storey.x + storey.width}V${foot + plate}H${storey.x}Z`), colors.wall);
  for (let index = 0; index <= storey.count; index += 1) {
    const x = storey.x + index * (roomWidth + COLUMN);
    line(pen, path(`M${x + 1} ${storey.y}V${foot}M${x + COLUMN - 1} ${storey.y}V${foot}`), colors.line, 0.7);
    line(pen, path(`M${x - 1} ${foot}V${foot + plate - 3}M${x + COLUMN + 1} ${foot}V${foot + plate - 3}M${x - 1} ${foot - 5}H${x + COLUMN + 1}V${foot}H${x - 1}Z`), colors.line, 0.7);
    line(pen, ring(x + COLUMN / 2, foot + plate * 0.5, 2.4), colors.line, 0.7);
  }
  const from = storey.x - 5;
  const to = storey.x + storey.width + 5;
  const rail = path(`M${from} ${foot + plate - 3}H${to}V${foot + plate}H${from}Z`);
  fill(pen, rail, colors.wall);
  line(pen, rail, colors.line, 0.8);
}

function drawPine(pen: Pen, x: number, ground: number, size: number, flip: number) {
  const { c, colors } = pen;
  c.save();
  c.translate(x, ground);
  c.scale(size * flip, size);
  line(pen, path("M-4 0C-2-26 8-44-2-70C-8-88 2-104 14-120M4 0C6-24 16-42 6-66C1-84 10-98 20-112M0-60C16-66 26-76 34-90M-4-78C-18-84-28-84-38-92"), colors.line, 1.2);
  for (const [u, v, r] of [[18, -126, 25], [40, -98, 20], [-42, -98, 21], [-8, -108, 17]]) {
    const needles = path(`M${u - r} ${v + 5}C${u - r} ${v - r * 0.5} ${u - r * 0.4} ${v - r * 0.72} ${u} ${v - r * 0.62}C${u + r * 0.5} ${v - r * 0.74} ${u + r} ${v - r * 0.4} ${u + r} ${v + 5}Z`);
    fill(pen, needles, colors.wall);
    c.save();
    c.clip(needles);
    line(pen, sea(u - r, u + r, v + 5, 6, 4, 3), colors.faint, 0.6);
    c.restore();
    line(pen, needles, colors.line, 0.9);
  }
  c.restore();
}

function drawWillow(pen: Pen, x: number, ground: number, size: number, flip: number) {
  const { c, colors } = pen;
  c.save();
  c.translate(x, ground);
  c.scale(size * flip, size);
  line(pen, path("M-5 0C-2-30-8-54 2-84C6-100 0-112-8-122M5 0C6-30 2-52 10-80C14-94 24-104 34-112M4-88C-4-98-18-104-30-106"), colors.line, 1.2);
  const leaves = new Path2D();
  for (const [u, v, length] of [[-34, -106, 58], [-26, -108, 74], [-17, -113, 66], [-8, -122, 84], [2, -124, 70], [12, -120, 82], [22, -118, 64], [32, -114, 78], [41, -108, 60]]) {
    leaves.moveTo(u, v);
    leaves.bezierCurveTo(u - 7, v + length * 0.3, u + 1, v + length * 0.62, u - 4, v + length);
    for (let index = 1; index < 7; index += 1) {
      const y = v + length * index / 7;
      const w = u - 4 + Math.sin(index) * 1.4;
      leaves.moveTo(w, y);
      leaves.lineTo(w + (index % 2 ? 3.6 : -3.6), y + 5);
    }
  }
  line(pen, leaves, colors.faint, 0.8);
  c.restore();
}

function drawRocks(pen: Pen, x: number, ground: number, flip: number) {
  const { c, colors } = pen;
  c.save();
  c.translate(x, ground);
  c.scale(flip, 1);
  const rock = path("M-46 0C-44-14-38-22-28-22C-26-34-12-38-6-28C4-34 16-26 16-14C26-16 34-8 36 0Z");
  fill(pen, rock, colors.wall);
  line(pen, rock, colors.line, 0.9);
  line(pen, path("M-28-22C-24-16-24-10-28-4M-6-28C-8-18-4-12-8-2M16-14C10-10 10-6 12-1"), colors.faint, 0.8);
  c.restore();
}

function drawTerrace(pen: Pen, house: House) {
  const { colors } = pen;
  const base = house.storeys[house.storeys.length - 1];
  const { ground, water, width } = house;
  const step = (water - ground) / 3;
  for (let index = 0; index < 3; index += 1) {
    const spread = OVERHANG * 0.5 + index * 20;
    const from = Math.max(-4, base.x - spread);
    const to = Math.min(width + 4, base.x + base.width + spread);
    const slab = path(`M${from} ${ground + index * step}H${to}V${ground + (index + 1) * step}H${from}Z`);
    fill(pen, slab, colors.wall);
    line(pen, slab, colors.line, 0.8);
  }
  line(pen, path(`M0 ${water}H${width}`), colors.line, 0.9);
}

/** The names and links along the upper edge of the page, in CSS pixels; the moon hangs below them. */
const HEAD = 58;

/** The moon keeps clear of the house: beside the roof, or above it where the house is as wide as the window. */
export function placeMoon(house: House, portrait: boolean) {
  const [top] = house.storeys;
  const free = top.x - OVERHANG;
  if (portrait) {
    const r = Math.min(38, (top.y - ROOF) * 0.32);
    return { x: r * 2.1, y: r * 1.7, r };
  }
  if (free > 170) {
    const r = Math.max(26, Math.min(62, free * 0.19));
    return { x: Math.max(r * 2.3, free * 0.46), y: Math.max(HEAD / house.unit + r, top.y * 0.78), r };
  }
  // Over the slope of the roof, which leaves more sky there than over the ridge.
  const sky = top.y - EAVE - 26;
  const r = Math.max(22, Math.min(58, sky * 0.27));
  return { x: Math.max(r * 2.1, top.x + top.width * 0.1), y: Math.max(HEAD / house.unit + r, sky * 0.42), r };
}

/**
 * Everything that stays as it is. Room for the rooms is left empty; they are pictures of their own.
 * A `bare` landscape is the same place without the house.
 */
export function drawScenery(c: CanvasRenderingContext2D, house: House, colors: Outdoors, fine: number, portrait: boolean, bare = false) {
  const pen: Pen = { c, colors, fine };
  const moon = placeMoon(house, portrait);
  const { storeys, water, width, height } = house;
  const base = storeys[storeys.length - 1];
  drawSky(pen, house, moon);
  if (!portrait) drawHills(pen, house);
  drawClouds(pen, house, moon, portrait);
  const side = base.x - OVERHANG;
  if (side > 96) {
    drawRocks(pen, side * 0.42, water, 1);
    drawPine(pen, side * 0.5, water - 8, Math.min(1.5, side / 120), 1);
    drawRocks(pen, width - side * 0.36, water, -1);
    drawWillow(pen, width - side * 0.46, water - 4, Math.min(1.5, side / 116), 1);
  }
  fill(pen, path(`M0 ${water}H${width}V${height}H0Z`), colors.water);
  if (bare) {
    line(pen, path(`M0 ${water}H${width}`), colors.line, 0.9);
    return;
  }
  drawTerrace(pen, house);
  for (let index = storeys.length - 1; index >= 0; index -= 1) {
    const storey = storeys[index];
    const upper = storeys[index - 1];
    drawStorey(pen, house, storey);
    if (upper) drawEave(pen, storey, storey.y - EAVE, upper.x - 5, upper.x + upper.width + 5);
    else drawTopRoof(pen, storey);
  }
}

/** A lit room as the river sees it. */
export type Shimmer = { x: number; width: number; glow: number; color: string; tint: string };

/**
 * The river: rows of rings, and the lit rooms broken up on the waves. Drawn from the shore down, with
 * the water line at y = 0; `t` lets the reflections sway.
 */
export function drawRiver(
  c: CanvasRenderingContext2D, width: number, depth: number, colors: Outdoors, fine: number, shimmers: readonly Shimmer[], t: number,
) {
  const pen: Pen = { c, colors, fine };
  fill(pen, path(`M0 0H${width}V${depth}H0Z`), colors.water);
  const r = 17;
  const rows = Math.ceil(depth / (r * 0.62)) + 1;
  c.save();
  c.beginPath();
  c.rect(0, 0, width, depth);
  c.clip();
  line(pen, sea(0, width, depth + r * 0.4, r, rows, 3), colors.ripple, 0.6);
  for (const { x, width: span, glow, color, tint } of shimmers) {
    if (glow <= 0.02) continue;
    for (let row = 0; row * 5.4 + 4 < depth; row += 1) {
      const y = row * 5.4 + 4;
      const fall = 1 - y / (depth * 1.12);
      const sway = Math.sin(t * 1.1 + row * 1.7 + x) * (2 + row * 0.7);
      const long = span * (0.44 - row * 0.012 + 0.09 * Math.sin(row * 2.3 + x + t * 0.7)) * glow;
      if (long <= 2) continue;
      c.globalAlpha = Math.max(0, fall) * 0.62 * glow;
      c.fillStyle = row % 4 === 2 ? tint : color;
      const height = 2.5 - row * 0.05;
      c.beginPath();
      c.ellipse(x + sway, y, long, Math.max(0.8, height), 0, 0, Math.PI * 2);
      c.fill();
    }
  }
  c.restore();
}
