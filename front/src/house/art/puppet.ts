import { blossom, box, Carvings, cloud, dab, hole, ink, INK, path, piece, ring, sea, shade, slit, type Press } from "./press";

/*
 * A shadow puppet: nine pieces of leather pinned at waist, neck, shoulders, elbows and wrists.
 * Units: a grown person is 100 high without the hat. Everyone is drawn facing right.
 */

export type Face = "lady" | "youth" | "elder" | "child";
export type Hat = "scholar" | "official" | "kerchief" | "straw" | "bun" | "buns" | "crown" | "knot" | "lotus" | "phoenix";
export type Motif = "blossom" | "cloud" | "round" | "scale";
export type Look = { face: Face; hat: Hat; dye: string; trim: string; sash: string; motif: Motif };

const RED = "#c22a1e";
const SKIN = "#fff3dc";
const GOLD = "#e9b14a";
const JADE = "#7fc4a6";

const FACE = path("M1.6 2.5C1.7-.6 2-2 3.1-3C4.8-2.7 6.4-3.3 6.8-4.9C6.9-5.6 6.4-6 6.3-6.4C7-6.6 7.4-7.1 7.1-7.7C7.6-8 7.8-8.7 7.2-9.1C7.3-9.6 7.7-9.8 8.4-10C9.7-10.3 10.1-11 9.5-11.7C8.6-12.8 7.8-14.2 7.6-15.5C8.2-17.4 7.5-20.2 5-21.6C1.5-23.4-5.5-22.6-7.2-16.5C-8.2-12-6.4-7.5-4.4-5.4C-3.9-3.4-3.9-1-4.2 2.5Z");
const HAIR = path("M6.9-19.6C5.2-23.6 1-24.9-2.6-24.2C-7-23.2-9.2-19-8.8-14.4C-8.5-10.4-7-6.6-4.8-4.6C-3.6-5.6-2.6-7.4-2.3-9.2C-3.2-10.6-3.2-12.6-1.9-13.4C-.9-13.9 0-13.4.3-12.4C1-14.6 2-16.6 3.4-18C4.6-19 5.8-19.2 6.9-19.6Z");

function drawFace(p: Press, look: Look, asleep: boolean) {
  piece(p, FACE, SKIN, { band: 0.55, gap: 0 });
  const soft = look.face === "lady" || look.face === "child";
  if (p.lit && soft) {
    p.c.save();
    p.c.globalAlpha *= 0.4;
    dab(p, ring(3.9, -10.2, 1.7), "#e4583f");
    p.c.restore();
  }
  if (asleep) ink(p, path("M3-12.9C4.4-11.9 6-12 7.2-13.2"), 0.75);
  else {
    ink(p, path("M2.9-13.2C4.2-14.6 6-14.8 7.4-14.1"), 0.7);
    ink(p, path("M3.5-13C4.7-12.6 5.9-12.9 6.8-13.6"), 0.34);
    if (p.lit) dab(p, ring(5.5, -13.7, 0.62), INK);
  }
  if (soft) ink(p, path("M2.7-16.4C4-17.9 6-17.9 7.5-16.9"), 0.42);
  else ink(p, path("M2.6-16C4.2-17.5 6-18 7.8-18.1"), look.face === "elder" ? 0.7 : 0.95, look.face === "elder" ? "#8d8078" : undefined);
  dab(p, path("M5.4-7.8C6.1-8.5 7-8.3 7.4-7.9C7-7.2 6.2-7 5.4-7.8Z"), RED);
  ink(p, path("M-1.9-13.1C-.7-13.7.2-12.7-.2-11.4C-.5-10.4-1.4-10.2-1.7-10.9"), 0.42);
}

