import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type FocusEvent, type KeyboardEvent, type ReactNode } from "react";
import { Feed } from "../utils/feed";
import { answerTime, wentWrong } from "./activity";
import { at } from "./Bay";
import { castList, PORTRAIT } from "./casting";
import { timeAgo } from "./environment";
import { BAR, planList, scrollTo, type ListPlan } from "./plan";
import { GLIDE } from "./sheet/orders";
import { useSheet } from "./SheetView";
import { Elapsed, useMinute } from "./time";
import { clockOf, foremost, lineText, roomLine, stateOf, STATES, type Resident } from "./words";

/** Lines lower than this have no room for two: of whoever works, and of everybody else. */
const TWO_LINES = [29, 31] as const;

/** How far the list is scrolled, and whether it is just being scrolled. */
type Scroll = { top: number; rolls: boolean };
/** A list that has not moved for so long stands still. */
const ROLLS_MS = 120;

type RailItem =
  | { kind: "heading"; key: string; label: string; count: number }
  | { kind: "resident"; resident: Resident };

const groupOf = (resident: Resident) => resident.unread ? "unread" : resident.busy ? "busy" : "other";
const groupLabel = (group: string) => group === "unread" ? "未读" : group === "busy" ? "工作中" : "其他";

function railItems(residents: readonly Resident[]): RailItem[] {
  const groups = new Map<string, Resident[]>();
  for (const resident of residents) {
    const group = groupOf(resident);
    const list = groups.get(group) ?? [];
    list.push(resident);
    groups.set(group, list);
  }
  return (["unread", "busy", "other"] as const).flatMap((group) => {
    const list = groups.get(group);
    if (!list?.length) return [];
    return [
      { kind: "heading", key: `heading-${group}`, label: groupLabel(group), count: list.length } as RailItem,
      ...list.map((resident) => ({ kind: "resident", resident }) as RailItem),
    ];
  });
}

/** The portraits beside the names. Only they are told anew while the list is scrolled. */
const Portraits = memo(function Portraits({ residents, plan, current, now, scroll }: {
  residents: readonly Resident[];
  plan: ListPlan;
  current: string;
  now: number;
  scroll: Feed<Scroll>;
}) {
  const { top, rolls } = useSyncExternalStore(scroll.subscribe, scroll.read);
  // Under a wheel or a finger they are where the names are, and do not glide there.
  useSheet("list", useMemo(() => ({ ...castList(residents, plan, current, now, top), dragged: rolls }), [current, now, plan, residents, rolls, top]));
  return null;
});

