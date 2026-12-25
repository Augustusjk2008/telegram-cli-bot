import { Fragment, memo, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type FocusEvent, type KeyboardEvent, type ReactNode } from "react";
import { answerTime } from "./activity";
import { at, BayWords, Silence } from "./Bay";
import { castWall, crewOf, datesOf, shownBy, type Guest } from "./casting";
import { timeAgo } from "./environment";
import { broadsOf, inOneLine, MARKS, PHONE, planWall, wordsOf, type Bay, type WallPlan } from "./plan";
import { useGuests } from "./residents";
import { useSheet } from "./SheetView";
import { useMinute, useStop } from "./time";
import { atWork, bayStory, cliName, ENDS, LAST_FAILED, lineText, NEVER, newsOf, roomLine, stateOf, STATES, summary, type Resident } from "./words";

/** Whoever rests looks up when the pointer stays with them for a moment. */
const NOTICED_MS = 260;
/** Whoever is looked for is only gone to once nobody has typed for so long. */
const TYPED_MS = 400;
/** What leaves the board is faded out by then. */
const LEAVE_MS = 260;

/** How long the work has been going on, or how long ago the last answer was. */
function sinceOf({ bot, busy, life: { chats: [chat] } }: Resident, now: number) {
  if (!busy) return timeAgo(answerTime(bot), now);
  const minutes = chat?.since ? Math.floor((now - chat.since) / 60_000) : 0;
  return minutes > 0 ? `已经 ${minutes} 分钟` : "";
}

/** So thick is the line at the top of a band. */
const LINE = 2;

/** To a pixel of the screen, as the stage does with its lines: so the plates meet them. */
const snap = (value: number) => Math.round(value * window.devicePixelRatio) / window.devicePixelRatio;

const Lane = memo(function Lane({ resident, over, since, x, w, high, foot, plate, last, left, right, end, size, single, faded, tabbable, onOpen, onPoint }: {
  resident: Resident;
  /** The work has just ended, and the bay shows how. */
  over: boolean;
  /** In words, so that nothing is written again before they change. */
  since: string;
  /** Its left edge. */
  x: number;
  w: number;
  /** Height of the whole lane, and of the part with the name; `foot` is where it ends. */
  high: number;
  foot: number;
  plate: number;
  /** Below it nothing follows; otherwise its plate ends above the line that the next band begins with. */
  last: boolean;
  /** Pixels that the plate gives up at its sides. */
  left: number;
  right: number;
  /** The last one of its band. */
  end: boolean;
  /** Of the name, in pixels, and whether it stands in one line. */
  size: number;
  single: boolean;
  /** Does not fit the name that is being looked for. */
  faded: boolean;
  tabbable: boolean;
  onOpen: (alias: string) => void;
  onPoint: (alias: string) => void;
}) {
  const { bot, name, busy, life } = resident;
  const story = useId();
  const words = useMemo(() => single ? [name] : wordsOf(name, size, w), [name, single, size, w]);
  const line = roomLine(resident);
  const state = stateOf(resident);
  const { tone, word } = over ? ENDS[life.ended] : { tone: state, word: STATES[state] };
  const news = newsOf(resident);
  const helpers = atWork(life.helpers).length;
  // The picture shows how many are at work; to those who cannot see it, it is said.
  const notes = [life.chats.length > 1 ? `${life.chats.length} 个会话` : "", helpers > 0 ? `带 ${helpers} 个帮手` : "", news && news !== state ? news === "answer" ? "有新回复" : LAST_FAILED : ""];
  const doing = line.tone === "rest" && since ? since : lineText(line);
  return (
    <li style={at({ x, y: foot, w, h: 0 })}>
      <button
        type="button"
        className="house-lane"
        style={{ height: high }}
        data-alias={bot.alias}
        data-state={tone}
        data-faded={faded || undefined}
        tabIndex={tabbable ? 0 : -1}
        aria-label={[name, doing, ...notes].filter(Boolean).join("，")}
        aria-describedby={busy ? story : undefined}
        onClick={() => onOpen(bot.alias)}
        // Not where only the pointer was before.
        onFocus={(event) => { if (event.currentTarget.matches(":focus-visible")) onPoint(bot.alias); }}
        onPointerEnter={() => onPoint(bot.alias)}
      >
        <span className="house-foot" data-end={end || undefined} aria-hidden="true" style={{ height: plate - (last ? 0 : LINE), bottom: last ? 0 : LINE, left, right }}>
          <i>{!over && line.verb === NEVER ? NEVER : word}</i>
          <strong data-single={single || undefined} data-words={words.length > 1 || undefined}>{words.map((word, i) => <Fragment key={i}>{i ? <wbr /> : null}{word}</Fragment>)}</strong>
          <span>{cliName(bot.cliType)}</span>
        </span>
      </button>
      {busy ? <p id={story} hidden>{bayStory(resident, since)}</p> : null}
    </li>
  );
});

