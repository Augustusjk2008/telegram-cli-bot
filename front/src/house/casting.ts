import { getBusyActivity } from "../app/botActivity";
import { answeredAt, answerTime, isFresh, wentWrong, type ChatLife, type Deed, type HelperLife, type RoomLife } from "./activity";
import { timeAgo } from "./environment";
import { finishOf, FLOOR, heightOf, WAY, type Bay, type ListPlan, type RoomPlan, type WallPlan } from "./plan";
import type { Act } from "./stage/act";
import type { Attention, Body, Box, Does, Gauge, Ground, Lead, Part, Point, Stem, Tone } from "./sheet/orders";
import { two } from "./clock";
import { atWork, ENDS, newsOf, stateOf, STATES, type Resident } from "./words";

/*
 * Who stands where on the sheet, and what they do there: from what the page knows about an agent and
 * from the plan to what the stage is told. A key belongs to somebody and not to a place, so whoever
 * begins to work or is opened walks from the one place to the other.
 */

const actOf = ({ doing, step, began, took, running, unsure, failed, subject, path, lines }: Deed): Act => ({ doing, step, began, took, running, unsure, failed, subject, path, lines });

export const chatKey = (alias: string, chatId: string) => `${alias}/chat/${chatId}`;
export const helperKey = (alias: string, helper: HelperLife) => `${alias}/task/${helper.key}`;

/** How she is who stands in the bay. Another chat may wait for an answer: that is told in its row, on her plate and in the list, and she goes on. */
function bayTone({ resident, over }: Guest): Tone {
  if (over) return ENDS[resident.life.ended].tone;
  const state = stateOf(resident);
  return state === "plea" && resident.life.chats[0]?.doing !== "plea" ? "work" : state;
}
/** The words over her work name the step, and that may have failed. */
export function plateTone(guest: Guest): Tone {
  const tone = bayTone(guest);
  return tone === "work" && guest.resident.life.chats[0]?.failed ? "failed" : tone;
}
export const deedTone = ({ doing, failed }: Pick<Deed, "doing" | "failed">): Tone => doing === "plea" ? "plea" : failed ? "failed" : "work";

const workOf = (chat: ChatLife, windowed = false): Does => ({ kind: "work", act: actOf(chat), before: chat.before, text: chat.text, earlier: windowed ? chat.earlier : [], asked: chat.asked, turn: chat.turn, fresh: isFresh(chat) });

export function helperDoes(helper: HelperLife, vague = false): Does {
  if (helper.status === "working") return vague ? { kind: "oversee" } : { kind: "work", act: actOf(helper), before: null, text: helper.text, earlier: [], asked: "", turn: helper.key, fresh: false };
  if (helper.status === "queued") return { kind: "idle", rest: "rest", ended: "" };
  return { kind: "done", ended: helper.status === "done" ? "ok" : helper.status === "failed" ? "bad" : "" };
}

/** Somebody in a bay. For a moment after the work is over, `over` still holds what it was. */
export type Guest = { resident: Resident; over: RoomLife | null };

/** How it went is told a moment after the work has disappeared. For so long nothing changes before it is known. */
export const UNSURE_MS = 1_000;
/** Whoever has just finished keeps their bay for so long, until they have shown how it went. */
const LINGER_MS = 4_600;
/** Somebody as they were seen at work last, since when that is `gone`, and `until` when its end is shown. */
export type Work = { last: Resident; gone: number; until: number };

/**
 * Whether an agent is shown at work, and what is to be remembered of it. The list of agents and the
 * report about their work arrive one after the other, so between them an agent can be busy with
 * nothing: then its work has just ended, or nobody knows yet what it is.
 */
export function guestOf(resident: Resident, work: Work | undefined, now: number): { guest: Guest; work: Work } | null {
  const { busy, life } = resident;
  const here = { guest: { resident, over: null }, work: { last: resident, gone: 0, until: 0 } };
  if (busy && (!work || life.vague || life.chats.length > 0 || atWork(life.helpers).length > 0)) return here;
  if (!work) return null;
  const { last } = work;
  // What was only guessed from the list has not ended because a report does not name it: it may be hidden from this account.
  if (busy && last.life.vague) return here;
  const gone = work.gone || now;
  if (last.life.chats.length > 0) {
    if (!work.until && !life.ended && now < gone + UNSURE_MS) return { guest: { resident: last, over: null }, work: { last, gone, until: 0 } };
    const until = work.until || now + LINGER_MS;
    if (now < until) return { guest: { resident, over: { ...last.life, helpers: [], chats: last.life.chats.slice(0, 1) } }, work: { last, gone, until } };
  }
  return busy ? here : null;
}

