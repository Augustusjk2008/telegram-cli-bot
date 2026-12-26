import { renderHook } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { usePortrait } from "../house/environment";
import { BAR, MARKS, bayOf, broadsOf, heightOf, inOneLine, LIST, paneWidth, planList, planRoom, planWall, scrollTo, shareOf, SQUARE, wordsOf, type Bay, type Crew } from "../house/plan";
import { assignPlaces } from "../house/people";
import { classicUrl, isHousePath } from "../house/route";
import { barOf, cardOf, LIT, mix, paletteOf, suit } from "../house/stage/palette";
import { listTurns, turnInView } from "../house/turns";
import type { ChatMessage } from "../services/types";
import { builtinLibrary, contrastRatio, resolveAppearance } from "../theme/resolveAppearance";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

const boxOf = (part: { x: number; y: number; w: number; h: number }) => part;
const overlaps = (a: { x: number; y: number; w: number; h: number }, b: { x: number; y: number; w: number; h: number }) =>
  Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) > 1e-9 && Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) > 1e-9;
const inside = (a: { x: number; y: number; w: number; h: number }, b: { x: number; y: number; w: number; h: number }) =>
  a.x >= b.x - 1e-9 && a.y >= b.y - 1e-9 && a.x + a.w <= b.x + b.w + 1e-9 && a.y + a.h <= b.y + b.h + 1e-9;

/** Everything inside a bay, with the name it can be reported by. */
function boxesOf(bay: Bay): [string, { x: number; y: number; w: number; h: number }][] {
  const all: [string, { x: number; y: number; w: number; h: number }][] = [["head", boxOf(bay.head)]];
  if (bay.window) all.push(["window", bay.window]);
  if (bay.say) all.push(["say", bay.say]);
  if (bay.steps) all.push(["steps", bay.steps]);
  if (bay.more) all.push(["more", bay.more]);
  bay.rows.forEach((row, i) => all.push([`row ${i}`, row]));
  return all;
}

function checkBay(bay: Bay, others: number, where: string, faults: string[]) {
  const box = bay.box;
  if (![box.x, box.y, box.w, box.h, bay.girl.x, bay.girl.y, bay.girl.unit].every(Number.isFinite)) faults.push(`${where}: not finite`);
  if (box.w < 0 || box.h < 0) faults.push(`${where}: negative bay ${JSON.stringify(box)}`);
  const all = boxesOf(bay);
  for (const [name, part] of all) {
    if (![part.x, part.y, part.w, part.h].every(Number.isFinite)) faults.push(`${where} ${name}: not finite`);
    if (part.w < 0 || part.h < 0) faults.push(`${where} ${name}: negative size ${JSON.stringify(part)}`);
    if (!inside(part, box)) faults.push(`${where} ${name}: leaves bay ${JSON.stringify(part)} in ${JSON.stringify(box)}`);
  }
  for (let i = 0; i < all.length; i += 1) for (let j = i + 1; j < all.length; j += 1) {
    if (overlaps(all[i][1], all[j][1])) faults.push(`${where}: ${all[i][0]} ${JSON.stringify(all[i][1])} overlaps ${all[j][0]} ${JSON.stringify(all[j][1])}`);
  }
  const girl = { x: bay.girl.x, y: bay.girl.y };
  if (girl.x < box.x || girl.x > box.x + box.w || girl.y < box.y || girl.y > box.y + box.h) faults.push(`${where}: girl at ${JSON.stringify(girl)} outside ${JSON.stringify(box)}`);
  for (const [name, part] of all) {
    if (girl.x > part.x && girl.x < part.x + part.w && girl.y - 1 > part.y && girl.y - 1 < part.y + part.h) faults.push(`${where}: girl stands in ${name}`);
  }
  if (bay.hidden !== Math.max(0, others - bay.rows.length)) faults.push(`${where}: hidden ${bay.hidden} for ${others} and ${bay.rows.length} rows`);
  if ((bay.hidden > 0) !== Boolean(bay.more)) faults.push(`${where}: more box ${Boolean(bay.more)} for hidden ${bay.hidden}`);
}