/** `turn` counts how often the words in it have got another arrangement. */
type Shown = { bay: Bay; guest: Guest; leaves: boolean; turn: number };
const sameShape = (a: Bay, b: Bay) => a.size === b.size && a.lines === b.lines && Math.abs(a.box.w - b.box.w) < 1;
/** The bays of the plan, and those that are just being given up. */
function useBays(plan: WallPlan | null, guests: ReadonlyMap<string, Guest>): readonly Shown[] {
  const present = useMemo(
    () => (plan?.bays ?? []).flatMap((bay): Shown[] => { const guest = guests.get(bay.alias); return guest ? [{ bay, guest, leaves: false, turn: 0 }] : []; }),
    [guests, plan],
  );
  const [shown, setShown] = useState<readonly Shown[]>(present);
  const list = useMemo(() => {
    const before = new Map(shown.map((item) => [item.bay.alias, item]));
    const here = present.map((item) => {
      const last = before.get(item.bay.alias);
      before.delete(item.bay.alias);
      return last ? { ...item, turn: last.turn + (sameShape(last.bay, item.bay) ? 0 : 1) } : item;
    });
    return [...here, ...[...before.values()].map((item) => ({ ...item, leaves: true }))];
  }, [present, shown]);
  const leaving = list.length > present.length;
  useEffect(() => {
    const stay = list.filter(({ leaves }) => !leaves);
    if (!leaving) { setShown(stay); return; }
    const timer = window.setTimeout(() => setShown(stay), LEAVE_MS);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the list only says the same again after that
  }, [leaving, present]);
  return list;
}
/** Words that get another arrangement would cross each other and her on their way, so they go at once and come again where they belong. */
function useTurns(bays: readonly Shown[]) {
  const board = useRef<HTMLDivElement>(null);
  const [turns] = useState(() => new WeakMap<Element, number>());
  useLayoutEffect(() => {
    const turned = [...board.current?.children ?? []].filter((bay, i) => {
      const last = turns.get(bay);
      turns.set(bay, bays[i].turn);
      return last !== undefined && last !== bays[i].turn;
    });
    if (!turned.length) return;
    for (const bay of turned) bay.setAttribute("data-held", "");
    void board.current!.offsetHeight;
    for (const bay of turned) bay.removeAttribute("data-held");
  }, [bays, turns]);
  return board;
}

