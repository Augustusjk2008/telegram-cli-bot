import { afterEach, expect, test, vi } from "vitest";
import { layOut } from "../house/layout";
import { assignPlaces } from "../house/people";
import { classicUrl, isHousePath } from "../house/route";
import { paletteOf } from "../house/stage/palette";
import { listTurns, turnInView } from "../house/turns";
import type { ChatMessage } from "../services/types";
import { builtinLibrary, contrastRatio, resolveAppearance } from "../theme/resolveAppearance";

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

test("an agent keeps its place, also while another account sees only some of them", () => {
  const first = assignPlaces(["main", "web", "api"]);
  expect([...first]).toEqual([["main", 0], ["web", 1], ["api", 2]]);
  expect([...assignPlaces(["docs", "api"])]).toEqual([["docs", 3], ["api", 2]]);
  expect(assignPlaces(["main", "web", "api"])).toEqual(first);

  localStorage.setItem("house:places:v1", JSON.stringify({ main: "0", web: -1, api: 0 }));
  expect([...assignPlaces(["main", "web", "api"])]).toEqual([["main", 1], ["web", 2], ["api", 0]]);
});

test("in every theme whatever is written in a pane can be read", () => {
  const faults: string[] = [];
  for (const theme of builtinLibrary().themes) {
    const palette = paletteOf(resolveAppearance(theme));
    const { bg, fg, panel, accent, accentText, warn } = palette;
    const pairs: [string, string, string][] = [["bubble", bg, fg], ["card", accentText, accent], ["plea", bg, warn]];
    for (const ink of ["fg", "muted", "accent", "red", "green", "yellow", "blue", "magenta", "cyan", "add", "del", "warn"] as const) pairs.push([ink, palette[ink], bg], [`${ink} in a window`, palette[ink], panel]);
    for (const [name, ink, paper] of pairs) if (contrastRatio(ink, paper) < 4.5) faults.push(`${theme.name}: ${name}`);
  }
  expect(faults).toEqual([]);
});

const pixels = (tracks: string) => [...tracks.matchAll(/([\d.]+)px/g)].map(([, value]) => Number(value));
const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

test("the wall fits into the window until it would be too small to be read, whoever works", () => {
  for (const [width, height, roomy] of [[1679, 760, 40], [1252, 650, 26], [970, 640, 18], [820, 300, 3]] as const) {
    for (let count = 1; count <= 60; count += 1) {
      const quiet = layOut({ width, height, count, busy: [] });
      const name = `${count} agents in ${width} × ${height}`;
      for (const busy of [[0], [1, 4, 5].filter((place) => place < count), Array.from({ length: count }, (_, place) => place)]) {
        const { across, columns, rows, frame } = layOut({ width, height, count, busy });
        // Nobody moves when somebody begins to work.
        expect(across, name).toBe(quiet.across);
        expect(across * pixels(rows).length, name).toBeGreaterThanOrEqual(count);
        expect(sum(pixels(columns)) + 8 * (across - 1), name).toBeLessThan(width + 1);
        expect(frame.width, name).toBeGreaterThanOrEqual(178);
        if (count <= roomy) expect(sum(pixels(rows)) + 8 * (pixels(rows).length - 1), name).toBeLessThan(height + 1);
      }
    }
  }
});

test("on a phone whoever works has the whole width, and the others share it", () => {
  for (const [width, count, across] of [[320, 4, 2], [390, 8, 2], [390, 22, 3], [600, 22, 3]]) {
    const wall = layOut({ width, height: 800, count, busy: [1] });
    expect(wall.across).toBe(across);
    expect(wall.stage!.busy).toBeGreaterThan(wall.stage!.idle);
    expect(wall.frame.width * wall.frame.unit).toBeLessThan(width + 1);
    expect(wall.frame.width * wall.frame.unit).toBeGreaterThan(width - 3);
  }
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