test("the page is found behind every prefix, and a node called house keeps its classic interface", () => {
  vi.stubGlobal("__TCB_PUBLIC_ENV__", { WEB_BASE_PATH: "/node/home" });
  // On the host itself, behind the node's prefix, and behind an outer one the host does not know.
  expect(["/house", "/house/", "/node/home/house", "/hub/node/home/house"].every(isHousePath)).toBe(true);
  expect(["/", "/house/x", "/node/home/", "/hub/node/home", "/loom"].some(isHousePath)).toBe(false);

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
  const inks = ["fg", "muted", "accent", "red", "green", "yellow", "blue", "magenta", "cyan", "add", "del", "warn"] as const;
  for (const theme of builtinLibrary().themes) {
    const palette = paletteOf(resolveAppearance(theme));
    const { bg, fg, panel, muted, accent, accentText, warn, add, addBg, del, delBg } = palette;
    const card = cardOf(palette);
    const pairs: [string, string, string][] = [["bubble", bg, fg], ["card", accentText, accent], ["plea", bg, warn]];
    for (const ink of inks) pairs.push([ink, palette[ink], bg], [`${ink} in a window`, palette[ink], panel]);
    // A row that is new, struck out, being read or from a step before has a ground and shades of its own; the sign and the number of a changed one keep the usual ink.
    const grounds = { add: addBg, del: delBg, read: mix(card, accent, LIT), past: card };
    for (const row of ["add", "del", "read", "past"] as const) for (const ink of inks) pairs.push([`${ink} in a row of ${row}`, suit(palette, row)[ink], grounds[row]]);
    pairs.push(["+", add, addBg], ["−", del, delBg], ["number of a new row", muted, addBg], ["number of a struck row", muted, delBg]);
    // Of a bar only the ground goes back. No word on it does: the muted ones over the page are paths, labels and tabs.
    for (const faded of [false, true]) {
      const { ground, text, good, bad } = barOf(palette, faded);
      for (const [name, ink] of Object.entries({ text, good, bad })) pairs.push([`${name} over a window${faded ? ", faded" : ""}`, ink, ground]);
    }
    const { head, text, muted: label, work, good, bad } = barOf(palette);
    for (const [name, ink] of Object.entries({ text, label, work, good, bad })) pairs.push([`${name} over the page`, ink, head]);
    for (const [name, ink, paper] of pairs) if (contrastRatio(ink, paper, card) < 4.5) faults.push(`${theme.name}: ${name}`);
  }
  expect(faults).toEqual([]);
});

test("the way from every lane to its bay passes between the other bays, and the chart keeps a scale that can be read", () => {
  for (const [w, h] of [[1024, 768], [1280, 720], [1366, 768], [1707, 830], [2560, 1080]]) for (let count = 0; count <= 8; count += 1) {
    const { bays, bands } = planWall({ w, h }, 22, Array.from({ length: count }, (_, i) => ({ alias: `a${i}`, own: true, said: true, others: 0 })));
    const columns = new Set(bays.map(({ box }) => box.x.toFixed(2)));
    for (const { box, row } of bays) for (const other of bays) if (other.row < row) {
      expect(columns.size, `${count} at ${w}`).toBeLessThan(count);
      expect(box.x - 10 >= other.box.x + other.box.w || box.x <= other.box.x, `${count} at ${w}`).toBe(true);
    }
    for (const { first, last } of bands) expect(last - first, `${count} at ${w} × ${h}`).toBeGreaterThanOrEqual((count ? 30 : 90) - 1e-9);
  }
});

test("at 1707 × 830 twenty-two agents fit without scrolling, with none to eight at work", () => {
  for (const count of [0, 1, 2, 3, 4, 8]) {
    const busy = Array.from({ length: count }, (_, i) => ({ alias: `a${i}`, own: i % 2 === 0, said: i % 3 === 0, others: i % 4 }));
    const plan = planWall({ w: 1707, h: 830 }, 22, busy);
    expect(plan.h, `${count} at work`).toBeLessThanOrEqual(830);
    expect(plan.lanes).toHaveLength(22);
    expect(plan.bays).toHaveLength(count);
    if (count > 0) expect(plan.board).not.toBeNull();
  }
});

