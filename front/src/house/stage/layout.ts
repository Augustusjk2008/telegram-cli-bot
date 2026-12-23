import { FLOOR, LEAST_WIDTH, MOST_WIDTH, ROOM_HEIGHT } from "./plan";

/*
 * How the house is built for a given number of agents and a given window. Lengths are in units of the
 * drawing (a person is 100 high) unless they end in `Px`; `unit` is the size of a unit in CSS pixels.
 */

export const COLUMN = 9;
export const EAVE = 27;
export const OVERHANG = 34;
/** Height of the top roof, with the ridge and its finial. */
export const ROOF = 96;
const TERRACE = 24;
const PLATE = 30;

export type Storey = { x: number; y: number; width: number; count: number };
export type RoomBox = { x: number; y: number; storey: number };

export type House = {
  unit: number;
  /** Size of the whole picture in units; higher than the window when it has to be scrolled. */
  width: number;
  height: number;
  roomWidth: number;
  roomHeight: number;
  /** Strip under every room that carries its name. */
  plate: number;
  storeys: readonly Storey[];
  /** One for every agent, in the order of the agents: from the top storey down. */
  rooms: readonly RoomBox[];
  /** Level of the terrace and of the water. */
  ground: number;
  water: number;
};

/** Rooms on every storey, from the ground up: each one about a room shorter than the one below. */
export function stackRooms(count: number, storeys: number, most = Infinity) {
  const stack: number[] = [];
  let left = count;
  for (let above = storeys - 1; above >= 0; above -= 1) {
    const even = left / (above + 1) + above / 2;
    const here = above === 0 ? left : Math.min(most, Math.max(1, Math.min(left - above, Math.round(even))));
    stack.push(here);
    left -= here;
  }
  return stack;
}

type Window = {
  width: number;
  height: number;
  count: number;
  portrait: boolean;
  /** Device pixels to a CSS pixel: rooms are whole device pixels wide, so that they stay sharp. */
  dpr?: number;
};

const LEAST_UNIT = 0.46;
/** Sky over the house on a phone, in CSS pixels: the moon and the inscription stand in it. */
const PORTRAIT_SKY = 92;

export function buildHouse({ width, height, count, portrait, dpr = 1 }: Window): House {
  const rooms = Math.max(1, count);
  const plateLeast = portrait ? 34 : 25;
  const roomHeight = ROOM_HEIGHT + FLOOR;
  const marginPx = portrait ? 12 : 30;

  const build = (stack: readonly number[], unit: number) => {
    const base = Math.max(...stack);
    const plate = Math.max(PLATE, plateLeast / unit);
    const space = (width - 2 * marginPx) / unit - 2 * (portrait ? 6 : OVERHANG) - (base + 1) * COLUMN;
    const roomWidth = Math.min(MOST_WIDTH, space / base);
    return { base, plate, roomWidth };
  };
  const heightOf = (storeys: number, plate: number) => ROOF + storeys * (roomHeight + plate) + (storeys - 1) * EAVE + TERRACE;

  let stack: number[] = [];
  let unit = 0;
  let best = 0;
  if (portrait) {
    const across = width >= 620 ? 3 : 2;
    const storeys = Math.ceil(rooms / across);
    // A tower, as wide as the screen and as high as it has to be.
    stack = Array.from({ length: storeys }, (_, index) => index < storeys - 1 ? across : rooms - across * (storeys - 1));
    unit = Math.min(1.15, (width - 2 * marginPx - 12) / (Math.min(across, rooms) * (LEAST_WIDTH + 8) + (across + 1) * COLUMN));
  } else {
    const free = height - Math.max(44, height * 0.09) - 22;
    // A plate takes its share of the drawing, but never less than its text needs.
    const highest = (storeys: number) => Math.min(free / heightOf(storeys, PLATE), (free - storeys * plateLeast) / heightOf(storeys, 0));
    for (let storeys = 1; storeys <= Math.min(7, rooms); storeys += 1) {
      const candidate = stackRooms(rooms, storeys);
      const base = Math.max(...candidate);
      const wide = (width - 2 * marginPx) / (base * LEAST_WIDTH + (base + 1) * COLUMN + 2 * OVERHANG);
      const next = Math.min(wide, highest(storeys), 1.5);
      // Large people first, then rooms with space around them.
      const score = next * (Math.min(MOST_WIDTH, build(candidate, next).roomWidth) / LEAST_WIDTH) ** 0.4;
      if (score > best) {
        best = score;
        unit = next;
        stack = candidate;
      }
    }
    // Rooms never get so small that nobody can be told apart. Then the house takes the whole height of
    // the window, and more of it if there are too many to live side by side.
    if (unit < LEAST_UNIT) {
      unit = LEAST_UNIT;
      const most = Math.max(1, Math.floor(((width - 2 * marginPx) / unit - 2 * OVERHANG - COLUMN) / (LEAST_WIDTH + COLUMN)));
      stack = [];
      for (let storeys = 1; stack.length === 0 || (storeys <= rooms && highest(storeys) >= unit); storeys += 1) {
        const candidate = stackRooms(rooms, storeys, most);
        if (Math.max(...candidate) <= most) stack = candidate;
      }
    }
  }

  const { plate, roomWidth: wished } = build(stack, unit);
  const pixel = unit * dpr;
  const roomWidth = Math.round(Math.max(LEAST_WIDTH, wished) * pixel) / pixel;
  const full = width / unit;
  const total = heightOf(stack.length, plate);
  // What is left over goes to the sky and to the river.
  const least = { top: (portrait ? PORTRAIT_SKY : 22) / unit, river: portrait ? 96 : Math.max(44, height * 0.09) / unit };
  const spare = Math.max(0, height / unit - total - least.top - least.river);
  const river = least.river + spare * 0.36;
  const top = least.top + spare * 0.64;
  // On a phone the corners of the eaves run off the screen.
  const across = portrait ? full : Math.max(full, Math.max(...stack) * (roomWidth + COLUMN) + COLUMN + 2 * OVERHANG);
  const storeys: Storey[] = [];
  const boxes: RoomBox[] = [];
  let y = top + ROOF;
  // From the top down, so that the first agents live in the pavilion on the roof.
  for (let index = stack.length - 1; index >= 0; index -= 1) {
    const here = stack[index];
    const storeyWidth = here * roomWidth + (here + 1) * COLUMN;
    const x = Math.round((across - storeyWidth) / 2 * pixel) / pixel;
    storeys.push({ x, y, width: storeyWidth, count: here });
    for (let room = 0; room < here; room += 1) boxes.push({ x: x + COLUMN + room * (roomWidth + COLUMN), y, storey: storeys.length - 1 });
    y += roomHeight + plate + (index > 0 ? EAVE : 0);
  }
  // The main agent is the first of all and gets the middle of the top storey.
  const [{ count: topCount }] = storeys;
  const middle = Math.floor((topCount - 1) / 2);
  if (middle > 0) boxes.unshift(...boxes.splice(middle, 1));
  return {
    unit, width: across, height: Math.max(height / unit, y + TERRACE + river), roomWidth, roomHeight, plate, storeys, rooms: boxes, ground: y, water: y + TERRACE,
  };
}
