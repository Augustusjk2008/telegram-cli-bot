import { afterEach, expect, test, vi } from "vitest";
import { houseAppearance, roomColors } from "../house/houseTheme";
import { assignPlaces, householdAt } from "../house/people";
import { classicUrl, isHousePath } from "../house/route";
import { buildHouse } from "../house/stage/layout";
import { listTurns, turnInView } from "../house/turns";
import { houseTitle } from "../house/words";
import type { ChatMessage } from "../services/types";
import { contrastRatio, THEME_TOKENS } from "../theme/resolveAppearance";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

test("the page is found behind every prefix, and a node called house keeps its classic interface", () => {
  vi.stubGlobal("__TCB_PUBLIC_ENV__", { WEB_BASE_PATH: "/node/home" });
  // On the host itself, behind the node's prefix, behind an outer one the host does not know, and at the old address.
  expect(["/house", "/house/", "/node/home/house", "/hub/node/home/house", "/loom"].every(isHousePath)).toBe(true);
  expect(["/", "/house/x", "/node/home/", "/hub/node/home"].some(isHousePath)).toBe(false);

  vi.stubGlobal("__TCB_PUBLIC_ENV__", { WEB_BASE_PATH: "/node/house" });
  expect(["/node/house/", "/hub/node/house"].some(isHousePath)).toBe(false);
  expect(["/house", "/node/house/house"].every(isHousePath)).toBe(true);
  expect(classicUrl("/node/house/house/")).toBe("/node/house/");
});

test("an agent keeps its room, also while another account sees only some of them", () => {
  const first = assignPlaces(["main", "web", "api"]);
  expect([...first]).toEqual([["main", 0], ["web", 1], ["api", 2]]);
  expect([...assignPlaces(["docs", "api"])]).toEqual([["docs", 3], ["api", 2]]);
  expect(assignPlaces(["main", "web", "api"])).toEqual(first);

  localStorage.setItem("house:places:v1", JSON.stringify({ main: "0", web: -1, api: 0 }));
  expect([...assignPlaces(["main", "web", "api"])]).toEqual([["main", 1], ["web", 2], ["api", 0]]);
});

test("no two of the first hundred agents look the same", () => {
  const looks = Array.from({ length: 100 }, (_, place) => householdAt(place).look);
  expect(new Set(looks.map(({ face, hat, dye }) => `${face} ${hat} ${dye}`)).size).toBe(100);
});

test("every robe leaves the whole interface legible by day and by night", () => {
  const faults: string[] = [];
  for (const dye of new Set(Array.from({ length: 24 }, (_, place) => householdAt(place).look.dye))) {
    for (const scheme of ["day", "night"] as const) {
      const { colors } = houseAppearance(dye, scheme);
      for (const { key, contrastAgainst, minContrast } of THEME_TOKENS) {
        if (!contrastAgainst || !minContrast) continue;
        for (const background of [contrastAgainst].flat()) {
          if (contrastRatio(colors[key], colors[background], colors.canvas) < minContrast) faults.push(`${scheme} ${dye}: ${key} on ${background}`);
        }
      }
      const room = roomColors(dye, scheme);
      for (const [ink, paper] of [["ink", "wall"], ["faint", "wall"], ["faint", "paper"], ["accent", "paper"], ["accentText", "accent"], ["letterInk", "letter"]] as const) {
        if (contrastRatio(room[ink], room[paper]) < 4.5) faults.push(`${scheme} ${dye}: ${ink} on ${paper}`);
      }
    }
  }
  expect(faults).toEqual([]);
});