/** Everybody as they are shown: whoever has a bay is the same there and in their lane. */
export const shownBy = (residents: readonly Resident[], guests: ReadonlyMap<string, Guest>) => residents.map((resident) => guests.get(resident.bot.alias)?.resident ?? resident);

/** With work of its own, with something said in it, and with so many others. Before the first step only the question could stand in her window, if the page knows it. */
export function crewOf({ resident, over }: Guest) {
  const life = over ?? resident.life;
  const [chat] = life.chats;
  // The list names a chat before a report tells of it.
  const own = Boolean(chat) || (!over && getBusyActivity(resident.bot).chats.length > 0);
  const blank = own && (!chat || life.vague || ((chat.doing === "think" || chat.doing === "say") && !chat.before && !chat.asked));
  return { own, said: Boolean(chat?.said), others: Math.max(0, life.chats.length - 1) + life.helpers.length, ...(blank ? { blank } : {}) };
}

/** How far she may walk in her bay without leaving her dial or stepping into her window. */
const walkIn = ({ size, girl: { unit } }: Bay): readonly [number, number] => size === "wide" ? [-22 * unit, 16 * unit] : [-3 * unit, 5 * unit];

/** An agent at work in its bay, with those who work beside her and for her in the rows. */
export function castBay({ resident, over }: Guest, bay: Bay, attention: Attention = ""): Body[] {
  const { bot: { alias }, place } = resident;
  const life = over ?? resident.life;
  const [chat, ...others] = life.chats;
  const { x, y, unit } = bay.girl;
  // Where nobody knows what is being done she is only there, and acts nothing out.
  const seen = (work: ChatLife, windowed = false): Does => life.vague && work.doing !== "plea" ? { kind: "oversee" } : workOf(work, windowed);
  const bodies: Body[] = [{
    key: alias, girl: chat?.girl ?? life.girl, place, x, y, unit, finish: 1, attention, walk: walkIn(bay),
    does: !over && chat ? seen(chat, true) : !over && (resident.busy || life.helpers.length > 0) ? { kind: "oversee" } : { kind: "idle", rest: resident.life.rest, ended: resident.life.ended },
    ...(bay.window && chat && !life.vague ? { window: bay.window } : {}),
    // Within the ring of her dial, or below the line of her context.
    roof: bay.dial ? [bay.dial.y - bay.dial.r * 0.86, bay.dial.r * 0.86] : [bay.head.y + bay.head.h + 5, 0],
  }];
  const rows: Pick<Body, "key" | "girl" | "place" | "does" | "from" | "called">[] = [
    ...others.map((other) => ({ key: chatKey(alias, other.id), girl: other.girl, place, does: seen(other) })),
    ...life.helpers.map((helper) => ({ key: helperKey(alias, helper), girl: helper.girl, place: helper.place, does: helperDoes(helper, life.vague), from: alias, called: isFresh(helper) })),
  ];
  if (!bay.short) bay.rows.forEach((row, i) => {
    if (rows[i]) bodies.push({ ...rows[i], x: row.x + ROW_GIRL / 2, y: row.y + row.h - 3, unit: (row.h - 7) / 94, finish: 1 });
  });
  return bodies;
}
/** Width that the small girl of a row takes. */
const ROW_GIRL = 44;

/** What is closed until somebody has answered: all of `box`, or only the rows of those who wait there. */
function closedIn({ resident, over }: Guest, box: Box, rows: Bay["rows"]): Ground[] {
  if (over) return [];
  const { bot: { alias }, life: { chats: [chat, ...others] } } = resident;
  if (chat?.doing === "plea") return [{ key: alias, box, tone: "plea" }];
  return others.flatMap(({ id, doing }, i): Ground[] => {
    const row = rows[i];
    return doing === "plea" && row ? [{ key: chatKey(alias, id), box: { ...row, x: row.x - 6, w: row.w + 12 }, tone: "plea", chosen: true }] : [];
  });
}