/** The browser scrolls the names, and tells the portraits how far. */
function useScroll(plan: ListPlan, index: number, current: string) {
  const list = useRef<HTMLDivElement>(null);
  const [scroll] = useState(() => new Feed<Scroll>({ top: scrollTo(plan, index), rolls: false }));
  const timers = useRef({ shows: 0, rolls: 0 });
  const previous = useRef({ index, whole: plan.whole, y: plan.lines[index]?.y });

  // Whoever comes from the wall finds the list where the opened agent is.
  useLayoutEffect(() => { list.current!.scrollTop = scroll.read().top; }, [scroll]);
  // A group can appear or disappear when an answer is read. Keep the open agent in sight before the
  // browser paints the new rows, while ordinary status changes leave somebody reading further down alone.
  useLayoutEffect(() => {
    const node = list.current!;
    const y = plan.lines[index]?.y;
    const changed = previous.current.index !== index || previous.current.whole !== plan.whole || previous.current.y !== y;
    if (changed) node.scrollTop = scrollTo(plan, index, node.scrollTop);
    scroll.publish({ top: node.scrollTop, rolls: false });
    previous.current = { index, whole: plan.whole, y };
  }, [index, plan.lines, plan.whole, scroll]);
  useEffect(() => {
    const { current: timer } = timers;
    // She is on her way to her pane first. If her line is not in sight the list follows.
    timer.shows = window.setTimeout(() => {
      const { top } = scroll.read();
      const next = scrollTo(plan, index, top);
      if (Math.abs(next - top) >= 1) list.current!.scrollTo({ top: next, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }, GLIDE);
    return () => window.clearTimeout(timer.shows);
    // Whoever is reading further down is not called back because somebody else has come or gone.
  }, [current, index, plan.lines[index]?.y, plan.view, plan.whole]);
  useEffect(() => () => window.clearTimeout(timers.current.rolls), []);

  const onScroll = () => {
    const { current: timer } = timers;
    const { top, rolls } = scroll.read();
    const next = list.current!.scrollTop;
    if (next === top && !rolls) return;
    window.clearTimeout(timer.shows);
    window.clearTimeout(timer.rolls);
    scroll.publish({ top: next, rolls: true });
    timer.rolls = window.setTimeout(() => scroll.publish({ ...scroll.read(), rolls: false }), ROLLS_MS);
  };
  /** Brings a line into sight for the keys, with a neighbour, and at once: they may be held down. */
  const show = (line: number) => { list.current!.scrollTop = scrollTo(plan, line, list.current!.scrollTop); };
  return { list, scroll, onScroll, show };
}

/** Everybody, one press away: the way from one agent to another without going back to the wall. */
export const Rail = memo(function Rail({ residents, current, high, back, onOpen }: {
  residents: readonly Resident[];
  current: string;
  /** Height of the window. */
  high: number;
  /** In the head of the list, over the portraits. */
  back: ReactNode;
  onOpen: (alias: string) => void;
}) {
  const now = useMinute();
  const orderedResidents = useMemo(() => [...residents].sort((left, right) => {
    const leftPriority = left.unread ? 0 : left.busy ? 1 : 2;
    const rightPriority = right.unread ? 0 : right.busy ? 1 : 2;
    return leftPriority - rightPriority || left.place - right.place || left.bot.alias.localeCompare(right.bot.alias, "zh-CN", { numeric: true, sensitivity: "base" });
  }), [residents]);
  const items = useMemo(() => railItems(orderedResidents), [orderedResidents]);
  const allPlan = useMemo(() => planList(high, items.length), [high, items.length]);
  const residentLines = useMemo(
    () => items.flatMap((item, index) => item.kind === "resident" ? [allPlan.lines[index]] : []),
    [allPlan.lines, items],
  );
  const plan = useMemo(() => ({ ...allPlan, lines: residentLines }), [allPlan, residentLines]);
  const { list, scroll, onScroll, show } = useScroll(plan, orderedResidents.findIndex(({ bot }) => bot.alias === current), current);
  /** The line that has the focus. */
  const [held, setHeld] = useState("");

  const onKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const index = orderedResidents.findIndex(({ bot }) => bot.alias === (event.target as HTMLElement).dataset.alias);
    const next = { ArrowUp: index - 1, ArrowDown: index + 1, Home: 0, End: orderedResidents.length - 1 }[event.key];
    if (index < 0 || next === undefined) return;
    event.preventDefault();
    const line = orderedResidents[next] && list.current!.querySelector<HTMLButtonElement>(`[data-alias="${CSS.escape(orderedResidents[next].bot.alias)}"]`);
    if (!line) return;
    line.focus({ preventScroll: true });
    show(next);
  };
  const onBlur = (event: FocusEvent<HTMLUListElement>) => { if (!event.currentTarget.contains(event.relatedTarget)) setHeld(""); };

  // One tab stop for the whole list: where the focus is, otherwise at the opened agent.
  const has = (alias: string) => orderedResidents.some(({ bot }) => bot.alias === alias);
  const firstTab = has(held) ? held : has(current) ? current : orderedResidents[0]?.bot.alias;
  return (
    <nav className="house-rail" aria-label="智能体" style={{ "--house-portrait": `${PORTRAIT}px` } as CSSProperties}>
      <div className="house-rail-head">{back}</div>
      <Portraits residents={orderedResidents} plan={plan} current={current} now={now} scroll={scroll} />
      <div ref={list} className="house-rail-list" data-scrolls={plan.whole > plan.view || undefined} onScroll={onScroll}>
        <ul style={{ height: plan.whole }} onKeyDown={onKeyDown} onBlur={onBlur}>
          {items.map((item, index) => {
            const line = allPlan.lines[index];
            if (!line) return null;
            if (item.kind === "heading") {
              return (
                <li key={item.key} className="house-rail-section" style={{ ...at({ ...line, y: line.y - BAR }), width: "100%" }}>
                  <span>{item.label}</span><b>{item.count}</b>
                </li>
              );
            }
            const resident = item.resident;
            const { bot, name, life } = resident;
            const doing = roomLine(resident);
            const chat = foremost(life);
            // Whoever has no work: how she is, and since when.
            const free = doing.tone === "rest" || doing.tone === "new" || doing.tone === "failed";
            const ago = free ? timeAgo(answerTime(bot), now) : "";
            const { lines } = doing;
            const preview = resident.unread && !wentWrong(bot) ? bot.lastAnswerPreview?.trim() ?? "" : "";
            const detail = preview || doing.subject;
            return (
              <li key={bot.alias} style={{ ...at({ ...line, y: line.y - BAR }), width: "100%" }}>
                <button
                  type="button"
                  className="house-neighbour"
                  data-alias={bot.alias}
                  data-tone={stateOf(resident)}
                  data-unread={resident.unread || undefined}
                  data-single={line.h < TWO_LINES[free ? 1 : 0] || undefined}
                  aria-label={[name, lineText(doing), detail, resident.unread ? "未读" : ""].filter(Boolean).join("，")}
                  aria-current={bot.alias === current || undefined}
                  title={[lineText(doing), detail].filter(Boolean).join("，")}
                  tabIndex={bot.alias === firstTab ? 0 : -1}
                  onFocus={() => setHeld(bot.alias)}
                  onClick={() => onOpen(bot.alias)}
                >
                  <span className="house-neighbour-text">
                    <strong>{name}</strong>
                    <span className="house-neighbour-state">
                      <b>{ago ? STATES[stateOf(resident)] : doing.verb}</b>
                      {detail ? <span>{detail}</span> : null}
                      {lines ? <small>{lines.added ? <ins>+{lines.added}</ins> : null}{lines.removed ? <del>−{lines.removed}</del> : null}</small> : null}
                      {ago ? <time>{ago}</time> : !free && !life.vague && chat && clockOf(chat) ? <time><Elapsed since={clockOf(chat)} /></time> : null}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </nav>
  );
});