test("on notebooks and tablets every name is in the window, with as many at work as can stand there", () => {
  for (const [w, h, count, most] of [[1366, 768, 22, 8], [1280, 720, 22, 8], [1024, 768, 22, 3], [1180, 820, 22, 3], [820, 1180, 22, 6], [1707, 830, 40, 5], [1707, 830, 60, 5]]) for (let busy = 0; busy <= most; busy += 1) {
    const plan = planWall({ w, h }, count, Array.from({ length: busy }, (_, i) => ({ alias: `a${i}`, own: true, said: true, others: 0 })), 5);
    const where = `${busy} of ${count} at ${w} × ${h}`;
    expect(plan.h, where).toBe(h);
    if (w > 1200 && count === 22) expect(plan.bands, where).toHaveLength(1);
    // The times under two neighbours are up to 48 pixels wide.
    expect(plan.lanes[0].w, where).toBeGreaterThanOrEqual(53);
    for (const { box, window } of plan.bays) {
      expect(box.w, where).toBeGreaterThanOrEqual(270);
      // Three rows and the title.
      expect(window!.h, where).toBeGreaterThanOrEqual(90);
    }
  }
});

test("all names of a wall have the largest size at which the short ones stand in one line", () => {
  const namesAt = (w: number, names: string[]) => {
    const { broads, widest, short } = broadsOf(names);
    const { names: { size, lines }, lanes } = planWall({ w, h: 830 }, names.length, [], widest, short);
    return { size, lines, single: broads.map((broad) => inOneLine(broad, size, lanes[0].w)) };
  };
  const wall = (...first: string[]) => [...first, ...Array.from({ length: 22 - first.length }, () => "文档站")];
  // 73, 66 and 62 pixels to a lane; in 54 five signs would be too small to be read, so all have the usual size.
  for (const [w, size] of [[1707, 13], [1536, 12], [390, 11], [1280, 13]]) expect(namesAt(w, wall("总管", "前端组件库")), `${w}`).toMatchObject({ size, lines: w === 1280 ? 2 : 1 });
  // A long one does not make the others smaller: it breaks, and all of them have room for two lines.
  const long = namesAt(1536, wall("前端组件库", "frontend-monorepo-tools"));
  expect(long).toMatchObject({ size: 12, lines: 2 });
  expect(long.single.slice(0, 3)).toEqual([true, false, true]);
  // 57.7 pixels to a lane: names of four signs do not depend on which plates are 57 wide and which 58.
  expect(namesAt(1366, wall("前端组件库", "支付服务")).single.slice(0, 2)).toEqual([false, true]);
  expect(namesAt(1536, wall("frontend-monorepo-tools"))).toMatchObject({ size: 13, lines: 2 });
});

test("a long name breaks between its words, and anywhere if they would need a third line", () => {
  const cut = (name: string, lane: number) => wordsOf(name, 13, lane);
  for (const name of ["AI招聘助手", "血色长城-Unity", "M6-高压电流测量"]) {
    expect(cut(name, 70).length).toBeGreaterThan(1);
    expect(cut(name, 70).join("")).toBe(name);
  }
  expect(cut("血色长城-Unity", 70).at(-1)).toBe("Unity");
  expect(cut("M6-高压电流测量", 45)).toEqual(["M6-高压电流测量"]);
  // Signs that the browser takes for words of their own stay together, as long as a line holds them.
  expect(["前端组件库", "语音转写", "尽调报告审查", "源错症"].map((name) => cut(name, 57))).toEqual([["前端", "组件库"], ["语音", "转写"], ["尽调", "报告", "审查"], ["源错症"]]);
  expect(cut("前端组件库", 40)).toEqual(["前端组件库"]);
  expect(cut("源错症库", 45)).toEqual(["源错症", "库"]);
});