function drawHat(p: Press, look: Look, hair: string) {
  const { dye, hat } = look;
  switch (hat) {
    case "scholar":
      piece(p, path("M7.4-19.4C7.8-23.4 6.8-29.6 4.6-32.6C1-34-5.4-33.4-8-30.6C-9.6-26.6-9.8-21.4-9.2-17.6C-4.4-16-1.6-17.4 1.6-18.6C3.8-19.3 5.6-19.6 7.4-19.4Z"), dye, {
        band: 0.7, gap: 0.5,
        inner: () => {
          slit(p, path("M-9-21.6C-3-20.6 2-21.8 7.4-23"), 0.5);
          slit(p, cloud(-0.6, -27.2, 3), 0.55);
        },
      });
      dab(p, path("M4.4-24.9L6.4-23.4L5.4-21.2L3.5-22.6Z"), GOLD);
      break;
    case "official":
      piece(p, path("M-6-21.5C-13-23.4-19-23-23.6-20.6C-19-18.4-12-18.4-6-19.6Z"), INK, { band: 0, gap: 0, inner: () => slit(p, path("M-8-20.7C-13-21.6-18-21.4-21-20.7"), 0.5) });
      piece(p, path("M7.6-19.2C8-21.8 7.2-24.4 5.4-25.6C5.8-29.6 3-32.8-1.6-33C-6.6-33-9.4-29.6-9-25.6C-10.2-23-10-19.6-9.4-17.4C-4-16.2 2.6-18.6 7.6-19.2Z"), INK, {
        band: 0, gap: 0,
        inner: () => {
          slit(p, path("M-9.2-24.8C-4-23.8 1-24.4 5.6-25.6"), 0.5);
          slit(p, blossom(-1.6, -28.4, 2.6), 0.4);
          dab(p, path("M4.4-23.6L6.8-23.4L6.7-20.8L4.2-20.6Z"), JADE);
        },
      });
      break;
    case "kerchief":
      piece(p, path("M7.2-19.5C7-24 2.6-26.6-2.4-26C-7.8-25.2-10-21-9.4-15.8C-6.4-15.2-3.6-17 0-18.2C2.6-19 5-19.6 7.2-19.5Z"), dye, {
        band: 0.6, gap: 0.4,
        inner: () => { for (const [x, y] of [[-6, -20], [-1.6, -22.4], [2.8, -21.8]]) hole(p, blossom(x, y, 1.5)); },
      });
      piece(p, path("M-8.4-18.4C-11.6-20.6-14.4-20-15.2-17.4C-12.6-16.6-10.4-16.6-8.6-16.4C-10.6-14.6-11.8-12.4-11.4-10.2C-9.2-11-8-13.6-7.6-15.8Z"), dye, { band: 0.5, gap: 0 });
      break;
    case "straw":
      piece(p, path("M14-17.4C8-20 4-25.6-.8-30.4C-4.8-26-10-19.6-16.4-16.2C-8-14.6 6-15.4 14-17.4Z"), "#d9a552", {
        band: 0.7, gap: 0.4,
        inner: () => {
          for (let index = -5; index <= 5; index += 1) ink(p, path(`M-.8-30.4L${index * 3 - 1}-14`), 0.28, "#8a5a24");
          slit(p, path("M-8-22.2C-3-21 3-21.4 6.4-22.4"), 0.4);
        },
      });
      break;
    case "bun":
      piece(p, path("M-1-23C-4.4-28.4-10.4-30-13-26.6C-15.2-23.4-13-18.8-8.4-18.4Z"), hair, { band: 0, gap: 0, inner: () => slit(p, path("M-3-23.6C-6-27.4-10.4-27.6-11.4-24.8C-12-22.4-10-20.6-8-21"), 0.24) });
      piece(p, path("M1.6-23.8C1-29-2.8-32.6-6.4-31C-8.6-29.4-7.4-25.4-3.6-23.6Z"), hair, { band: 0, gap: 0 });
      ink(p, path("M-14.6-19.4L-3-26.6"), 0.7, GOLD);
      dab(p, ring(-14.8, -19.3, 1), JADE);
      dab(p, blossom(-1.8, -24.4, 2.7), RED);
      dab(p, ring(-1.8, -24.4, 0.7), GOLD);
      ink(p, path("M3.6-21.4C4.4-19.4 4.2-18 4.4-16.6"), 0.4, GOLD);
      dab(p, ring(4.4, -16, 0.7), RED);
      break;
    case "buns":
      for (const [x, y] of [[-6.6, -24.4], [1.4, -26]]) {
        piece(p, ring(x, y, 3.7), hair, { band: 0, gap: 0, inner: () => slit(p, ring(x, y, 2), 0.3) });
        ink(p, ring(x + 0.4, y + 3.3, 1.2), 0.9, RED);
      }
      break;
    case "crown":
      piece(p, path("M7.4-19.4C7.8-23.6 6.6-29 3.4-31.6C-.6-33.4-6.6-32.4-8.8-28.8C-10-25.4-9.8-20.6-9.2-17.6C-4.4-16-1.6-17.4 1.6-18.6C3.8-19.3 5.6-19.6 7.4-19.4Z"), RED, { band: 0.7, gap: 0.5, inner: () => slit(p, path("M-9-22C-3-21 2-22 7.4-23.4"), 0.6) });
      for (const [x, y, r] of [[4.2, -28.6, 3.2], [-1.4, -32, 2.8], [-6.8, -30.4, 2.4]]) {
        dab(p, blossom(x, y, r), GOLD);
        dab(p, ring(x, y, r * 0.26), RED);
      }
      piece(p, path("M-7-20.4C-13-23.6-19-23.4-23-20.2C-18.4-18-12-17.6-7-18.4Z"), GOLD, { band: 0.6, gap: 0 });
      break;
    case "knot":
      piece(p, path("M-6.4-23.6C-12-25-17-22.4-21-24.4C-19-20-14-18.6-8.4-20.4C-13-17-16.4-12-17.6-6.4C-12.4-8.4-8.6-13-6.8-18.4Z"), dye, { band: 0.5, gap: 0.3 });
      piece(p, path("M-6.6-23C-9-29-5.4-33.4-1.4-32.4C2.4-31.2 2.4-26.4-.6-23.6Z"), hair, { band: 0, gap: 0, inner: () => slit(p, path("M-5-24.6C-6-28.6-4-31-1.6-30.6"), 0.26) });
      piece(p, path("M-7-24.8L.4-25.4L.2-22.6L-7-22Z"), GOLD, { band: 0.4, gap: 0 });
      ink(p, path("M-10.6-25.4L4-22.6"), 0.7, JADE);
      break;
    case "lotus":
      for (const [turn, tone] of [[-0.9, 0.82], [0.62, 0.82], [-0.45, 0.92], [0.24, 0.92], [-0.1, 1]] as const) {
        const { c } = p;
        c.save();
        c.translate(-1.6, -22.4);
        c.rotate(turn);
        piece(p, path("M-3.4 0C-4.6-4.6-2-9 0-11.4C2-9 4.6-4.6 3.4 0Z"), shade(GOLD, tone), { band: 0.5, gap: 0 });
        c.restore();
      }
      piece(p, path("M-7.4-23.4C-4-22 1-22 4.4-23.4L3.8-20.6C.6-19.6-3.6-19.6-7-20.6Z"), RED, { band: 0.4, gap: 0 });
      ink(p, path("M-12-22.4L8.6-21.4"), 0.6, JADE);
      break;
    case "phoenix":
      piece(p, path("M-4-23C-9-27-13.6-26-14.6-21.6C-14.4-18-11-16.6-8.2-17.4Z"), hair, { band: 0, gap: 0 });
      piece(p, path("M7.2-20C6.6-25 2-28.6-3-28C-7-27.4-9-24.4-9-20.6C-4-19 2-19.4 7.2-20Z"), GOLD, { band: 0.5, gap: 0.3, inner: () => slit(p, sea(-10, 9, -19.4, 2.6, 5, 2), 0.36) });
      piece(p, path("M5-26.4C7-30 9.6-31 12-30.4C10.6-29.6 10.6-28.4 10.4-27C9-25.4 7-25.2 5-26.4ZM-2-28C-4-33-9-35-13.6-33.4C-10.6-32-9.6-29.6-8.4-26.6Z"), RED, { band: 0.4, gap: 0 });
      for (const x of [2.6, 4.6]) ink(p, path(`M${x + 3.4}-20.6V-15.6`), 0.42, GOLD);
      dab(p, ring(6, -15, 0.7), RED);
      dab(p, ring(8, -15, 0.7), RED);
      break;
  }
}

