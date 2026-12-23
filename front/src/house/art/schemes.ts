import type { Scheme } from "../stage/scene";
import type { Outdoors } from "./scenery";

/** Night is indigo paper with lines of gold; day is rice paper with lines of ink. */
export type HouseScheme = "night" | "day";

export const OUTDOORS: Record<HouseScheme, Outdoors> = {
  night: {
    sky: ["#0d1430", "#101837", "#131d41", "#17234c", "#1c2a57", "#233365"],
    moon: "#fdf0c8",
    wall: "#121a38",
    roof: "#0f1732",
    water: "#0b122b",
    ripple: "#1c2648",
    line: "#94865f",
    faint: "#474a5c",
  },
  day: {
    sky: ["#e8dcc0", "#ebe0c8", "#eee5d0", "#f2ead8", "#f6f0e1", "#fbf6ec"],
    moon: "#d8452e",
    wall: "#eee4cd",
    roof: "#e6dabe",
    water: "#dfd8c2",
    ripple: "#c9c3ae",
    line: "#7d6e62",
    faint: "#c0b29c",
  },
};

export const INDOORS: Record<HouseScheme, Scheme> = {
  night: { edge: "#8b7e5c", figure: "#e2cc96", base: "#161e3d", sky: "#22335f", moon: "#fff3cf" },
  day: { edge: "#9b8c80", figure: "#3a2b28", base: "#f3ead5", sky: "#b9d8d0", moon: "#e4583f" },
};