test("a star or an arrow is as wide as a Chinese sign, and a small picture a little wider, also one that is made of several", () => {
  expect(broadsOf(["★", "→", "库", "🚀", "⚠️", "👩‍💻", "🇨🇳"]).broads).toEqual([1, 1, 1, 1.3, 1.3, 1.3, 1.3]);
  expect(broadsOf(["★ 库🚀"]).widest).toBeCloseTo(3.9);
});

test("on a phone everybody stands on one floor, for there is no room for a scale of time", () => {
  for (const count of [3, 22]) {
    const { bands } = planWall({ w: 390, h: 844 }, count, [{ alias: "agent-1", own: true, said: true, others: 0 }]);
    for (const { first, last } of bands) expect(first).toBe(last);
  }
});

test("the last steps beside her stand on the squares of the paper, however high the bay is", () => {
  for (let h = 230; h < 420; h += 7) {
    const { box, steps } = bayOf("a", { x: 0, y: 100, w: 1400, h }, { own: true, said: true, others: 0 });
    expect([(box.y + box.h + 1 - steps!.y) % SQUARE, steps!.h % SQUARE], `${h}`).toEqual([0, 0]);
  }
});

test("her window keeps away from the line of her context and from her words, as long as it has six rows", () => {
  const crew = { own: true, said: true, others: 0 };
  const { bays } = planWall({ w: 1707, h: 830 }, 22, [{ alias: "a", ...crew }, { alias: "b", ...crew, said: false, others: 4 }, { alias: "c", ...crew }]);
  const airOf = ({ head, window, say }: Bay) => [window!.y - head.y - head.h, say && say.y - window!.y - window!.h];
  expect(bays.map(airOf)).toEqual([[12, 14], [12, null], [12, 14]]);
  expect(airOf(planRoom({ w: 1707, h: 830 }, { alias: "a", crew, share: 0.39, portrait: false, unfolded: false }).bay)).toEqual([12, 14]);
  expect(airOf(planWall({ w: 390, h: 844 }, 22, [{ alias: "a", ...crew }]).bays[0])).toEqual([12, 14]);
  // In a low bay the rows go first. The letters of this window are 11 pixels high, and their rows 17.
  for (let h = 200; h < 340; h += 1) {
    const bay = bayOf("a", { x: 0, y: 0, w: 290, h }, crew);
    const [above, below] = airOf(bay);
    expect(above! + below!).toBeGreaterThanOrEqual(12);
    if (above! + below! > 12) expect(bay.window!.h, `${h}`).toBeGreaterThanOrEqual(6 * 17 + 38);
  }
});

test("the stage stands above the conversation in narrow windows, and on phones that lie on their side", () => {
  const above = ([w, h]: number[]) => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.split(",").some((part) => [...part.matchAll(/max-(width|height): (\d+)px/g)].every(([, side, most]) => (side === "width" ? w : h) <= Number(most))),
      addEventListener() {}, removeEventListener() {},
    }));
    return renderHook(() => usePortrait()).result.current;
  };
  expect([[390, 844], [860, 900], [915, 356], [932, 430], [1000, 480]].map(above)).toEqual([true, true, true, true, true]);
  expect([[861, 900], [932, 481], [1001, 480], [1707, 830]].map(above)).toEqual([false, false, false, false]);
});

test("on a phone that lies on its side the steps have the room, and folded the conversation has nearly all of it", () => {
  const room = (w: number, h: number, unfolded: boolean) => planRoom({ w, h }, { alias: "a", crew: { own: true, said: true, others: 3 }, share: 0.39, portrait: true, unfolded });
  expect([room(740, 360, true).steps!.h, room(853, 415, true).steps!.h]).toEqual([144, 199]);
  // Two rows of 21 pixels, with a title and an edge, and folded a single one; see `space` in stage/screen.ts.
  const { bay, side } = room(915, 356, false);
  expect([room(915, 356, true).bay.window!.h, bay.window!.h, side.h]).toEqual([84, 62, 206]);
});

