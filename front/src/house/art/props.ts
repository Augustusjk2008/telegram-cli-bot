import { blossom, box, cloud, dab, ink, INK, path, piece, ring, slit, type Press } from "./press";
import type { Hands } from "./puppet";

/* Things people carry. They are drawn between the two hands of a puppet that looks to the right. */

const PAPER = "#fff3dc";
const RED = "#c22a1e";
const GOLD = "#e9b14a";
const WOOD = "#6e2f22";

export type Prop = "scroll" | "book" | "brush" | "letter" | "slip" | "cup" | "fan" | "sheet" | "plea" | "can" | "stone";

function writing(p: Press, x: number, y: number, columns: number, height: number) {
  for (let index = 0; index < columns; index += 1) ink(p, path(`M${x - index * 2.6} ${y}V${y + height * (index % 3 === 2 ? 0.55 : 1)}`), 0.7, "#6b564e");
}

export function drawProp(p: Press, prop: Prop, { near: [nx, ny], far: [fx, fy] }: Hands, t: number, dye: string) {
  const mx = (nx + fx) / 2;
  const my = (ny + fy) / 2;
  switch (prop) {
    case "scroll":
      piece(p, box(mx - 2, my - 5, 14, 19), PAPER, { band: 0.5, gap: 0, inner: () => writing(p, mx + 9.4, my - 2, 4, 12) });
      for (const y of [my - 6, my + 14]) {
        ink(p, path(`M${mx - 4.4} ${y}H${mx + 14.4}`), 2.4, WOOD);
        for (const x of [mx - 4.6, mx + 14.6]) dab(p, ring(x, y, 1.5), RED);
      }
      break;
    case "book":
      piece(p, path(`M${mx - 1} ${my + 4}L${mx - 4} ${my - 8}L${mx + 5} ${my - 10.4}L${mx + 8} ${my + 1.6}Z`), dye, { band: 0.5, gap: 0 });
      piece(p, path(`M${mx + 0.4} ${my + 2.6}L${mx - 2.2} ${my - 7.4}L${mx + 4.4} ${my - 9.2}L${mx + 7} ${my + 0.8}Z`), PAPER, { band: 0.3, gap: 0 });
      break;
    case "brush":
      ink(p, path(`M${nx + 2} ${ny - 8}L${nx + 3} ${ny + 3}`), 1.3, "#b9762b");
      piece(p, path(`M${nx + 2.2} ${ny + 2.4}L${nx + 3.9} ${ny + 2.2}L${nx + 3.6} ${ny + 6.4}Z`), INK, { band: 0, gap: 0 });
      break;
    case "letter":
      piece(p, box(nx - 1, ny - 9, 11, 14), PAPER, {
        band: 0.5, gap: 0,
        inner: () => {
          dab(p, box(nx + 2.6, ny - 9, 3.8, 14), "#e8b9a4");
          ink(p, path(`M${nx + 4.5} ${ny - 6.4}V${ny + 1}`), 0.9);
        },
      });
      break;
    case "slip":
    case "sheet":
      piece(p, box(nx, ny - 8, 10, 13), prop === "slip" ? "#d8402c" : PAPER, { band: 0.5, gap: 0, inner: () => writing(p, nx + 8, ny - 6, 3, 8.6) });
      break;
    case "plea":
      // A tablet held up: may I?
      ink(p, path(`M${nx + 1} ${ny + 6}V${ny - 10}`), 1.6, WOOD);
      piece(p, path(`M${nx - 7} ${ny - 28}C${nx - 4} ${ny - 32} ${nx + 6} ${ny - 32} ${nx + 9} ${ny - 28}V${ny - 9}H${nx - 7}Z`), RED, { band: 0.6, gap: 0.4, inner: () => ink(p, path(`M${nx + 1} ${ny - 26}V${ny - 18.6}M${nx + 1} ${ny - 14.2}V${ny - 14}`), 2.4, PAPER) });
      break;
    case "cup":
      piece(p, path(`M${nx + 0.4} ${ny - 3.6}H${nx + 6.4}C${nx + 6.4} ${ny - 0.6} ${nx + 5} ${ny + 1} ${nx + 3.4} ${ny + 1}S${nx + 0.4} ${ny - 0.6} ${nx + 0.4} ${ny - 3.6}Z`), "#d8e4e0", { band: 0.4, gap: 0 });
      ink(p, path(`M${nx + 3.4} ${ny - 6}c${1.4 * Math.sin(t * 2)}-2 ${-1.4 * Math.sin(t * 2)}-4 0-6`), 0.5, "#c9a27a");
      break;
    case "fan": {
      const { c } = p;
      c.save();
      c.translate(nx + 1, ny);
      c.rotate(0.35 + 0.22 * Math.sin(t * 3.2));
      ink(p, path("M0 3V-7"), 1.1, WOOD);
      piece(p, ring(0, -14.4, 7.6), PAPER, { band: 0.5, gap: 0, inner: () => { dab(p, blossom(-1, -14, 4), "#e4583f"); slit(p, cloud(1, -10, 2), 0.4); } });
      c.restore();
      break;
    }
    case "can":
      piece(p, path(`M${nx + 1} ${ny - 2}H${nx + 9}L${nx + 8} ${ny + 6}H${nx + 2}Z`), "#7fc4a6", { band: 0.5, gap: 0 });
      ink(p, path(`M${nx + 8.4} ${ny + 2}L${nx + 15} ${ny - 3}`), 1.2, "#5a9a80");
      for (let index = 0; index < 3; index += 1) ink(p, path(`M${nx + 16 + index * 1.4} ${ny - 1 + ((t * 14 + index * 4) % 9)}v2`), 0.6, "#2c6e8f");
      break;
    case "stone":
      dab(p, ring(nx + 4.6, ny + 1, 1.5), INK);
      break;
  }
}