/** Minutes since the last answer; NaN for somebody who has never been asked. */
const minutesOf = ({ bot }: Pick<Resident, "bot">, now: number) => (now - answeredAt(bot)) / 60_000;


type Wishes = {
  now: number;
  /** Somebody whom the pointer or the keyboard has found. */
  pointed: string;
  noticed: string;
  fits: (resident: Resident) => boolean;
  phone: boolean;
};

/** The level part of a line from a lane to a bay: from the lane it comes from to where it turns up. */
type Way = readonly [from: number, turn: number];
const covers = ([from, turn]: Way, x: number, room = 4) => x > Math.min(from, turn) - room && x < Math.max(from, turn) + room;
/** How often two lines cross if `a` runs above `b`: `b` goes up through it, or `a` comes down through `b`. */
const crossings = (a: Way, b: Way) => Number(covers(a, b[1])) + Number(covers(b, a[0]));

/** The height each way runs at, counted from above. They cross as seldom as possible, and two that would touch never share one. */
export function levelsOf(ways: readonly Way[]): number[] {
  const order: Way[] = [];
  for (const way of ways) {
    const costs = Array.from({ length: order.length + 1 }, (_, at) => order.reduce((sum, other, i) => sum + (i < at ? crossings(other, way) : crossings(way, other)), 0));
    order.splice(costs.indexOf(Math.min(...costs)), 0, way);
  }
  const levels = new Map<Way, number>();
  for (const way of order) levels.set(way, Math.max(0, ...[...levels].map(([other, level]) => covers(way, other[0], 8) || covers(way, other[1], 8) || covers(other, way[0], 8) ? level + 1 : 0)));
  return ways.map((way) => levels.get(way)!);
}

/** The line at the top of a band lies so far above its edge; see `draw` in sheet/chart.ts. */
const ON_LINE = 4 / 3;
/** How far a way across lies below the top of its band: the highest one on the line itself if it is `free`, and then no line runs beside the other. */
const levelAt = (level: number, free: boolean) => level || !free ? 7 + level * 5 : -ON_LINE;
/** Units from the middle of whoever stands to the outer edge of her shoes. */
const SHOES = 14;
/**
 * The lines from the lanes to the feet of those in the bays. From a lower band one goes up between two
 * lanes of the bands above, where nobody stands, and to an upper row one passes the bays in between.
 */
function leadsOf(ways: readonly { stem: Stem; bay: Bay }[], { bands, lanes }: WallPlan): Lead[] {
  const edge = bands[0]?.top ?? 0;
  const free = new Set(lanes.filter(({ band }, i) => !band && i > 0).map(({ x, w }) => x - w / 2));
  const aims = ways.map(({ stem, bay: { box, row, girl } }) => {
    const [to, end] = [Math.round(girl.x), girl.y];
    const above = end < edge - 1;
    // Away from the ground that may be taped off on both sides, and not through the word at the edge of the chart.
    const turn = above ? box.x - WAY.beside - WAY.apart * (row - 1) : to;
    let rise = stem.x;
    if (stem.band) {
      // The nearest border that is no detour, and that nobody else takes.
      const detour = (at: number) => Math.abs(at - stem.x) + Math.abs(at - turn) + Math.abs(at - stem.x) / 1000;
      for (const at of free) if (rise === stem.x || detour(at) < detour(rise)) rise = at;
      free.delete(rise);
    }
    return { stem, to, end, above, turn, rise, shoes: SHOES * girl.unit };
  });
  // Every way across has a height of its own. The highest one lies on the line of this moment if nobody else stands on that part of it.
  const high = levelsOf(aims.map(({ rise, turn }) => [rise, turn])).map((level, i) => {
    const { rise, turn } = aims[i];
    return edge + levelAt(level, aims.every(({ above, to, shoes }, k) => k === i || above || !covers([rise, turn], to, shoes)));
  });
  const low = [...high];
  for (const [band, { top }] of bands.entries()) if (band) {
    const here = aims.flatMap(({ stem }, i) => stem.band === band ? [i] : []);
    levelsOf(here.map((i) => [aims[i].stem.x, aims[i].rise])).forEach((level, k) => { low[here[k]] = top + levelAt(level, true); });
  }
  return aims.flatMap(({ stem, to, end, above, turn, rise, shoes }, i): Lead[] => {
    const { key, x, band, tone, faded } = stem;
    stem.up = low[i];
    const feet = { to: [to, end - ON_LINE], under: shoes, girl: stem.girl } as const;
    if (!band) return [{ key, from: [x, low[i]], turn: [turn, above ? end - ON_LINE : low[i]], ...feet, tone, faded }];
    if (!above) return [{ key, from: [x, low[i]], turn: [rise, high[i]], ...feet, tone, faded }];
    // This one has more corners than a single line, so there are two: they meet where the chart begins.
    return [
      { key: `${key}/rise`, from: [x, low[i]], turn: [rise, high[i]], to: [turn, edge], tone, faded },
      { key, from: [turn, edge], turn: [turn, end - ON_LINE], ...feet, tone, faded },
    ];
  });
}

