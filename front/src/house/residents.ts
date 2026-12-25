import { useEffect, useMemo, useRef, useState } from "react";
import { getBusyActivity, isBotBusy } from "../app/botActivity";
import type { ActivitySnapshot, BotSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { botDisplayName } from "../utils/botDisplayName";
import { hasCapability } from "../utils/capabilities";
import { keepSame, Observer } from "./activity";
import { guestOf, UNSURE_MS, type Guest, type Work } from "./casting";
import { assignPlaces } from "./people";
import { useSheet } from "./SheetView";
import { useMinute, useStop } from "./time";
import { useActivity } from "./useActivity";
import type { HouseSession } from "./useHouseSession";
import { atWork, type Resident } from "./words";

/** What goes on by a report: every chat, and every helper that has not finished. */
const goingOn = ({ items }: ActivitySnapshot) => items.flatMap(({ alias, chats, tasks }) => [
  ...chats.map(({ id }) => ({ alias, chat: id, key: `${alias}/${id}` })),
  ...tasks.filter(({ status }) => status === "running" || status === "queued").map(({ taskId }) => ({ alias, chat: "", key: `${alias}//${taskId}` })),
]);
type Going = ReturnType<typeof goingOn>;
/** Whether a list no longer names the work that has gone; helpers are only a number in it. */
const knows = (list: readonly BotSummary[], gone: Going, still: Going) => gone.every(({ alias, chat }) => {
  const bot = list.find((other) => other.alias === alias);
  if (!bot) return true;
  return still.some((other) => other.alias === alias) ? !getBusyActivity(bot).chats.some(({ id }) => id === chat) : !isBotBusy(bot);
});

/** Everybody in the order of their places, with what they are doing. */
export function useResidents(house: HouseSession, client: WebBotClient) {
  const list = useMemo(() => house.bots ?? [], [house.bots]);
  const { report, reports } = useActivity(client, list, house.host);
  // Whoever is on the stage, on the wall or in an opened agent: no clock goes on while the host is silent.
  const stop = useStop();
  useSheet("host", useMemo(() => stop ? { asOf: stop } : null, [stop]));
  const blind = !hasCapability(house.session, "view_chat_trace");
  const minute = useMinute();
  const [observer] = useState(() => new Observer());
  const known = useRef<readonly Resident[]>([]);
  const names = useRef<readonly string[]>([]);
  const places = useMemo(() => {
    const before = names.current;
    names.current = list.map(({ alias }) => alias);
    return assignPlaces(names.current, before);
  }, [list]);

  const going = useRef<{ work: Going; at: number; doubted: readonly string[] }>({ work: [], at: 0, doubted: [] });
  const { catchUp } = house;
  useEffect(() => {
    if (!report.data) return;
    const { work, at, doubted } = going.current;
    const still = goingOn(report.data);
    // Busy only by the list: that may be out of date as well, or hidden from this account. So it is asked about once.
    const unseen = list.filter((bot) => isBotBusy(bot) && bot.canOperate !== false && !still.some(({ alias }) => alias === bot.alias)).map(({ alias }) => alias);
    going.current = { work: still, at: Date.now(), doubted: unseen };
    const gone = [
      ...work.filter(({ key }) => !still.some((other) => other.key === key)),
      ...unseen.filter((alias) => !doubted.includes(alias)).map((alias) => ({ alias, chat: "", key: alias })),
    ];
    if (gone.length > 0) void catchUp(at, (bots) => knows(bots, gone, still));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a list that has just come is ahead of the report
  }, [catchUp, report]);

  const residents = useMemo(() => {
    const now = Date.now();
    const unread = new Set(house.unread);
    const next = [...list].sort((left, right) => places.get(left.alias)! - places.get(right.alias)!).map((bot): Resident => {
      const { alias } = bot;
      const last = known.current.find((resident) => resident.bot.alias === alias);
      const life = keepSame(last?.life, observer.room(bot, report, { now, unread: unread.has(alias), blind }));
      const busy = isBotBusy(bot) || life.chats.length > 0 || atWork(life.helpers).length > 0;
      const resident: Resident = { bot, name: botDisplayName(bot), place: places.get(alias)!, busy, unread: unread.has(alias), life };
      return last && (Object.keys(resident) as (keyof Resident)[]).every((key) => last[key] === resident[key]) ? last : resident;
    });
    // As long as nothing has happened it is the same list, and nobody is written again.
    if (next.length !== known.current.length || next.some((resident, i) => resident !== known.current[i])) known.current = next;
    return known.current;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- with every minute somebody may have fallen asleep
  }, [blind, house.unread, list, minute, observer, places, report]);
  return { list, residents, reports };
}

/** Those at work, and for a moment those who have just finished, with what it was. */
export function useGuests(residents: readonly Resident[]) {
  const works = useRef(new Map<string, Work>());
  const [over, setOver] = useState(0);
  const guests = useMemo(() => {
    const now = Date.now();
    const list = new Map<string, Guest>();
    const next = new Map<string, Work>();
    // Found out while the page is written, so that nobody leaves for the one picture in between.
    for (const resident of residents) {
      const { alias } = resident.bot;
      const found = guestOf(resident, works.current.get(alias), now);
      if (!found) continue;
      next.set(alias, found.work);
      list.set(alias, found.guest);
    }
    // Whoever is no longer in the list of agents is forgotten with it.
    works.current = next;
    return list;
  }, [over, residents]);
  useEffect(() => {
    const ends = Math.min(...[...works.current.values()].map(({ gone, until }) => until || (gone ? gone + UNSURE_MS : Infinity)));
    if (ends === Infinity) return;
    const timer = window.setTimeout(() => setOver((times) => times + 1), Math.max(0, ends - Date.now()) + 20);
    return () => window.clearTimeout(timer);
  }, [guests]);
  return guests;
}