/** A rolled sheet in the beak: how messages travel between this house and the world. `flap` runs with the wings. */
export function drawPigeon(p: Press, flap: number, letter: boolean) {
  const lift = Math.sin(flap * Math.PI * 2);
  if (letter) {
    piece(p, path("M10-2.6H19V1H10Z"), PAPER, { band: 0.4, gap: 0 });
    dab(p, box(13.4, -2.6, 2, 3.6), RED);
  }
  piece(p, path("M-14 2C-9-2-3-5 4-5C7-8.4 12-7 11.6-3.4L15-2L11-.8C9 3 3 5-4 4.6L-15 6.6Z"), "#f4f0e6", { band: 0.6, gap: 0 });
  dab(p, ring(8.8, -4.2, 0.8), INK);
  piece(p, path(`M-5-1C-6 ${-5 - lift * 9} -11 ${-8 - lift * 13} -17 ${-8 - lift * 15}C-11 ${-2 - lift * 7} -4 1 4 0Z`), "#cfd8dc", { band: 0.6, gap: 0, inner: () => slit(p, path(`M-13 ${-7 - lift * 12}L-3-1M-9 ${-6 - lift * 11}L0-1`), 0.4) });
}

/** The cat of the house. */
export function drawCat(p: Press, coat: string, t: number, curled: boolean) {
  if (curled) {
    piece(p, path("M-13 0C-15-9-7-13 1-12C10-11 14-5 12 0Z"), coat, { band: 0.6, gap: 0, inner: () => { slit(p, path("M-9-2C-9-7-4-9 1-8.4"), 0.4); } });
    piece(p, path("M5-2C3-7 5-11 6-14L9-11H12L15-14C16.6-10 16.4-4 13-1.4C10 .4 7 .2 5-2Z"), coat, { band: 0.6, gap: 0 });
    ink(p, path("M8.6-6.4q1.2 1 2.2 0M12.4-6.4q1.2 1 2.2 0"), 0.5);
    return;
  }
  const tail = Math.sin(t * 1.4) * 3;
  ink(p, path(`M-8-3C-15-3-16-10 ${-14 + tail}-15`), 3.2, coat);
  piece(p, path("M-9 0C-11-8-5-16 2-17L7-15C9-9 8-4 8 0Z"), coat, { band: 0.6, gap: 0 });
  piece(p, path("M0-17C-1-22 1-25 1-28L4.6-25.4H8L11.6-28C12-24 13-21 11-17.4C8-14.6 3-14.4 0-17Z"), coat, { band: 0.6, gap: 0 });
  ink(p, path("M3.4-20.6h1.4M8-20.6h1.4"), 0.8);
}