function drawHead(p: Press, look: Look, asleep: boolean) {
  drawFace(p, look, asleep);
  const hair = look.face === "elder" ? "#cfc5b8" : INK;
  if (look.face === "elder") {
    piece(p, path("M2.2-8.6C3.2-6.6 5-5.9 7-6.4C8.4-2 7.4 6 3 13C2.6 6-.4 0 .4-6Z"), "#f3ede0", {
      band: 0.5, gap: 0,
      inner: () => { for (const [a, b] of [[1.6, 0], [3.2, 0.6], [4.9, 1.4]]) ink(p, path(`M${a}-5C${a + 0.8 + b * 0.4} 0 ${a + 0.6} 5 ${a + 0.6 - b * 0.3} 11`), 0.3, "#9c9084"); },
    });
    ink(p, path("M5.6-8.9C6.2-7.6 7.4-6.6 9-6.9"), 0.8, "#d8cfc0");
  }
  piece(p, HAIR, hair, {
    band: 0, gap: 0,
    inner: () => {
      for (let index = 0; index < 4; index += 1) slit(p, path(`M${5.4 - index * 0.9} ${-20.6 - index * 0.7}C${0.6 - index * 1.6} ${-22.6 + index * 0.7} ${-4.6 - index * 0.5} ${-19 + index * 1.2} ${-3.9 - index * 0.3} ${-11 + index * 1.8}`), 0.22);
    },
  });
  drawHat(p, look, hair);
}

