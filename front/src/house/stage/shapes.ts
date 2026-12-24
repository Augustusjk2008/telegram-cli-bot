/* What is flat in a pane is drawn with these: windows, marks and words. */

export const MONO = '"JetBrains Mono", "Cascadia Mono", "DejaVu Sans Mono", Consolas, monospace';
export const SANS = '"Segoe UI Variable", "Segoe UI", "PingFang SC", "Microsoft YaHei UI", "Noto Sans CJK SC", system-ui, sans-serif';

type Ink = CanvasRenderingContext2D;
const { cos, sin, PI } = Math;

export function star(x: number, y: number, r: number, turn = 0, inner = 0.4) {
  const path = new Path2D();
  for (let i = 0; i < 8; i += 1) {
    const [a, size] = [turn + i * PI / 4, i % 2 ? r * inner : r];
    path.lineTo(x + cos(a) * size, y + sin(a) * size);
  }
  path.closePath();
  return path;
}

export function oval(x: number, y: number, rx: number, ry = rx) {
  const path = new Path2D();
  path.ellipse(x, y, rx, ry, 0, 0, PI * 2);
  return path;
}

export function drop(x: number, y: number, r: number) {
  const path = new Path2D();
  path.moveTo(x, y - r * 1.5);
  path.quadraticCurveTo(x + r * 1.3, y + r * 0.3, x, y + r);
  path.quadraticCurveTo(x - r * 1.3, y + r * 0.3, x, y - r * 1.5);
  return path;
}

export type Lettering = { size: number; color: string; font?: string; align?: CanvasTextAlign; most?: number };

/** Writes a line; what does not fit into `most` ends in an ellipsis. Tells how wide it came out. */
export function write(c: Ink, text: string, x: number, y: number, { size, color, font = MONO, align = "left", most = Infinity }: Lettering) {
  c.font = `${size}px ${font}, ${SANS}`;
  c.textAlign = align;
  c.fillStyle = color;
  let shown = text;
  let width = c.measureText(shown).width;
  if (width > most) {
    let [low, high] = [0, text.length];
    while (low < high) {
      const middle = (low + high + 1) >> 1;
      if (c.measureText(`${text.slice(0, middle)}…`).width <= most) low = middle;
      else high = middle - 1;
    }
    shown = low > 0 ? `${text.slice(0, low)}…` : "";
    width = c.measureText(shown).width;
  }
  if (shown) c.fillText(shown, x, y);
  return width;
}

/** The same value for the same number, between 0 and 1. */
export function noise(i: number, seed: number) {
  const value = sin(i * 12.9898 + seed * 78.233) * 43758.5453;
  return value - Math.floor(value);
}
