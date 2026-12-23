/** Colour arithmetic in OKLab, where equal steps look equal. Colours are `#RRGGBB`, optionally with alpha. */

export type Oklab = { l: number; a: number; b: number };

function toLinear(value: number) {
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

function toGamma(value: number) {
  return value <= 0.0031308 ? value * 12.92 : 1.055 * value ** (1 / 2.4) - 0.055;
}

export function hexToRgb(hex: string): [number, number, number] {
  return [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
}

export function oklab(hex: string): Oklab {
  const [r, g, b] = hexToRgb(hex).map((value) => toLinear(value / 255));
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return {
    l: 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    a: 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    b: 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  };
}

function linearRgb({ l, a, b }: Oklab): [number, number, number] {
  const x = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const y = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const z = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
    -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
    -0.0041960863 * x - 0.7034186147 * y + 1.707614701 * z,
  ];
}

/** Colours outside sRGB lose chroma, never lightness or hue. */
export function toHex(color: Oklab): string {
  let scale = 1;
  const inside = (channel: number) => channel >= -0.0005 && channel <= 1.0005;
  while (scale > 0 && !linearRgb({ l: color.l, a: color.a * scale, b: color.b * scale }).every(inside)) scale -= 0.05;
  const rgb = linearRgb({ l: color.l, a: color.a * Math.max(0, scale), b: color.b * Math.max(0, scale) });
  return `#${rgb
    .map((channel) => Math.round(Math.min(1, Math.max(0, toGamma(Math.max(0, channel)))) * 255).toString(16).padStart(2, "0"))
    .join("")}`;
}

/** `amount` 0 gives `from`, 1 gives `to`. */
export function mix(from: string, to: string, amount: number): string {
  const x = oklab(from);
  const y = oklab(to);
  const between = (first: number, second: number) => first + (second - first) * amount;
  return toHex({ l: between(x.l, y.l), a: between(x.a, y.a), b: between(x.b, y.b) });
}

export function chroma({ a, b }: Oklab) {
  return Math.hypot(a, b);
}

/** Hue angle in degrees, 0-360. */
export function hue({ a, b }: Oklab) {
  return (Math.atan2(b, a) * 180 / Math.PI + 360) % 360;
}

export function hueDistance(left: number, right: number) {
  const distance = Math.abs(left - right) % 360;
  return Math.min(distance, 360 - distance);
}

/** The same hue at another lightness, with at least `minChroma` so that it still reads as a colour. */
export function atLightness(hex: string, l: number, minChroma = 0): string {
  const color = oklab(hex);
  const current = chroma(color);
  const factor = current > 0.004 ? Math.max(1, minChroma / current) : 1;
  return toHex({ l, a: color.a * factor, b: color.b * factor });
}