test("in a low row everybody who works for her is named, and her window still has two lines", () => {
  for (const said of [true, false]) for (let others = 1; others <= 6; others += 1) {
    const [bay] = planWall({ w: 1280, h: 720 }, 22, Array.from({ length: 5 }, (_, i) => ({ alias: `a${i}`, own: true, said, others })), 5).bays;
    expect(bay.box.h).toBeLessThan(220);
    expect(bay, `${others} others`).toMatchObject({ hidden: 0 });
    expect(bay.window!.h, `${others} others`).toBeGreaterThanOrEqual(77);
  }
  // What she has said only gives way to a name, and a line of the window goes first.
  const low = (h: number, others: number) => bayOf("a", { x: 0, y: 0, w: 290, h }, { own: true, said: true, others });
  expect(low(226, 2)).toMatchObject({ hidden: 0, say: { h: 20 } });
  expect(low(226, 3)).toMatchObject({ hidden: 0, say: null });
  // If there is no room for all of them, at least for as many as possible.
  expect(low(214, 6).rows).toHaveLength(1);
  expect(low(214, 6)).toMatchObject({ hidden: 5, say: null });
});

test("every agent gets exactly one lane, and nobody moves when somebody begins to work", () => {
  for (const [width, height] of [[320, 480], [390, 700], [640, 480], [860, 600], [1280, 720], [1707, 830], [2560, 1080], [3840, 2160]]) {
    for (const count of [0, 1, 2, 5, 22, 60]) {
      const size = { w: width, h: height };
      const quiet = planWall(size, count, []);
      const busy = Array.from({ length: Math.min(count, 5) }, (_, i) => ({ alias: `a${i}`, own: i % 2 === 0, said: i % 2 === 0, others: i % 3 }));
      const working = planWall(size, count, busy);
      expect(working.lanes, `${count} in ${width} × ${height}`).toEqual(quiet.lanes);
      expect(quiet.lanes).toHaveLength(count);
      const places = new Set(quiet.lanes.map(({ x, band }) => `${band}:${x}`));
      expect(places.size).toBe(count);
      for (const lane of quiet.lanes) {
        expect(Number.isFinite(lane.x) && Number.isFinite(lane.w)).toBe(true);
        expect(lane.x - lane.w / 2).toBeGreaterThanOrEqual(-1e-9);
        expect(lane.x + lane.w / 2).toBeLessThanOrEqual(width + 1e-9);
        expect(lane.band).toBeGreaterThanOrEqual(0);
        expect(lane.band).toBeLessThan(quiet.bands.length);
      }
    }
  }
});

test("the boxes of a bay never overlap and never leave it", () => {
  const urgent: Crew[] = [
    { own: false, said: false, others: 0 },
    { own: true, said: false, others: 0 },
    { own: true, said: true, others: 0 },
    { own: true, said: true, others: 3 },
    { own: false, said: false, others: 5 },
    { own: true, said: true, others: 20 },
    { own: true, said: true, others: 20, blank: true },
  ];
  const faults: string[] = [];
  for (const width of [320, 400, 640, 860, 1280, 1707, 2560, 3840]) {
    for (const height of [480, 830, 2160]) {
      const size = { w: width, h: height };
      for (const crew of urgent) {
        const where = `${width} × ${height} ${JSON.stringify(crew)}`;
        const wall = planWall(size, 1, [{ alias: "a", ...crew }]);
        expect(wall.bays).toHaveLength(1);
        checkBay(wall.bays[0], crew.others, `wall ${where}`, faults);

        const portrait = width <= 860;
        for (const unfolded of portrait ? [false, true] : [false]) {
          const { bay, pane, line, turn, steps, side } = planRoom(size, { alias: "a", crew, share: 0.39, portrait, unfolded });
          const which = `room ${where} portrait=${portrait} unfolded=${unfolded}`;
          // On an unfolded phone her words stand below the line, where the list of her steps would begin otherwise.
          const below = portrait ? bay.say : null;
          // In a low window they are only counted in that line.
          checkBay(below ? { ...bay, say: null } : bay, portrait && (!unfolded || height < 560) ? 0 : crew.others, which, faults);
          if (below && !(inside(below, pane) && [bay.box, line, turn, steps].every((part) => !part || !overlaps(below, part)))) faults.push(`${which}: her words ${JSON.stringify(below)} have no place of their own`);
          if ([bay.box, line].some((part) => part && overlaps(part, side))) faults.push(`${which}: the conversation ${JSON.stringify(side)} is covered`);
          if (crew.own || crew.others) continue;
          // Nobody works: the turn that is read stands beside her, half of her 62 units away, and on a phone its steps cover the conversation and nothing else.
          if (!turn || turn.w < 120 || !inside(turn, bay.box) || turn.x < bay.girl.x + 31 * bay.girl.unit) faults.push(`${which}: no place for the turn beside her, ${JSON.stringify(turn)}`);
          if (portrait && JSON.stringify(steps) !== JSON.stringify(unfolded ? side : null)) faults.push(`${which}: steps ${JSON.stringify(steps)}`);
        }
      }
    }
  }
  expect(faults).toEqual([]);
});