/** So far beside a bay reaches the ground that is taped off, and where ways to an upper row run between two of them. */
const TAPED = [10, 8];

/** The host tells when the last turn has ended, also if it has failed; then there was no answer. */
const aboutOf = ({ bot }: Resident, tone: Tone) => tone === "failed" ? STATES.failed : wentWrong(bot) ? "上一轮" : "上次回复";

/** Everything that is drawn on the wall. `guests` are those in the bays, and `residents` as they are shown: see `shownBy`. */
export function castWall(residents: readonly Resident[], guests: ReadonlyMap<string, Guest>, plan: WallPlan, { now, pointed, noticed, fits, phone }: Wishes): Part {
  const bodies: Body[] = [];
  const stems: Stem[] = [];
  const gauges: Gauge[] = [];
  const grounds: Ground[] = [];
  const inBays = new Map(plan.bays.map((bay) => [bay.alias, bay]));
  if (plan.board) grounds.push({ key: "board", box: plan.board });
  const upper = plan.bays.some(({ row }) => row > 0);

  const ways: { stem: Stem; bay: Bay }[] = [];
  residents.forEach((resident, index) => {
    const { bot, place, life, unread, busy } = resident;
    const { alias } = bot;
    const lane = plan.lanes[index];
    if (!lane) return;
    const band = plan.bands[lane.band];
    const bay = inBays.get(alias);
    const guest = guests.get(alias);
    const minutes = minutesOf(resident, now);
    const never = Number.isNaN(minutes);
    // As long as she has a bay, her line has its colour from there down to her name.
    const tone = guest?.over ? bayTone(guest) : stateOf(resident);
    const faded = !fits(resident);
    const attention: Attention = noticed === alias ? "seen" : "";
    // Whoever has never been asked stands on her plate, and that says so.
    const y = Math.round(never ? band.foot : heightOf(band, minutes));
    const stem: Stem = {
      key: alias, girl: life.girl, unit: plan.unit, band: lane.band, x: lane.x, w: lane.w, y, tone, label: timeAgo(answerTime(bot), now, true), about: aboutOf(resident, tone), name: resident.name, faded, lit: pointed === alias, news: busy && newsOf(resident) === "answer",
    };
    stems.push(stem);
    if (bay) ways.push({ stem, bay });
    if (!bay || !guest) {
      bodies.push({
        key: alias, girl: life.girl, place, x: Math.round(lane.x), y, unit: plan.unit, faded, attention, lane: lane.w / plan.unit, roof: [band.top + 2, 0],
        // Whoever is looked at gets her paint back.
        finish: unread || never || attention ? 1 : finishOf(minutes),
        // After a turn that has failed she has nothing to hand over, however long ago it was, until somebody has seen it.
        does: { kind: "idle", rest: life.rest, ended: unread && wentWrong(bot) ? "bad" : life.ended },
      });
      return;
    }
    bodies.push(...castBay(guest, bay, attention).map((body) => faded ? { ...body, faded } : body));
    // The floor of those above it stays free. Her words, her hair and the shadow of her window stand on it, and not on its edge.
    const under = plan.board && bay.box.y > plan.board.y + 1 ? FLOOR : 0;
    const beside = Math.min(TAPED[upper ? 1 : 0], bay.box.x);
    grounds.push(...closedIn(guest, { x: bay.box.x - beside, y: bay.box.y + under, w: bay.box.w + 2 * beside, h: bay.box.h - under }, bay.rows));
    const [chat] = (guest.over ?? life).chats;
    const scale = { key: alias, tone: bayTone(guest), faded };
    if (chat?.usage) {
      gauges.push({ ...scale, ...(bay.dial ?? { x: bay.head.x, y: bay.head.y + bay.head.h, w: bay.head.w }), share: chat.usage.percent / 100 });
    } else if (bay.dial) gauges.push({ ...scale, ...bay.dial, share: -1 });
  });
  // On a phone a line only says that she is up there, and in an upper row she has a floor.
  if (phone) for (const { stem } of ways) stem.up = plan.bands[stem.band].top;
  const leads = phone ? ways.flatMap(({ stem: { key, girl, tone, faded }, bay }): Lead[] => {
    const at: Point = [Math.round(bay.girl.x), bay.girl.y - ON_LINE];
    return bay.row > 0 ? [{ key, from: at, turn: at, to: at, under: SHOES * bay.girl.unit, girl, tone, faded }] : [];
  }) : leadsOf(ways, plan);
  return { bodies, stems, leads, gauges, grounds, bands: plan.bands };
}