function drawMotif(p: Press, { motif, trim }: Look, x: number, y: number, r: number) {
  if (motif === "cloud") slit(p, cloud(x, y, r * 0.8), 0.6);
  else if (motif === "round") {
    slit(p, ring(x, y, r), 0.55);
    hole(p, blossom(x, y, r * 0.86, 0, 8));
    if (p.lit) dab(p, ring(x, y, r * 0.2), trim);
  } else if (motif === "blossom") {
    hole(p, blossom(x, y, r * 0.7));
    if (p.lit) dab(p, ring(x, y, r * 0.16), trim);
  }
}

const TORSO = path("M-6.6 1.5C-7.8-8-8.8-16-7.8-23C-7.1-27.6-4.8-30.8-1.8-31.8L2.6-31.4C5.6-29.8 7.7-26 8.2-21.4C8.7-15 7.7-7 7 1.5Z");
const COLLAR = path("M5.4-32.5L-5.6-10L-8.4-13L-1-33Z");
const PANEL_FRONT = path("M-4.4-1L7.1-1C8.8 10 10.9 26 12.6 38.6C8.4 41 1 41.4-3.6 39.8C-3.8 26-4.6 12-4.4-1Z");
const PANEL_BACK = path("M-7-1L3-1C3.4 14 3 28 2.4 40C-3 41.4-9.8 41-13.6 38.2C-11.2 26-8.4 11-7-1Z");
const SEAT = path("M-7.6-1L7-1C13-1.6 20-1 22.6 3C24.6 8 23.4 16 24.6 24.6C20 26.6 13 26.6 9.4 25.4C9.6 18 9 13 6.6 9.8C0 11.4-7 10.6-10.6 7.4C-10-1-8.4 0-7.6-1Z");
const KNEEL = path("M-7.6-1L7-1C12 2 19.6 5.6 21.6 10.4C22.6 14 20 16 16 16H-15C-19.6 16-19.6 11-15.6 8.6C-11 6.4-9 3-7.6-1Z");

function hem(p: Press, look: Look, top: number, left: number, right: number, bottom: number) {
  if (p.lit) {
    p.c.fillStyle = look.trim;
    p.c.fillRect(left, top, right - left, bottom - top);
  }
  slit(p, path(`M${left} ${top}H${right}`), 0.6);
  slit(p, sea(left, right, bottom, 3.6, 3, 3), 0.5);
}

const FAR = 0.78;

