import {
  memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode,
} from "react";
import { cliTypeLabel } from "../utils/cliType";
import { LineText, useRemark } from "./Captions";
import { useDevicePixelRatio } from "./environment";
import { layOut, type Wall as WallPlan } from "./layout";
import type { Palette } from "./stage/palette";
import { frameSize, RoomCanvas, type Frame } from "./stage/RoomCanvas";
import type { Theatre } from "./stage/theatre";
import { atWork, lineText, roomLine, summary, type Resident } from "./words";

/** Whoever rests looks up when the pointer stays with them for a moment. */
const NOTICED_MS = 260;
/** Whoever has just finished keeps their space until they have shown how it went. */
const LINGER_MS = 4_500;

const Pane = memo(function Pane({ resident, frame, stage, palette, theatre, still, noticed, faded, travels, tabbable, onOpen, onPoint }: {
  resident: Resident;
  frame: Frame;
  stage: WallPlan["stage"];
  palette: Palette;
  theatre: Theatre;
  still: boolean;
  noticed: boolean;
  /** Does not fit the name that is being looked for. */
  faded: boolean;
  /** This is the agent that is opened or left. */
  travels: boolean;
  tabbable: boolean;
  onOpen: (alias: string) => void;
  onPoint: (alias: string) => void;
}) {
  const { bot, name, place, busy, unread, life } = resident;
  const line = roomLine(resident);
  const helpers = atWork(life.helpers).length;
  // The picture shows how many are at work; to those who cannot see it, it is said.
  const notes = [life.chats.length > 1 ? `${life.chats.length} 个会话` : "", helpers > 0 ? `带 ${helpers} 个帮手` : ""];
  const state = useMemo(() => noticed && !busy ? { ...life.state, attention: "seen" as const } : life.state, [busy, life.state, noticed]);
  const speaker = life.chats.find(({ remark }) => remark);
  const { follow, bubble } = useRemark({ remark: speaker?.remark ?? "", speaker: speaker?.id ?? "", frame, most: 230, lines: 2 });
  const { across, down } = frameSize(frame);
  return (
    <li style={stage && busy ? { gridColumn: "1 / -1" } : undefined}>
      <button
        type="button"
        className="house-pane"
        data-alias={bot.alias}
        data-state={line.tone === "plea" ? "plea" : busy ? "busy" : unread ? "new" : life.state.rest}
        data-faded={faded || undefined}
        tabIndex={tabbable ? 0 : -1}
        aria-label={[name, lineText(line), ...notes, unread && line.tone !== "new" ? "有新回复" : ""].filter(Boolean).join("，")}
        onClick={() => onOpen(bot.alias)}
        onFocus={() => onPoint(bot.alias)}
        onPointerEnter={() => onPoint(bot.alias)}
      >
        <span className="house-pane-head" aria-hidden="true">
          <strong>{name}</strong>
          <span>{cliTypeLabel(bot.cliType)}</span>
          {unread && line.tone !== "new" ? <em>新回复</em> : life.context === undefined ? null : <small>上下文 {life.context}%</small>}
        </span>
        <span className="house-pane-stage" style={stage ? { height: busy ? stage.busy : stage.idle } : undefined}>
          <span className="house-pane-scene" style={{ width: across / frame.dpr, height: down / frame.dpr }}>
            <RoomCanvas
              state={state}
              place={place}
              frame={frame}
              palette={palette}
              theatre={theatre}
              still={still}
              style={travels ? { viewTransitionName: "house-stage" } as CSSProperties : undefined}
              onDraw={follow}
            />
            {bubble}
          </span>
        </span>
        <span className="house-pane-foot" aria-hidden="true">
          <LineText line={speaker && line.subject === speaker.remark ? { ...line, subject: "" } : line} />
        </span>
      </button>
    </li>
  );
});

/** Aliases of those who need the space of somebody at work. */
function useWide(residents: readonly Resident[]) {
  const working = JSON.stringify(residents.filter(({ busy }) => busy).map(({ bot }) => bot.alias));
  const [kept, setKept] = useState<readonly string[]>([]);
  useEffect(() => {
    const now = JSON.parse(working) as string[];
    setKept((last) => [...new Set([...last, ...now])]);
    const timer = window.setTimeout(() => setKept(now), LINGER_MS);
    return () => window.clearTimeout(timer);
  }, [working]);
  return useMemo(() => new Set([...kept, ...JSON.parse(working) as string[]]), [kept, working]);
}

