import { afterEach, expect, test, vi } from "vitest";
import { assignDyes, DYES, roomColors } from "../loom/dyes";
import { loomAppearance } from "../loom/loomTheme";
import { classicUrl, isLoomPath } from "../loom/route";
import { listTurns, turnInView } from "../loom/turns";
import { cutBanners } from "../loom/Wall";
import type { ChatMessage } from "../services/types";
import { contrastRatio, THEME_TOKENS } from "../theme/resolveAppearance";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

test("the page is found behind every prefix, and a node called loom keeps its classic interface", () => {
  vi.stubGlobal("__TCB_PUBLIC_ENV__", { WEB_BASE_PATH: "/node/home" });
  // On the host itself, behind the node's prefix, and behind an outer prefix that the host does not know.
  expect(["/loom", "/loom/", "/node/home/loom", "/hub/node/home/loom"].every(isLoomPath)).toBe(true);
  expect(["/", "/loom/x", "/node/home/", "/hub/node/home"].some(isLoomPath)).toBe(false);

  vi.stubGlobal("__TCB_PUBLIC_ENV__", { WEB_BASE_PATH: "/node/loom" });
  expect(["/node/loom/", "/hub/node/loom"].some(isLoomPath)).toBe(false);
  expect(["/loom", "/node/loom/loom"].every(isLoomPath)).toBe(true);
  expect(classicUrl("/node/loom/loom/")).toBe("/node/loom/");
});

test("agents keep their dye, and new ones take the least used one", () => {
  const first = assignDyes(["main", "web", "api"]);
  const later = assignDyes(["docs", ...Array.from({ length: 8 }, (_, index) => `bot${index}`), "api", "web", "main"]);
  for (const [alias, dye] of first) expect(later.get(alias)).toBe(dye);
  expect(new Set(later.values()).size).toBe(DYES.length);
});

test("every dye leaves the whole interface legible by day and by night", () => {
  const faults: string[] = [];
  for (const scheme of ["day", "night"] as const) {
    for (const { name, hex } of DYES) {
      const { colors } = loomAppearance(hex, scheme);
      for (const { key, contrastAgainst, minContrast } of THEME_TOKENS) {
        if (!contrastAgainst || !minContrast) continue;
        for (const background of [contrastAgainst].flat()) {
          if (contrastRatio(colors[key], colors[background], colors.canvas) < minContrast) faults.push(`${scheme} ${name}: ${key} on ${background}`);
        }
      }
      const room = roomColors(hex, scheme);
      for (const [ink, paper] of [["ink", "wall"], ["faint", "wall"], ["faint", "paper"], ["accent", "paper"], ["accentText", "accent"], ["cardInk", "card"]] as const) {
        if (contrastRatio(room[ink], room[paper]) < 4.5) faults.push(`${scheme} ${name}: ${ink} on ${paper}`);
      }
    }
  }
  expect(faults).toEqual([]);
});

test("banners fill the rail, or the last one in sight is cut by the window", () => {
  const thread = (pitch: number) => pitch;
  for (const [room, height] of [[1200, 560], [1520, 720], [2480, 1130]]) {
    for (let count = 1; count <= 60; count += 1) {
      const { pitch, warps, gap } = cutBanners({ room, gutter: 40, height }, count, thread);
      const width = pitch * warps;
      const all = count * width + (count - 1) * gap;
      expect(gap).toBeGreaterThanOrEqual(9);
      const inSight = (room + 40 - width / 2) / (width + gap);
      if (all > room + 1) expect(inSight).toBeCloseTo(Math.round(inSight), 5);
    }
  }
  expect(cutBanners({ room: 2480, gutter: 40, height: 1130 }, 12, thread).pitch).toBe(4);
  expect(cutBanners({ room: 2480, gutter: 40, height: 700 }, 12, thread).pitch).toBe(3);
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
