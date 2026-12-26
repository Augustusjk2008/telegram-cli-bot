import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type FocusEvent, type KeyboardEvent, type ReactNode } from "react";
import { Feed } from "../utils/feed";
import { answerTime } from "./activity";
import { at } from "./Bay";
import { castList, PORTRAIT } from "./casting";
import { timeAgo } from "./environment";
import { BAR, LIST, planList, scrollTo, type ListPlan } from "./plan";
import { GLIDE, type Box } from "./sheet/orders";
import { useSheet } from "./SheetView";
import { Elapsed, useMinute } from "./time";
import { answerPreview, clockOf, foremost, lineText, roomLine, stateOf, STATES, type Resident } from "./words";

/** How far the list is scrolled, and whether it is just being scrolled. */
type Scroll = { top: number; rolls: boolean };
/** A list that has not moved for so long stands still. */
const ROLLS_MS = 120;

const GROUPS = ["未读", "工作中", "其他"];
/** Whoever has something new comes first, then who is at work; in a group they keep the order of the wall. */
const groupsOf = (residents: readonly Resident[]) => GROUPS.map((_, group) => residents
  .filter(({ unread, busy }) => group === (unread ? 0 : busy ? 1 : 2))
  .sort((left, right) => left.place - right.place));

/** Whether all of a line is in sight. */
function sees({ lines, view }: ListPlan, index: number, top: number) {
  const line = lines[index];
  return Boolean(line) && line.y - BAR >= top && line.y - BAR + line.h <= top + view;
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

const place = (line: Box) => ({ ...at({ ...line, y: line.y - BAR }), width: "100%" });

/** The browser scrolls the names, and tells the portraits how far. */
function useScroll(plan: ListPlan, index: number, current: string) {
  const list = useRef<HTMLDivElement>(null);
  const [scroll] = useState(() => new Feed<Scroll>({ top: scrollTo(plan, index), rolls: false }));
  const timers = useRef({ shows: 0, rolls: 0 });
  const shown = useRef({ plan, index, current });

  // Whoever comes from the wall finds the list where the opened agent is.
  useLayoutEffect(() => { list.current!.scrollTop = scroll.read().top; }, [scroll]);
  useLayoutEffect(() => {
    const node = list.current!;
    const { current: before } = shown;
    shown.current = { plan, index, current };
    // An answer that has been read takes the opened agent to another group. If she was in sight she stays in sight,
    // but whoever is reading further down is not called back, whatever changes there.
    if (before.current === current && sees(before.plan, before.index, scroll.read().top) && !sees(plan, index, node.scrollTop)) {
      node.scrollTop = scrollTo(plan, index, node.scrollTop);
    }
    // Only the browser knows where it can stand: between two pixels it cannot, nor further down than it goes.
    scroll.publish({ top: node.scrollTop, rolls: false });
  }, [current, index, plan, scroll]);
  useEffect(() => {
    const { current: timer } = timers;
    // She is on her way to her pane first. If her line is not in sight the list follows.
    timer.shows = window.setTimeout(() => {
      const { top } = scroll.read();
      const next = scrollTo(shown.current.plan, shown.current.index, top);
      if (Math.abs(next - top) >= 1) list.current!.scrollTo({ top: next, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }, GLIDE);
    return () => window.clearTimeout(timer.shows);
  }, [current, plan.view, scroll]);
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
  const groups = useMemo(() => groupsOf(residents), [residents]);
  const ordered = useMemo(() => groups.flat(), [groups]);
  const [unread, busy, others] = groups.map(({ length }) => length);
  const plan = useMemo(
    () => planList(high, [{ count: unread, news: true }, { count: busy, news: true }, { count: others, news: false }]),
    [high, unread, busy, others],
  );
  const { list, scroll, onScroll, show } = useScroll(plan, ordered.findIndex(({ bot }) => bot.alias === current), current);
  /** The line that has the focus. */
  const [held, setHeld] = useState("");

  const onKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const index = ordered.findIndex(({ bot }) => bot.alias === (event.target as HTMLElement).dataset.alias);
    const next = { ArrowUp: index - 1, ArrowDown: index + 1, Home: 0, End: ordered.length - 1 }[event.key];
    if (index < 0 || next === undefined) return;
    event.preventDefault();
    const line = ordered[next] && list.current!.querySelector<HTMLButtonElement>(`[data-alias="${CSS.escape(ordered[next].bot.alias)}"]`);
    if (!line) return;
    line.focus({ preventScroll: true });
    show(next);
  };
  const onBlur = (event: FocusEvent<HTMLUListElement>) => { if (!event.currentTarget.contains(event.relatedTarget)) setHeld(""); };

  // One tab stop for the whole list: where the focus is, otherwise at the opened agent.
  const has = (alias: string) => ordered.some(({ bot }) => bot.alias === alias);
  const firstTab = has(held) ? held : has(current) ? current : ordered[0]?.bot.alias;
  return (
    <nav className="house-rail" aria-label="智能体" style={{ "--house-portrait": `${PORTRAIT}px` } as CSSProperties}>
      <div className="house-rail-head">{back}</div>
      <Portraits residents={ordered} plan={plan} current={current} now={now} scroll={scroll} />
      <div ref={list} className="house-rail-list" data-scrolls={plan.whole > plan.view || undefined} onScroll={onScroll}>
        <ul style={{ height: plan.whole }} onKeyDown={onKeyDown} onBlur={onBlur}>
          {groups.map(({ length }, index) => length > 0 && (
            <li key={GROUPS[index]} className="house-rail-section" style={place(plan.heads[index])}>
              <span>{GROUPS[index]}</span><b>{length}</b>
            </li>
          ))}
          {ordered.map((resident, index) => {
            const { bot, name, life } = resident;
            const doing = roomLine(resident);
            const chat = foremost(life);
            // Whoever has no work: how she is, and since when.
            const free = doing.tone === "rest" || doing.tone === "new" || doing.tone === "failed";
            const ago = free ? timeAgo(answerTime(bot), now) : "";
            const { lines } = doing;
            // Whoever is at work again is told by that and not by the answer before it.
            const said = free ? answerPreview(resident) : "";
            const news = resident.unread && !free ? "未读" : "";
            const line = plan.lines[index];
            return (
              <li key={bot.alias} style={place(line)}>
                <button
                  type="button"
                  className="house-neighbour"
                  data-alias={bot.alias}
                  data-tone={stateOf(resident)}
                  data-unread={resident.unread || undefined}
                  data-single={line.h < LIST.two || undefined}
                  aria-label={[name, lineText(doing), said, news].filter(Boolean).join("，")}
                  aria-current={bot.alias === current || undefined}
                  title={[lineText(doing), said].filter(Boolean).join("，")}
                  tabIndex={bot.alias === firstTab ? 0 : -1}
                  onFocus={() => setHeld(bot.alias)}
                  onClick={() => onOpen(bot.alias)}
                >
                  <strong>{name}</strong>
                  <span className="house-neighbour-state">
                    <b>{ago ? STATES[stateOf(resident)] : doing.verb}</b>
                    {said ? <q>{said}</q> : doing.subject ? <span>{doing.subject}</span> : null}
                    {lines ? <small>{lines.added ? <ins>+{lines.added}</ins> : null}{lines.removed ? <del>−{lines.removed}</del> : null}</small> : null}
                  </span>
                  {ago ? <time>{ago}</time> : !free && !life.vague && chat && clockOf(chat) ? <time><Elapsed since={clockOf(chat)} /></time> : null}
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </nav>
  );
});