test("the list is scrolled only if there are more people than lines, and whoever is looked for is then in sight", () => {
  for (const high of [360, 768, 830, 1080]) {
    for (const count of [1, 2, 22, 29, 30, 40, 200]) {
      for (const news of [0, 1, Math.floor(count / 2), count]) {
        const plan = planList(high, [{ count: news, news: true }, { count: count - news, news: false }]);
        const where = `${news} of ${count} in ${high}`;
        const names = (news > 0 ? LIST.head : 0) + (news < count ? LIST.head : 0);
        const least = 14 + names + news * LIST.two + (count - news) * LIST.least;
        expect(plan.whole > plan.view, where).toBe(least > high - BAR);
        const most = plan.whole - plan.view;
        // Everybody has a line, one after the other, and those with news have two rows.
        expect(plan.lines).toHaveLength(count);
        plan.lines.forEach(({ y, h }, i) => {
          expect(h, where).toBeGreaterThanOrEqual(i < news ? LIST.two : LIST.least);
          expect(h).toBeLessThanOrEqual(LIST.most);
          if (i > 0) expect(y).toBeCloseTo(plan.lines[i - 1].y + plan.lines[i - 1].h + (i === news ? LIST.head : 0), 6);
        });
        // The last line is reached, and nothing lies behind it.
        const end = plan.lines[count - 1];
        expect(end.y + end.h - most).toBeLessThanOrEqual(high);
        for (let index = 0; index < count; index += 1) {
          for (const from of [undefined, 0, most / 2, most]) {
            const top = scrollTo(plan, index, from);
            const { y, h } = plan.lines[index];
            expect(top).toBeGreaterThanOrEqual(0);
            expect(top).toBeLessThanOrEqual(Math.ceil(most));
            expect(y - top).toBeGreaterThanOrEqual(BAR);
            expect(y + h - top).toBeLessThanOrEqual(high);
            // Whoever is in sight already does not move the list.
            if (from !== undefined && y - from > BAR + 2 * h && y + 2 * h - from < high - h) expect(top).toBe(Math.round(from));
          }
        }
      }
    }
  }
});

test("the names of three groups leave everybody two rows in a usual window, and with more people those who rest give way", () => {
  const rows = (high: number, ...counts: number[]) => {
    const { lines, view, whole } = planList(high, counts.map((count, group) => ({ count, news: group < 2 })));
    return { two: lines.filter(({ h }) => h >= LIST.two).length, scrolls: whole > view };
  };
  expect(rows(830, 8, 1, 14)).toEqual({ two: 23, scrolls: false });
  expect(rows(830, 8, 2, 15)).toEqual({ two: 10, scrolls: false });
  expect(rows(640, 8, 1, 14)).toEqual({ two: 9, scrolls: true });
});