/** Pieces that keep their shape; each is drawn once and then only moved. Box: left, top, right, bottom. */
const PARTS = {
  head: { box: [-26, -37, 17, 15], draw: (p: Press, look: Look) => drawHead(p, look, false) },
  asleep: { box: [-26, -37, 17, 15], draw: (p: Press, look: Look) => drawHead(p, look, true) },
  torso: {
    box: [-12, -35, 12, 6],
    draw: (p: Press, look: Look) => {
      piece(p, TORSO, look.dye, {
        inner: () => {
          if (look.motif === "scale") slit(p, sea(-12, 12, 2, 3.1, 14, 2), 0.42);
          else drawMotif(p, look, -0.6, -13.4, 5.6);
          piece(p, COLLAR, look.trim, { band: 0.45, gap: 0.35 });
          ink(p, path("M6.8-31L-2-12.4"), 0.4, SKIN);
        },
      });
      piece(p, path("M-7.3-1.6C-2.6-.4 2.6-.4 7.6-1.6L7.4 2.6C2.6 3.8-2.6 3.8-7.1 2.6Z"), look.sash, {
        band: 0.5, gap: 0,
        inner: () => { for (const x of [-4.4, -0.6, 3.2]) dab(p, box(x, 0.2, 2.4, 2), GOLD); },
      });
    },
  },
  front: {
    box: [-8, -3, 17, 43],
    draw: (p: Press, look: Look) => piece(p, PANEL_FRONT, look.dye, {
      inner: () => {
        hem(p, look, 31.4, -16, 16, 41.5);
        drawMotif(p, look, 2.6, 17, 4.6);
        slit(p, path("M-2.4 0C-2.2 12-1.8 22-1.6 31"), 0.4);
      },
    }),
  },
  back: {
    box: [-17, -3, 7, 43],
    draw: (p: Press, look: Look) => piece(p, PANEL_BACK, shade(look.dye, FAR), {
      inner: () => {
        hem(p, look, 31.4, -16, 16, 41.5);
        slit(p, path("M-5 2C-6.4 14-8 24-9 31"), 0.4);
      },
    }),
  },
  seat: {
    box: [-14, -4, 28, 29],
    draw: (p: Press, look: Look) => piece(p, SEAT, look.dye, {
      inner: () => {
        hem(p, look, 17, 6, 28, 26.4);
        drawMotif(p, look, 14, 7.4, 4.2);
        slit(p, path("M-6 2C2 4 10 3 17 1.6"), 0.4);
      },
    }),
  },
  kneel: {
    box: [-20, -4, 25, 19],
    draw: (p: Press, look: Look) => piece(p, KNEEL, look.dye, {
      inner: () => {
        hem(p, look, 9.4, -21, 24, 16.4);
        slit(p, path("M-5 1C-7 5-10 8-13 9"), 0.4);
      },
    }),
  },
  boot: {
    box: [-6, -10, 12, 6],
    draw: (p: Press) => {
      piece(p, path("M-3.2-8L2.8-8C3-3.6 3.4-2 5.8-1.1C8.4-.3 9.4.6 9.4 1.8L-3.4 1.8Z"), INK, { band: 0, gap: 0, inner: () => slit(p, path("M-3-1.4C0-.8 3-.8 5.4-1.1"), 0.4) });
      piece(p, path("M-3.6 1.6L9.5 1.6C10 2.6 9.8 3.6 9.2 4L-3.4 4Z"), SKIN, { band: 0.4, gap: 0 });
    },
  },
  nearArm: { box: [-8, -7, 8, 20], draw: (p: Press, look: Look) => drawUpperArm(p, look.dye) },
  farArm: { box: [-8, -7, 8, 20], draw: (p: Press, look: Look) => drawUpperArm(p, shade(look.dye, FAR)) },
  hand: {
    box: [-4, -4, 8, 4],
    draw: (p: Press) => piece(p, path("M-1.6-1.5C.4-2.2 2.4-1.9 4.4-1.4C5.6-1 5.6-.2 4.6.1C5 .7 4.4 1.4 3.4 1.4C1.8 2-.4 2-1.8 1.4Z"), SKIN, { band: 0.42, gap: 0 }),
  },
} satisfies Record<string, { box: readonly [number, number, number, number]; draw: (p: Press, look: Look) => void }>;

type Part = keyof typeof PARTS;

