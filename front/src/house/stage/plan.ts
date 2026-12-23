import type { MachineKind, PastimeKind, ShelfKind, WindowKind } from "../art/furniture";
import type { Look } from "../art/puppet";

/** Everything that tells one agent's room from another's. */
export type Household = {
  look: Look;
  shelf: ShelfKind;
  window: WindowKind;
  machine: MachineKind;
  pastime: PastimeKind;
  picture: number;
  cat: boolean;
  seed: number;
  /** The door is on the right instead of the left. */
  mirrored: boolean;
};

/** Clear height of a room, and the strip of floor in front of it. */
export const ROOM_HEIGHT = 176;
export const FLOOR = 7;

/** Rooms narrower than this have no place for everything; wider ones look empty. */
export const LEAST_WIDTH = 262;
export const MOST_WIDTH = 372;

/** Where things stand, in units from the left wall. The floor is y = 0 and up is negative. */
export type Plan = {
  width: number;
  door: number;
  shelf: number;
  /** Where somebody stands to take things from the shelf. */
  shelfSpot: number;
  stool: number;
  window: number;
  windowSpot: number;
  desk: number;
  deskSpot: number;
  machine: number;
  machineSpot: number;
  /** Between the shelf and the machine: room to walk up and down. */
  lane: readonly [number, number];
  front: number;
  picture: number | null;
  lamp: { x: number; y: number };
  candle: { x: number; y: number };
};

export function planRoom(width: number): Plan {
  const free = width - LEAST_WIDTH;
  const desk = 159 + free * 0.42;
  const machine = width - 42;
  const window = 93 + (desk - 20 - 93) / 2 + free * 0.02;
  return {
    width,
    door: 18,
    shelf: 65,
    shelfSpot: 107,
    stool: 107,
    window,
    windowSpot: window - 13,
    desk,
    deskSpot: desk - 9,
    machine,
    machineSpot: machine - 22,
    lane: [108, machine - 34],
    front: desk - 52 > 96 ? desk - 52 : 100,
    picture: free > 58 ? desk + 52 + (free - 58) * 0.12 : null,
    lamp: { x: desk - 22 + free * 0.06, y: -ROOM_HEIGHT + 36 },
    candle: { x: desk + 27, y: -58 },
  };
}

/** Seats of the helpers along the front of the room, from left to right. */
export function seatHelpers(plan: Plan, count: number) {
  const from = 52;
  const to = plan.width - 40;
  const gap = count > 1 ? Math.min(58, (to - from) / (count - 1)) : 0;
  const start = count > 1 ? (from + to - gap * (count - 1)) / 2 : plan.desk - 58;
  return Array.from({ length: count }, (_, index) => start + gap * index);
}