test("her pane has room for her and her window in every window, however narrow it was made", () => {
  for (const width of [861, 900, 1024, 1366, 1707, 3840]) {
    for (const share of [0.18, 0.39, 0.62]) {
      const { pane, side } = planRoom({ w: width, h: 768 }, { alias: "a", crew: { own: true, said: true, others: 0 }, share, portrait: false, unfolded: false });
      expect(pane.w).toBe(paneWidth(width, share));
      expect(pane.w).toBeGreaterThanOrEqual(280);
      expect(side.w).toBeGreaterThanOrEqual(240);
    }
  }
  expect(paneWidth(1707, 0.39)).toBe(Math.round((1707 - LIST.w) * 0.39));
});

test("as long as nothing stands in her window its place belongs to those who work for her", () => {
  const rowsOf = (more: Partial<Crew>) => planWall({ w: 1707, h: 830 }, 22, ["a", "b", "c", "d"].map((alias) => ({ alias, own: true, said: false, others: 20, ...more }))).bays[0];
  expect(rowsOf({ blank: true }).rows.length).toBeGreaterThan(rowsOf({}).rows.length);
  expect(rowsOf({ blank: true }).window).toBeNull();
  // Alone she has it from the beginning, so that it can open where it stays.
  expect(rowsOf({ blank: true, others: 0 }).window).toEqual(rowsOf({ others: 0 }).window);
});

test("shareOf is monotonic from one minute to sixty days", () => {
  expect(shareOf(-1)).toBe(0);
  expect(shareOf(1)).toBe(0);
  expect(shareOf(86_400)).toBe(1);
  expect(shareOf(1e9)).toBe(1);
  expect(Number.isNaN(shareOf(Number.NaN))).toBe(false);
  let last = -Infinity;
  for (let i = 0; i <= 400; i += 1) {
    const minutes = 0.1 * Math.pow(864_000, i / 400);
    const share = shareOf(minutes);
    expect(Number.isFinite(share)).toBe(true);
    expect(share).toBeGreaterThanOrEqual(last);
    expect(share).toBeGreaterThanOrEqual(0);
    expect(share).toBeLessThanOrEqual(1);
    last = share;
  }
  MARKS.forEach(([minutes], i) => expect(shareOf(minutes)).toBeCloseTo(i / (MARKS.length - 1), 12));
  const band = { left: 0, right: 100, top: 0, first: 100, last: 200, foot: 300 };
  expect(heightOf(band, 1)).toBe(100);
  expect(heightOf(band, 86_400)).toBe(200);
});

test("on a phone the bays stand in one column", () => {
  for (const width of [320, 390, 480, 600, 639]) {
    for (const count of [1, 2, 5, 8]) {
      const busy = Array.from({ length: count }, (_, i) => ({ alias: `a${i}`, own: i % 2 === 0, said: i % 3 === 0, others: i }));
      const plan = planWall({ w: width, h: 800 }, Math.max(count, 8), busy);
      expect(plan.bays).toHaveLength(count);
      for (const bay of plan.bays) {
        expect(bay.box.x).toBe(8);
        expect(bay.box.w).toBeCloseTo(width - 16, 9);
      }
      const tops = plan.bays.map(({ box }) => box.y);
      expect(new Set(tops).size).toBe(count);
      expect([...tops].sort((a, b) => a - b)).toEqual(tops);
    }
  }
});

function message(id: string, role: ChatMessage["role"], text = id): ChatMessage {
  return { id, role, text, createdAt: "2026-01-01T00:00:00Z", state: "done" };
}

test("a turn is one question with its answer, and the one in view is found", () => {
  const turns = listTurns([
    message("q1", "user", "先做这个"), message("q1b", "user", "补充一句"), message("a1", "assistant"), message("q2", "user", "再做那个"), message("a2", "assistant"),
  ]);
  expect(turns.map(({ id, question }) => [id, question])).toEqual([["a1", "先做这个"], ["a2", "再做那个"]]);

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