/** Moves the page if the name of somebody is out of sight, and then no further than it has to. What lies under a phone's keyboard is out of sight, too. */
function bringIntoSight(whole: Element, name: Element) {
  const above = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
  const { offsetTop = 0, height = window.innerHeight } = window.visualViewport ?? {};
  const [{ top: from }, { top, bottom }] = [whole.getBoundingClientRect(), name.getBoundingClientRect()];
  const below = bottom + 8 - offsetTop - height;
  if (top >= above && below <= 8) return;
  // Everything that belongs to it, as far as the name stays in sight.
  const by = below > 0 ? below : Math.max(below, from - above);
  window.scrollBy({ top: by, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

/** Everybody on one sheet of time, and whoever works on the board above it. */
export function Wall({ residents, size, opened, loading, error, mayCreate, mark, links, onPlan, onOpen }: {
  residents: readonly Resident[];
  size: { w: number; h: number };
  /** The agent that is open; then the wall is out of sight. */
  opened: string;
  loading: boolean;
  error: string;
  /** This account may create an agent. */
  mayCreate: boolean;
  /** In front of and behind what the head tells. */
  mark: ReactNode;
  links: ReactNode;
  /** How high the page has to be for everybody, and how much of it the board is; nothing before anybody is known. */
  onPlan: (high: number, board: number) => void;
  onOpen: (alias: string) => void;
}) {
  const lanes = useRef<HTMLUListElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [pointed, setPointed] = useState("");
  const [noticed, setNoticed] = useState("");
  const visible = !opened;
  /** Who was open last. */
  const [from, setFrom] = useState(opened);
  if (opened && opened !== from) setFrom(opened);
  const now = useMinute();
  const stop = useStop();

  const guests = useGuests(residents);
  const shown = useMemo(() => shownBy(residents, guests), [guests, residents]);
  const count = residents.length;
  const busy = JSON.stringify(residents.flatMap(({ bot: { alias } }) => { const guest = guests.get(alias); return guest ? [{ alias, ...crewOf(guest) }] : []; }));
  const { broads, widest, short } = useMemo(() => broadsOf(residents.map(({ name }) => name)), [residents]);
  const plan = useMemo(() => size.w > 0 && count > 0 ? planWall(size, count, JSON.parse(busy) as Parameters<typeof planWall>[2], widest, short) : null, [busy, count, short, size, widest]);
  // Behind an opened agent no clock has to be written.
  const bays = useBays(visible ? plan : null, guests);
  const words = useTurns(bays);
  const [high, board] = [plan?.h ?? 0, plan?.board?.h ?? 0];
  // Before anything is drawn: a canvas as high as a narrow window needed it would stay so high in a wide one.
  useLayoutEffect(() => onPlan(high, board), [board, high, onPlan]);

  const needle = query.trim().toLowerCase();
  const fits = useCallback(({ bot, name }: Resident) => !needle || `${name}\n${bot.alias}\n${bot.workingDir}`.toLowerCase().includes(needle), [needle]);
  const found = needle ? residents.find(fits) : undefined;
  const current = residents.find(({ bot }) => bot.alias === pointed) ?? found;
  const marked = current?.bot.alias ?? "";
  const dates = useMemo(() => datesOf(MARKS.map(([minutes]) => minutes), now), [now]);
  const part = useMemo(
    () => visible && plan ? { ...castWall(shown, guests, plan, { now, pointed: marked, noticed, fits, phone: size.w < PHONE }), dates } : null,
    [dates, fits, guests, marked, noticed, now, plan, shown, size.w, visible],
  );
  useSheet("wall", part);
  /** The lines from a lower band that go up beside a plate need a pixel of it. */
  const insetOf = (x: number, foot: number) => Number(part?.leads?.some(({ from, turn }) => from[1] > foot && turn[1] < foot && Math.abs(turn[0] - x) < 1) ?? false);

  useEffect(() => {
    setNoticed("");
    if (!pointed) return;
    const timer = window.setTimeout(() => setNoticed(pointed), NOTICED_MS);
    return () => window.clearTimeout(timer);
  }, [pointed]);

  const laneOf = (alias: string) => lanes.current?.querySelector<HTMLButtonElement>(`[data-alias="${CSS.escape(alias)}"]`) ?? null;
  // Typing anywhere looks for an agent. With a keyboard the field has the focus from the start,
  // because an input method for Chinese only catches the first letter in a field. Whoever comes back
  // from an agent goes on from there.
  useEffect(() => {
    if (!visible) {
      setQuery("");
      setPointed("");
      return;
    }
    const lane = laneOf(from);
    if (lane) lane.focus({ preventScroll: true });
    else if (!window.matchMedia("(pointer: coarse)").matches) input.current?.focus({ preventScroll: true });
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, [contenteditable], dialog, [role='dialog']")) return;
      if (event.key.length === 1 && event.key !== " " && event.key !== "/") input.current?.focus();
      if (event.key === "/") {
        event.preventDefault();
        input.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [from, visible]);

  const wanted = found?.bot.alias ?? "";
  const [told, setTold] = useState("");
  useEffect(() => {
    if (!wanted) { setTold(""); return; }
    const timer = window.setTimeout(() => {
      setTold(wanted);
      // Whoever is at work is found on the board.
      const bay = words.current?.querySelector(`[data-alias="${CSS.escape(wanted)}"]`);
      const whole = bay ?? laneOf(wanted);
      const name = bay ?? whole?.querySelector(".house-foot");
      if (whole && name) bringIntoSight(whole, name);
    }, TYPED_MS);
    return () => window.clearTimeout(timer);
  }, [needle, wanted, words]);

  const onKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    const index = residents.findIndex(({ bot }) => bot.alias === (document.activeElement as HTMLElement | null)?.dataset.alias);
    if (event.key === "Escape") return setQuery("");
    const across = plan ? plan.lanes.filter(({ band }) => band === 0).length : 1;
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -across, ArrowDown: across, Home: -Infinity, End: Infinity }[event.key];
    if (index < 0 || !step) return;
    event.preventDefault();
    // While somebody is looked for, the keys go from hit to hit, whatever lies between them.
    const that = (step < 0 ? residents.slice(0, index) : residents.slice(index + 1)).filter(fits);
    const far = !Number.isFinite(step);
    const next = far || needle ? that.at(step < 0 === far ? 0 : -1) : residents[index + step];
    if (next) laneOf(next.bot.alias)?.focus();
    else if (event.key === "ArrowUp") input.current?.focus();
  };

  const onBlur = (event: FocusEvent<HTMLUListElement>) => { if (!event.currentTarget.contains(event.relatedTarget)) setPointed(""); };

  const firstTab = (current ?? residents.find(({ bot }) => bot.alias === from) ?? residents[0])?.bot.alias;
  return (
    <main className="house-front" data-away={visible ? undefined : ""} inert={!visible} aria-hidden={!visible || undefined}>
      <header className="house-head">
        {mark}
        <p className="house-sum">
          {count > 0 ? <span><b>{count}</b>个<i>智能体</i></span> : null}
          {summary(shown).map((item) => <span key={item.state} data-state={item.state}><b>{item.count}</b>{STATES[item.state]}</span>)}
          <Silence />
        </p>
        <p className="house-where">
          {current ? (
            <>
              <strong>{current.name}</strong>
              {current.name === current.bot.alias ? null : <span>{current.bot.alias}</span>}
              <span dir="rtl"><bdi dir="ltr">{current.bot.remoteWorkspace?.root || current.bot.workingDir}</bdi></span>
            </>
          ) : null}
        </p>
        <input
          ref={input}
          type="search"
          className="house-search"
          value={query}
          placeholder="输入名字查找"
          aria-label="查找智能体"
          onChange={(event) => {
            setQuery(event.target.value);
            setPointed("");
          }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            // The key that leads here from everywhere else is no letter of a name.
            if (event.key === "/" && !query) event.preventDefault();
            if (event.key === "Enter" && found) onOpen(found.bot.alias);
            if (event.key === "Escape") setQuery("");
            if (event.key === "ArrowDown") {
              event.preventDefault();
              lanes.current?.querySelector<HTMLButtonElement>(".house-lane[tabindex='0']")?.focus();
            }
          }}
        />
        {links}
      </header>
      {plan ? (
        <>
          <ul ref={lanes} className="house-lanes" style={{ "--hair": `${1 / window.devicePixelRatio}px`, "--name": `${plan.names.size}px`, "--lines": plan.names.lines } as CSSProperties} onKeyDown={onKeyDown} onPointerLeave={() => setPointed("")} onBlur={onBlur}>
            {shown.map((resident, index) => {
              const { alias } = resident.bot;
              const { x: middle, w, band } = plan.lanes[index];
              const { top, foot } = plan.bands[band];
              const [x, right] = [snap(middle - w / 2), snap(middle + w / 2)];
              const [head, low] = [snap(foot), snap(foot + plan.plate)];
              return (
                <Lane
                  key={alias}
                  resident={resident}
                  over={Boolean(guests.get(alias)?.over)}
                  since={sinceOf(resident, resident.busy && stop || now)}
                  x={x}
                  w={right - x}
                  high={low - top}
                  foot={low}
                  plate={low - head}
                  last={band === plan.bands.length - 1}
                  left={insetOf(x, foot)}
                  right={insetOf(right, foot)}
                  end={plan.lanes[index + 1]?.band !== band}
                  size={plan.names.size}
                  single={inOneLine(broads[index], plan.names.size, w)}
                  faded={!fits(resident)}
                  tabbable={alias === firstTab}
                  onOpen={onOpen}
                  onPoint={setPointed}
                />
              );
            })}
          </ul>
          {/* The same as in the names of the lanes, for the eye. */}
          <div ref={words} className="house-board" aria-hidden="true">
            {bays.map(({ bay, guest, leaves, turn }) => (
              <article
                key={bay.alias}
                className="house-bay"
                data-alias={bay.alias}
                data-size={bay.size}
                data-leaves={leaves || undefined}
                data-again={turn % 2 ? "" : undefined}
                data-faded={!fits(guest.resident) || undefined}
                style={at(bay.box)}
                onClick={() => onOpen(bay.alias)}
                onPointerEnter={() => setPointed(bay.alias)}
                onPointerLeave={() => setPointed("")}
              >
                <BayWords guest={guest} bay={bay} />
              </article>
            ))}
          </div>
        </>
      ) : null}
      {/* Whom the return key opens, for those who do not see it. */}
      <p className="sr-only" role="status">{residents.find(({ bot }) => bot.alias === told)?.name}</p>
      {count === 0 || (needle && !found) ? (
        <p className="house-note" role="status">
          {error ? `读取智能体失败：${error}` : loading ? "正在加载…" : needle ? `没有名字里带“${query.trim()}”的智能体` : mayCreate ? "还没有智能体。请先在经典界面里新建一个。" : "还没有智能体。"}
        </p>
      ) : null}
    </main>
  );
}