export function Wall({ residents, visible, palette, still, theatre, lastAlias, loading, error, mark, links, onOpen }: {
  residents: readonly Resident[];
  visible: boolean;
  palette: Palette;
  still: boolean;
  theatre: Theatre;
  /** The agent that was open last: this is the pane that one comes out of. */
  lastAlias: string;
  loading: boolean;
  error: string;
  /** In front of and behind what the head tells. */
  mark: ReactNode;
  links: ReactNode;
  onOpen: (alias: string, pane: Element | null) => void;
}) {
  const view = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [query, setQuery] = useState("");
  const [pointed, setPointed] = useState("");
  const [noticed, setNoticed] = useState("");
  const [entered, setEntered] = useState("");
  const dpr = useDevicePixelRatio();

  useLayoutEffect(() => {
    const element = view.current;
    if (!element) return;
    const measure = () => {
      const { clientWidth: width, clientHeight: height } = element;
      if (width > 0 && height > 0) setSize((last) => last.width === width && last.height === height ? last : { width, height });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const wide = useWide(residents);
  const count = residents.length;
  const busy = residents.flatMap(({ bot }, place) => wide.has(bot.alias) ? [place] : []).join();
  const wall = useMemo(
    () => size.width > 0 && count > 0 ? layOut({ ...size, count, busy: busy ? busy.split(",").map(Number) : [] }) : null,
    [busy, count, size],
  );
  const { width = 1, unit = 1 } = wall?.frame ?? {};
  const frame = useMemo<Frame>(() => ({ width, unit, dpr }), [dpr, unit, width]);

  const needle = query.trim().toLowerCase();
  const fits = useCallback(({ bot, name }: Resident) => !needle || `${name}\n${bot.alias}\n${bot.workingDir}`.toLowerCase().includes(needle), [needle]);
  const found = needle ? residents.find(fits) : undefined;
  const current = residents.find(({ bot }) => bot.alias === pointed) ?? found;

  useEffect(() => {
    setNoticed("");
    if (!pointed) return;
    const timer = window.setTimeout(() => setNoticed(pointed), NOTICED_MS);
    return () => window.clearTimeout(timer);
  }, [pointed]);

  // Typing anywhere looks for an agent. With a keyboard the field has the focus from the start,
  // because an input method for Chinese only catches the first letter in a field.
  useEffect(() => {
    if (!visible) {
      setQuery("");
      setPointed("");
      setEntered("");
      return;
    }
    if (!window.matchMedia("(pointer: coarse)").matches) input.current?.focus({ preventScroll: true });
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
  }, [visible]);

  const paneOf = useCallback((alias: string) => view.current?.querySelector<HTMLButtonElement>(`[data-alias="${CSS.escape(alias)}"]`) ?? null, []);
  const open = useCallback((alias: string) => {
    setEntered(alias);
    onOpen(alias, paneOf(alias));
  }, [onOpen, paneOf]);

  const onKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    const index = residents.findIndex(({ bot }) => bot.alias === (document.activeElement as HTMLElement | null)?.dataset.alias);
    const across = wall?.across ?? 1;
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -across, ArrowDown: across }[event.key];
    if (index < 0 || !step) return;
    event.preventDefault();
    const next = residents[index + step];
    if (next) paneOf(next.bot.alias)?.focus();
    else if (event.key === "ArrowUp") input.current?.focus();
  };

  const firstTab = residents.some(({ bot }) => bot.alias === pointed) ? pointed : (found ?? residents[0])?.bot.alias;
  const doing = summary(residents);
  return (
    <main className="house-front" hidden={!visible}>
      <header className="house-head">
        {mark}
        <p className="house-sum">
          {doing.length > 0 ? doing.map((item) => <span key={item.tone} data-tone={item.tone}><b>{item.count}</b> {item.text}</span>) : count > 0 ? <span>{count} 个智能体</span> : null}
        </p>
        <p className="house-where">
          {current ? (
            <>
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
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === "Enter" && found) open(found.bot.alias);
            if (event.key === "Escape") setQuery("");
            if (event.key === "ArrowDown") {
              event.preventDefault();
              view.current?.querySelector<HTMLButtonElement>(".house-pane[tabindex='0']")?.focus();
            }
          }}
        />
        {links}
      </header>
      <div ref={view} className="house-view" onPointerLeave={() => setPointed("")}>
        {wall ? (
          <ul
            className="house-wall"
            style={{ maxWidth: wall.most, gridTemplateColumns: wall.columns, gridTemplateRows: wall.rows || undefined }}
            data-phone={wall.stage ? "" : undefined}
            onKeyDown={onKeyDown}
          >
            {residents.map((resident) => {
              const { alias } = resident.bot;
              return (
                <Pane
                  key={alias}
                  resident={resident}
                  frame={frame}
                  stage={wall.stage}
                  palette={palette}
                  theatre={theatre}
                  still={still}
                  noticed={noticed === alias}
                  faded={!fits(resident)}
                  travels={visible && (entered || lastAlias) === alias}
                  tabbable={alias === firstTab}
                  onOpen={open}
                  onPoint={setPointed}
                />
              );
            })}
          </ul>
        ) : null}
        {count === 0 || (needle && !found) ? (
          <p className="house-note" role="status">
            {error ? `读取智能体失败：${error}` : loading ? "正在加载…" : needle ? `没有名字里带“${query.trim()}”的智能体` : "还没有智能体。请先在经典界面里新建一个。"}
          </p>
        ) : null}
      </div>
    </main>
  );
}
