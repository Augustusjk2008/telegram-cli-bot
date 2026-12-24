import { angleAt, INNER, OUTER, see, SHADOW, turningAngle } from "./lens";

/** The picture does not grow beyond this. */
const MAX_WIDTH = 460;
const MARGIN = 9;
/** Radius of the corner in which a line turns up into its orbit. */
export const CORNER = 9;
/** What stays free of text at the end of a row, so that its line is seen. */
export const LINE_END = CORNER + 19;
/** Time for one round on an orbit at this radius; closer in it takes less, as Kepler found. */
const ROUND_MS = 24_000;
const ROUND_RADIUS = 25;

export type Track = {
  /** Which line of the disk it is. */
  line: number;
  radius: number;
  /** Where its row is, and where its line turns up and joins the orbit. */
  rowY: number;
  turnX: number;
  joinY: number;
  joinAngle: number;
  /** From the mark in front of the name into the orbit, and once round it. */
  path: string;
  labelWidth: number;
};

export type Plate = {
  width: number;
  height: number;
  /** Pixels per unit of the disk. */
  scale: number;
  centre: { x: number; y: number };
  /** Number of lines of the disk, those of the agents included. */
  lines: number;
  /** Agents are drawn finer when there are many of them. */
  fineness: number;
  rowHeight: number;
  /** Where the lines of the agents begin. */
  startX: number;
  /** What is seen of the hole above the front of the disk, and the thin ring of light around it. */
  hole: string;
  ring: string;
  tracks: Track[];
};

export function lineRadius(line: number, lines: number) {
  return INNER + ((OUTER - INNER) * line) / (lines - 1);
}

/** Angle covered in a millisecond. */
export function orbitSpeed(radius: number) {
  return ((2 * Math.PI) / ROUND_MS) * (ROUND_RADIUS / radius) ** 1.5;
}

/** Spreads the agents over the lines of the disk, the first one closest to its middle. */
function spreadLines(count: number, lines: number) {
  if (count === 1) return [13];
  const first = count === 2 ? 6 : count > 6 ? 3 : 4;
  const last = lines - (count > 12 ? 2 : 3);
  return Array.from({ length: count }, (_, index) => Math.round(first + ((last - first) * index) / (count - 1)));
}

const round = (value: number) => Math.round(value * 100) / 100;

function orbitPath(radius: number, from: number, scale: number, centre: Plate["centre"]) {
  const angles = Array.from({ length: 150 }, (_, index) => angleAt(index / 150));
  const next = angles.findIndex((angle) => angle > from);
  return [...angles.slice(next), ...angles.slice(0, next), from].map((angle) => {
    const { x, y } = see(radius, angle);
    return `L${round(centre.x + x * scale)} ${round(centre.y + y * scale)}`;
  }).join("");
}

/** Distance of the ring of light from the hole, in pixels. */
export const RING_GAP = 2.4;

function holePaths(scale: number, centre: Plate["centre"]) {
  /** The disk hides what lies behind this line. */
  const edge = (angle: number) => see(5.72, angle);
  let [seen, hidden] = [Math.PI / 2, 0];
  while (seen - hidden > 1e-3) {
    const middle = (seen + hidden) / 2;
    const { x, y } = edge(middle);
    if (Math.hypot(x, y) > SHADOW) seen = middle;
    else hidden = middle;
  }
  const point = ({ x, y }: { x: number; y: number }) => `${round(centre.x + x * scale)} ${round(centre.y + y * scale)}`;
  const front = Array.from({ length: 25 }, (_, step) => `L${point(edge(-hidden + (2 * hidden * step) / 24))}`).join("");
  const radius = round(SHADOW * scale);
  const outer = round(radius + RING_GAP);
  const end = { x: outer / scale * Math.cos(0.1), y: outer / scale * Math.sin(0.1) };
  return {
    hole: `M${point(edge(hidden))}A${radius} ${radius} 0 1 0 ${point(edge(-hidden))}${front}Z`,
    ring: `M${point({ x: -end.x, y: end.y })}A${outer} ${outer} 0 1 1 ${point(end)}`,
  };
}

/** Everything that depends on the size of the team and of the pane. */
export function layOutPlate(count: number, available: number, compact: boolean): Plate {
  const width = Math.min(available, MAX_WIDTH);
  const lines = count > 14 ? 25 : 19;
  const edge = see(OUTER, turningAngle(OUTER)).x;
  const scale = (width / 2 - MARGIN) / edge;
  // On half pixels, like the lines of the rows.
  const centre = { x: Math.floor(width / 2) + 0.5, y: Math.round(7 - see(OUTER, Math.PI).y * scale) };
  const rowHeight = (count > 10 ? 17 : count > 6 ? 18 : 21) + (compact ? 3 : 0);
  const rowsTop = Math.round(centre.y + see(OUTER, 0).y * scale + 9);
  const startX = (compact ? 8 : 12) + 4.5;
  const tracks = spreadLines(count, lines).map((line, index): Track => {
    const radius = lineRadius(line, lines);
    const joinAngle = turningAngle(radius);
    const join = see(radius, joinAngle);
    const turnX = round(centre.x + join.x * scale);
    const joinY = round(centre.y + join.y * scale);
    const rowY = rowsTop + Math.floor(rowHeight * (index + 0.5)) + 0.5;
    return {
      line,
      radius,
      rowY,
      turnX,
      joinY,
      joinAngle,
      path: `M${startX} ${rowY}H${round(turnX - CORNER)}a${CORNER} ${CORNER} 0 0 0 ${CORNER} ${-CORNER}V${joinY}${orbitPath(radius, joinAngle, scale, centre)}`,
      labelWidth: Math.floor(turnX - LINE_END - startX),
    };
  });
  const height = rowsTop + rowHeight * count + (compact ? 4 : 6);
  return { width, height, scale, centre, lines, fineness: count > 10 ? 0.7 : 1, rowHeight, startX, tracks, ...holePaths(scale, centre) };
}
