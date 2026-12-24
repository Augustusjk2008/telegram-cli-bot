/*
 * What a flat disk around a black hole looks like to somebody who sees it almost from the side. The hole bends
 * the light that comes from behind it up over its top, so nothing on the disk is ever hidden. Lengths are in
 * units of the hole's mass. An angle is 0 in front of the hole and grows to the right, and y points down.
 */

const TILT = (78 * Math.PI) / 180;
const SIN = Math.sin(TILT);
const COS = Math.cos(TILT);

/** Radius of the dark disc that is seen of the hole: 3√3. */
export const SHADOW = Math.sqrt(27);
/** The disk begins and ends here. Closer in, nothing keeps to a circle. */
export const INNER = 6;
export const OUTER = 27;

/** Where a point of the disk is seen. */
export function see(radius: number, angle: number) {
  const towards = SIN * Math.cos(angle);
  const u = 2 / radius;
  const y = 1 - towards;
  // Poutanen (2020), A&A 640, A24: at most 0.7 % from the exact rays on this disk.
  const bent = (1 - u) * y * (1 + (u * u * y * y) / 112 - (Math.E / 100) * u * y * (Math.log(1 - y / 2) + y / 2));
  const reach = (radius / Math.sqrt(1 - u)) * Math.sqrt(Math.max(0, 1 - (1 - bent) ** 2)) / Math.sqrt(1 - towards * towards);
  return { x: reach * Math.sin(angle), y: reach * Math.cos(angle) * COS };
}

/** The angle after a share (0-1) of the points of an orbit: they lie closer together behind the hole, where the light draws them apart. */
export function angleAt(share: number) {
  const turn = 2 * Math.PI * share;
  return turn + 0.62 * Math.sin(turn);
}

/** How bright a point seen at `x` is, for matter on its way round: what comes towards us, on the left, outshines the rest. */
export function lightAt(radius: number, x: number) {
  const shift = Math.sqrt(1 - 3 / radius) / (1 + x * SIN * radius ** -1.5);
  return shift ** 3.4 * (6.2 / radius) ** 0.95;
}

/** The angle at which an orbit reaches furthest to the right, where it is seen to run straight up. */
export function turningAngle(radius: number) {
  let from = Math.PI / 2;
  let to = 2.4;
  while (to - from > 1e-4) {
    const third = (to - from) / 3;
    if (see(radius, from + third).x < see(radius, to - third).x) from += third;
    else to -= third;
  }
  return from;
}