function drawUpperArm(p: Press, dye: string) {
  piece(p, path("M-4.8-2.6C-5.4 4-4.6 11-3.9 15.4C-1.6 17.6 2.5 17.4 4 15.2C5 9 5.2 3 4.6-2.2C2-5.2-2.4-5.2-4.8-2.6Z"), dye, {
    band: 0.8, gap: 0.5,
    inner: () => {
      slit(p, cloud(0, 6, 2.6), 0.5);
      slit(p, ring(0, 0, 1.1), 0.5);
    },
  });
}

/** The forearm in a wide sleeve that hangs from it and trails behind every movement. */
function drawSleeve(p: Press, look: Look, near: boolean, ex: number, ey: number, wx: number, wy: number, sway: number) {
  const dye = near ? look.dye : shade(look.dye, FAR);
  const length = Math.hypot(wx - ex, wy - ey) || 1;
  const ux = (wx - ex) / length;
  const uy = (wy - ey) / length;
  const flat = Math.abs(ux);
  const drop = 8 + 8 * flat;
  const wide = 5 + 5 * flat;
  const top = [ex + uy * 3.4, ey - ux * 3.4];
  const cuff = [wx + uy * 2.6, wy - ux * 2.6];
  const front = [wx + 1.6 + sway * 0.8, wy + drop];
  const back = [wx - wide + sway, wy + drop + 1.2];
  const pit = [ex - 2.6 * Math.sign(ux || 1) * flat + sway * 0.3, ey + 4.5 + 1.5 * flat];
  const shape = path(
    `M${top}L${cuff}Q${[wx + 2.6 + sway * 0.3, wy + drop * 0.45]} ${front}Q${[wx - wide * 0.4 + sway, wy + drop + 2.6]} ${back}`
    + `Q${[(ex + wx) / 2 - wide * 0.3 + sway * 0.5, (ey + wy) / 2 + drop * 0.72]} ${pit}Q${[ex - 4, ey + 1]} ${top}Z`,
  );
  piece(p, shape, dye, {
    band: 0.8, gap: 0.5,
    inner: () => {
      const { c } = p;
      c.save();
      c.lineWidth = 5.4;
      c.strokeStyle = p.lit ? look.trim : p.base;
      c.stroke(path(`M${wx + 2.4 + sway * 0.4} ${wy - 2}L${front[0]} ${front[1] + 1}L${back[0]} ${back[1] + 1}`));
      c.restore();
      slit(p, path(`M${wx - 1.6 + sway * 0.3} ${wy - 2}Q${wx - 1 + sway * 0.6} ${wy + drop * 0.6} ${back[0] + 0.6} ${back[1] - 3}`), 0.45);
      if (flat > 0.45) hole(p, blossom((ex + wx) / 2 - 1 + sway * 0.4, (ey + wy) / 2 + drop * 0.42, 1.9));
    },
  });
}

/** Where every pin of a puppet is. Hands are given from the shoulder: forward, and down. */
export type Pose = {
  /** Height of the waist over the floor. */
  hip: number;
  /** Trunk and head, forward in radians. */
  lean: number;
  nod: number;
  nx: number;
  ny: number;
  fx: number;
  fy: number;
  /** Near and far foot: forward, up. */
  ax: number;
  ay: number;
  bx: number;
  by: number;
  /** 0 stands, 1 sits on a stool, 2 kneels on the floor. */
  sit: number;
};

const UPPER = 15;
const FORE = 14;

/** Elbow and wrist of an arm that reaches for a point; it stretches out when the point is too far. */
function reach(sx: number, sy: number, tx: number, ty: number) {
  let dx = tx - sx;
  let dy = ty - sy;
  let d = Math.hypot(dx, dy) || 0.01;
  const most = UPPER + FORE - 0.3;
  if (d > most) {
    dx *= most / d;
    dy *= most / d;
    d = most;
  }
  if (d < 4) {
    dx *= 4 / d;
    dy *= 4 / d;
    d = 4;
  }
  const along = (UPPER * UPPER - FORE * FORE + d * d) / (2 * d);
  const off = Math.sqrt(Math.max(0, UPPER * UPPER - along * along));
  return { ex: sx + dx / d * along - dy / d * off, ey: sy + dy / d * along + dx / d * off, wx: sx + dx, wy: sy + dy };
}