/** Units from the floor up to the collar; above it a portrait begins. */
const CHIN = 48;
/** The list beside an opened agent, scrolled by `top`: a portrait of everybody, with as much paint as on the wall. */
export function castList(residents: readonly Resident[], plan: ListPlan, current: string, now: number, top = 0): Part {
  // What is above the list is covered by the head of the page.
  const lines = plan.lines.map((line) => ({ ...line, y: line.y - top }));
  const at = residents.findIndex(({ bot }) => bot.alias === current);
  return {
    // Under the portrait and not over it, as a colour of the page would be.
    grounds: at < 0 ? [] : [{ key: "chosen", box: lines[at], tone: stateOf(residents[at]), chosen: true }],
    bodies: residents.map((resident, index): Body => {
      const { bot: { alias }, place, life, unread, busy } = resident;
      const { x, y, h } = lines[index];
      // Hats and horns are higher than hair, and a line has to be seen between two of them.
      const unit = (h - 3) / 52.7;
      const minutes = minutesOf(resident, now);
      return {
        // Whoever is opened stands in her pane, and her portrait is another picture.
        key: alias === current ? `${alias}/list` : alias, girl: life.chats[0]?.girl ?? life.girl, place, unit, x: x + PORTRAIT / 2 + 2, y: y + h - 1 + CHIN * unit,
        // The tip of a tail beside her would look like dirt.
        within: { x: x + 3, y: y + 1, w: PORTRAIT - 8, h: h - 2 }, finish: busy || unread || Number.isNaN(minutes) ? 1 : finishOf(minutes),
        does: { kind: "portrait", awake: busy || unread || life.rest === "rest" },
      };
    }),
  };
}
/** Width of a portrait in the list. */
export const PORTRAIT = 42;

/** An opened agent in its pane. */
export function castRoom(guest: Guest, { pane, bay }: RoomPlan, attention: Attention): Part {
  const { alias } = guest.resident.bot;
  const [chat] = (guest.over ?? guest.resident.life).chats;
  const { y, h } = bay.box;
  return {
    bodies: castBay(guest, bay, attention),
    gauges: chat?.usage && bay.head.w ? [{ key: alias, x: bay.head.x, y: bay.head.y + bay.head.h, w: bay.head.w, share: chat.usage.percent / 100, tone: bayTone(guest) }] : [],
    grounds: [{ key: "board", box: { x: pane.x, y, w: pane.w, h } }, ...closedIn(guest, { ...bay.box, x: pane.x, w: pane.w }, bay.rows)],
  };
}

/** What the lines of the chart are called on the right: a clock time for today, a date for what is older. */
export function datesOf(minutes: readonly number[], now: number) {
  return [0, ...minutes].map((ago) => {
    const time = new Date(now - ago * 60_000);
    return ago < 1440 ? `${two(time.getHours())}:${two(time.getMinutes())}` : `${two(time.getMonth() + 1)}-${two(time.getDate())}`;
  });
}
