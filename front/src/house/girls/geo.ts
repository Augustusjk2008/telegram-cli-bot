/* Small geometry shared by the girls and their panes. */

export type P = readonly [x: number, y: number];

export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v));
export const smoothstep = (t: number) => { const u = clamp(t); return u * u * (3 - 2 * u); };

/** The same line with `count` pieces of equal length. */
export function even(points: readonly P[], count: number): P[] {
  const at = [0];
  for (let i = 1; i < points.length; i += 1) at.push(at[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]));
  const out: P[] = [];
  let j = 1;
  for (let i = 0; i <= count; i += 1) {
    const s = at[at.length - 1] * i / count;
    while (j < points.length - 1 && at[j] < s) j += 1;
    const u = (s - at[j - 1]) / (at[j] - at[j - 1] || 1);
    out.push([lerp(points[j - 1][0], points[j][0], u), lerp(points[j - 1][1], points[j][1], u)]);
  }
  return out;
}

/** The two bones of an arm or a leg that reaches for a point; it stretches a little when it has to. */
export function limb(from: P, to: P, upper: number, lower: number, side: number, most = 1.5) {
  let [dx, dy] = [to[0] - from[0], to[1] - from[1]];
  let d = Math.hypot(dx, dy) || 0.01;
  const reach = upper + lower - 0.05;
  let [a, b] = [upper, lower];
  if (d > reach) {
    const k = Math.min(d / reach, most);
    a *= k; b *= k;
    dx *= reach * k / d; dy *= reach * k / d;
    d = reach * k;
  }
  const along = (a * a - b * b + d * d) / (2 * d);
  const off = Math.sqrt(Math.max(0, a * a - along * along)) * side;
  return {
    middle: [from[0] + dx / d * along - dy / d * off, from[1] + dy / d * along + dx / d * off] as P,
    end: [from[0] + dx, from[1] + dy] as P,
  };
}