function drawPart(p: Press, carvings: Carvings, look: Look, part: Part, x: number, y: number, turn: number) {
  const { box: reach, draw } = PARTS[part];
  carvings.place(p, `${part} ${look.face} ${look.hat} ${look.dye} ${look.trim} ${look.motif}`, reach, (press) => draw(press, look), x, y, turn);
}

export type Hands = { near: readonly [number, number]; far: readonly [number, number] };

/** Draws a puppet that stands at the origin and looks to the right. `held` is drawn between its hands. */
export function drawPuppet(
  p: Press, carvings: Carvings, look: Look, q: Pose, sway: number, asleep: boolean, held?: (hands: Hands) => void,
) {
  const sin = Math.sin(q.lean);
  const cos = Math.cos(q.lean);
  /** A point of the trunk, given from the waist. */
  const trunk = (x: number, y: number) => [x * cos - y * sin, -q.hip + x * sin + y * cos] as const;
  const shoulderNear = trunk(-0.6, -28);
  const shoulderFar = trunk(1.4, -28);
  const near = reach(...shoulderNear, shoulderNear[0] + q.nx, shoulderNear[1] + q.ny);
  const far = reach(...shoulderFar, shoulderFar[0] + q.fx, shoulderFar[1] + q.fy);
  const arm = (side: "near" | "far") => {
    const { ex, ey, wx, wy } = side === "near" ? near : far;
    const [sx, sy] = side === "near" ? shoulderNear : shoulderFar;
    const turn = Math.atan2(wy - ey, wx - ex);
    drawPart(p, carvings, look, "hand", wx + Math.cos(turn) * 1.5, wy + Math.sin(turn) * 1.5, turn);
    drawSleeve(p, look, side === "near", ex, ey, wx, wy, sway);
    drawPart(p, carvings, look, side === "near" ? "nearArm" : "farArm", sx, sy, Math.atan2(ey - sy, ex - sx) - Math.PI / 2);
  };
  const boot = (x: number, up: number) => drawPart(p, carvings, look, "boot", x, -4 - up, up > 0.2 ? Math.min(0.5, up * 0.09) : 0);

  arm("far");
  if (q.sit === 2 && q.hip < 27) drawPart(p, carvings, look, "kneel", 0, -q.hip, 0);
  else if (q.sit === 1 && q.hip < 39) {
    boot(16, 0);
    boot(20, 0);
    drawPart(p, carvings, look, "seat", 0, -q.hip, 0);
  } else {
    // On the way down the robe folds up on the floor.
    const { c } = p;
    const robe = (part: "front" | "back", turn: number) => {
      c.save();
      c.translate(0, -q.hip);
      if (q.hip < 45) c.scale(1, q.hip / 45);
      drawPart(p, carvings, look, part, 0, 0, turn);
      c.restore();
    };
    boot(q.bx, q.by);
    robe("back", -(q.bx + 4) / 52 + 0.03);
    boot(q.ax, q.ay);
    robe("front", -(q.ax - 5) / 52 - 0.03);
  }
  drawPart(p, carvings, look, "torso", 0, -q.hip, q.lean);
  drawPart(p, carvings, look, asleep ? "asleep" : "head", ...trunk(0.6, -29.4), q.lean * 0.5 + q.nod);
  held?.({ near: [near.wx, near.wy], far: [far.wx, far.wy] });
  arm("near");
}

/** Head and shoulders, for a list of names: everything above the breast, with the breast at y = 0. */
export const BUST_REACH = [-24, -46, 18, 0] as const;

export function drawBust(p: Press, look: Look) {
  const { c } = p;
  c.save();
  c.beginPath();
  c.rect(BUST_REACH[0], BUST_REACH[1], BUST_REACH[2] - BUST_REACH[0], BUST_REACH[3] - BUST_REACH[1]);
  c.clip();
  c.translate(0, 16);
  c.save();
  c.translate(1.4, -28);
  drawUpperArm(p, shade(look.dye, FAR));
  c.restore();
  PARTS.torso.draw(p, look);
  c.save();
  c.translate(0.6, -29.4);
  drawHead(p, look, false);
  c.restore();
  c.save();
  c.translate(-0.6, -28);
  drawUpperArm(p, look.dye);
  c.restore();
  c.restore();
}