test("the house never grows wider than the window, and only higher when it is crowded", () => {
  for (const [width, height, roomy] of [[1707, 870, 50], [1280, 640, 30], [1000, 700, 25], [844, 390, 0]] as const) {
    for (let count = 1; count <= 80; count += 1) {
      const house = buildHouse({ width, height, count, portrait: false, dpr: 1.5 });
      const name = `${count} agents in ${width} × ${height}`;
      expect(house.rooms.length, name).toBe(count);
      expect(house.width * house.unit, name).toBeLessThan(width + 1);
      if (count <= roomy) expect(house.height * house.unit, name).toBeLessThan(height + 1);
      // Every storey stands on one that is at least as wide.
      const widths = house.storeys.map((storey) => storey.width);
      expect([...widths].sort((left, right) => left - right), name).toEqual(widths);
      for (const [index, { x, y, storey }] of house.rooms.entries()) {
        expect(x, name).toBeGreaterThan(0);
        expect(y + house.roomHeight + house.plate, name).toBeLessThan(house.water);
        const apart = house.rooms.filter((room, other) => other !== index && room.storey === storey).map((room) => Math.abs(room.x - x));
        expect(Math.min(Infinity, ...apart), name).toBeGreaterThan(house.roomWidth);
      }
    }
  }
});

test("the main agent lives in the middle of the top storey", () => {
  const { rooms, roomWidth, width, storeys } = buildHouse({ width: 1707, height: 870, count: 21, portrait: false });
  expect(storeys[0].count).toBe(3);
  expect(rooms[0]).toMatchObject({ storey: 0 });
  expect(rooms[0].x + roomWidth / 2).toBeCloseTo(width / 2, 0);
});

test("a phone shows a tower that is exactly as wide as the screen", () => {
  for (const [width, across] of [[320, 2], [390, 2], [820, 3]]) {
    const house = buildHouse({ width, height: 800, count: 21, portrait: true, dpr: 3 });
    expect(house.width * house.unit).toBeCloseTo(width, 5);
    expect(Math.max(...house.storeys.map(({ count }) => count))).toBe(across);
    expect(house.rooms.every(({ x }) => x > 0 && x + house.roomWidth < house.width)).toBe(true);
  }
});

test("rooms are counted the way they are read aloud", () => {
  expect([0, 1, 2, 10, 12, 20, 21].map(houseTitle)).toEqual([
    "都歇下了", "一间亮着灯", "两间亮着灯", "十间亮着灯", "十二间亮着灯", "二十间亮着灯", "二十一间亮着灯",
  ]);
});

function message(id: string, role: ChatMessage["role"], text = id): ChatMessage {
  return { id, role, text, createdAt: "2026-01-01T00:00:00Z", state: "done" };
}

test("a turn is one question with its answer", () => {
  const turns = listTurns([
    message("q1", "user", "先做这个"), message("q1b", "user", "补充一句"), message("a1", "assistant"), message("q2", "user", "再做那个"), message("a2", "assistant"),
  ]);
  expect(turns.map(({ id, question }) => [id, question])).toEqual([["a1", "先做这个"], ["a2", "再做那个"]]);
});

test("finds the turn in the middle of the conversation's view", () => {
  const messages = [message("q1", "user"), message("a1", "assistant"), message("q2", "user"), message("a2", "assistant")];
  const container = document.createElement("div");
  const place = (element: HTMLElement, top: number, height: number) => {
    element.getBoundingClientRect = () => ({ top, height, bottom: top + height }) as DOMRect;
  };
  place(container, 0, 400);
  Object.defineProperties(container, { scrollHeight: { value: 1600 }, clientHeight: { value: 400 } });
  const show = (scrollTop: number) => {
    container.scrollTop = scrollTop;
    messages.forEach(({ id }, index) => {
      const row = container.children[index] as HTMLElement ?? container.appendChild(document.createElement("div"));
      row.dataset.messageId = id;
      place(row, index * 400 - scrollTop, 400);
    });
    return turnInView(container, messages);
  };
  expect(show(0)).toBe("a1");
  expect(show(500)).toBe("a1");
  // A question already belongs to the answer below it; at the end the latest turn is shown without naming it.
  expect(show(700)).toBe("a2");
  expect(show(1200)).toBe("");
});
