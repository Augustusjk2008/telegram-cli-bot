import {
  memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode,
} from "react";
import { cliTypeLabel } from "../utils/cliType";
import { formatSeconds } from "./turns";
import { Carvings } from "./art/press";
import { drawRiver, drawScenery, type Shimmer } from "./art/scenery";
import { OUTDOORS, type HouseScheme } from "./art/schemes";
import { useDevicePixelRatio } from "./environment";
import { buildHouse, EAVE, OVERHANG, type House } from "./stage/layout";
import { frameSize, RoomCanvas, type Frame } from "./stage/RoomCanvas";
import { ASLEEP, type Moving, type Theatre } from "./stage/theatre";
import { LineText, useRemark } from "./Captions";
import { atWork, deedLine, helperLine, houseTitle, lineText, roomLine, type Resident } from "./words";

/** Colour of lamplight on the water. */
const LAMPLIGHT: Record<HouseScheme, string> = { night: "#f0b860", day: "#efb46a" };
/** Somebody at rest looks up when the pointer stays with them for a moment. */
const NOTICED_MS = 260;

function Scenery({ house, scheme, dpr, portrait }: { house: House; scheme: HouseScheme; dpr: number; portrait: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const across = Math.round(house.width * house.unit * dpr);
  const down = Math.round(house.height * house.unit * dpr);
  useLayoutEffect(() => {
    const c = canvas.current?.getContext("2d");
    if (!c) return;
    const pixel = house.unit * dpr;
    c.setTransform(pixel, 0, 0, pixel, 0, 0);
    drawScenery(c, house, OUTDOORS[scheme], 1 / pixel, portrait);
  }, [dpr, house, portrait, scheme]);
  return <canvas ref={canvas} className="house-scenery" width={across} height={down} aria-hidden="true" style={{ width: across / dpr, height: down / dpr }} />;
}

/** The river carries the light of the working rooms. */
function River({ house, residents, scheme, dpr, theatre, still }: {
  house: House;
  residents: readonly Resident[];
  scheme: HouseScheme;
  dpr: number;
  theatre: Theatre;
  still: boolean;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const glows = useRef(new Map<string, number>());
  const time = useRef(0);
  const pixel = house.unit * dpr;
  const depth = house.height - house.water;
  const lamps = useRef(residents);
  lamps.current = residents;
  const lit = residents.map(({ busy }) => busy ? 1 : 0).join("");

  const paint = useCallback(() => {
    const c = canvas.current?.getContext("2d");
    if (!c) return;
    const shimmers = lamps.current.flatMap<Shimmer>(({ bot, home }, index) => {
      const glow = glows.current.get(bot.alias) ?? 0;
      return glow > 0.02
        ? [{ x: house.rooms[index].x + house.roomWidth / 2, width: house.roomWidth, glow, color: LAMPLIGHT[scheme], tint: home.look.dye }]
        : [];
    });
    c.setTransform(pixel, 0, 0, pixel, 0, 0);
    drawRiver(c, house.width, depth, OUTDOORS[scheme], 1 / pixel, shimmers, time.current);
  }, [depth, house, pixel, scheme]);

  const flow = useCallback<Moving>((dt) => {
    time.current += dt;
    let moving = false;
    for (const { bot, busy } of lamps.current) {
      const glow = glows.current.get(bot.alias) ?? 0;
      const next = glow + ((busy ? 1 : 0) - glow) * Math.min(1, dt * 3);
      glows.current.set(bot.alias, next < 0.01 ? 0 : next);
      moving ||= busy || glow > 0;
    }
    if (moving) paint();
    return moving ? 170 : ASLEEP * 8;
  }, [paint]);

  useLayoutEffect(() => {
    if (still) for (const { bot, busy } of lamps.current) glows.current.set(bot.alias, busy ? 1 : 0);
    paint();
  }, [lit, paint, still]);
  useEffect(() => still ? undefined : theatre.add(flow), [flow, still, theatre]);
  useEffect(() => theatre.wake(flow), [flow, lit, theatre]);

  const across = Math.round(house.width * pixel);
  const down = Math.round(depth * pixel);
  return (
    <canvas
      ref={canvas}
      className="house-river"
      width={across}
      height={down}
      aria-hidden="true"
      style={{ top: Math.round(house.water * pixel) / dpr, width: across / dpr, height: down / dpr }}
    />
  );
}

const Cell = memo(function Cell({ resident, frame, left, top, plate, scheme, carvings, theatre, still, noticed, faded, travels, tabbable, onOpen, onPoint }: {
  resident: Resident;
  frame: Frame;
  left: number;
  top: number;
  plate: number;
  scheme: HouseScheme;
  carvings: Carvings;
  theatre: Theatre;
  still: boolean;
  noticed: boolean;
  /** Does not fit the name that is being looked for. */
  faded: boolean;
  /** This is the room that is entered or left. */
  travels: boolean;
  tabbable: boolean;
  onOpen: (alias: string) => void;
  onPoint: (alias: string) => void;
}) {
  const { bot, name, home, busy, unread, life } = resident;
  const line = roomLine(resident);
  const helpers = atWork(life.helpers).length;
  // The picture shows how many are at work; the rest is said to those who cannot see it.
  const notes = [life.chats.length > 1 ? `${life.chats.length} 个会话` : "", helpers > 0 ? `带 ${helpers} 个帮手` : ""];
  const state = useMemo(() => noticed && !busy ? { ...life.state, attention: true } : life.state, [busy, life.state, noticed]);
  const speaker = life.chats.find(({ remark }) => remark);
  const { follow, bubble } = useRemark({ remark: speaker?.remark ?? "", speaker: speaker?.id ?? "", frame, most: 190, lines: 2 });
  return (
    <li style={{ left, top, width: frameSize(frame).across / frame.dpr }}>
      <button
        type="button"
        className="house-room-front"
        data-alias={bot.alias}
        data-lit={busy || undefined}
        data-faded={faded || undefined}
        tabIndex={tabbable ? 0 : -1}
        aria-label={[name, lineText(line), ...notes, unread && line.tone !== "new" ? "有新回复" : ""].filter(Boolean).join("，")}
        onClick={() => onOpen(bot.alias)}
        onFocus={() => onPoint(bot.alias)}
        onPointerEnter={() => onPoint(bot.alias)}
      >
        <RoomCanvas
          name={bot.alias}
          home={home}
          state={state}
          frame={frame}
          scheme={scheme}
          carvings={carvings}
          theatre={theatre}
          still={still}
          style={travels ? { viewTransitionName: "house-stage" } as CSSProperties : undefined}
          onDraw={follow}
        />
        {bubble}
        <span className="house-plate" aria-hidden="true" style={{ height: plate, fontSize: Math.max(13, Math.min(16, plate * 0.4)) }}>
          <strong>{name}</strong>
          <LineText line={speaker && line.subject === speaker.remark ? { ...line, verb: "说话", subject: "" } : line} />
          {unread ? <i className="house-seal">新</i> : null}
        </span>
      </button>
    </li>
  );
});

/** Heights in the inscription, in CSS pixels: the title with the line below it, and every line of the list. */
const TITLE = 70;
const LINE = 20;

/** The inscription in the sky, as on a painting: whom one is looking at, or how the whole house is doing. */
function Inscription({ resident, residents, style }: {
  resident: Resident | undefined;
  residents: readonly Resident[];
  style: CSSProperties & { maxHeight: number };
}) {
  if (!resident) {
    const busy = residents.filter((item) => item.busy).length;
    const unread = residents.filter((item) => item.unread).length;
    if (residents.length === 0) return null;
    return (
      <div className="house-inscription" style={style}>
        <h2>{houseTitle(busy)}</h2>
        <p>{residents.length} 个智能体{unread > 0 ? `，${unread} 个有新回复` : ""}</p>
      </div>
    );
  }
  const { bot, name, life } = resident;
  const path = bot.remoteWorkspace?.root || bot.workingDir;
  const now = Date.now();
  const chats = life.vague ? [] : life.chats;
  const helpers = atWork(life.helpers);
  const space = Math.max(1, Math.floor((style.maxHeight - TITLE) / LINE) - Math.max(1, chats.length));
  // What does not fit is counted instead of being cut through.
  const shown = helpers.length > space ? helpers.slice(0, space - 1) : helpers;
  return (
    <div className="house-inscription" style={style}>
      <h2>{name}</h2>
      <p>
        {name !== bot.alias ? <span>{bot.alias}</span> : null}
        <span>{cliTypeLabel(bot.cliType)}</span>
        <span className="house-path" title={path}><bdi>{path}</bdi></span>
      </p>
      <ul>
        {chats.length === 0 ? <li><LineText line={roomLine(resident)} /></li> : null}
        {chats.map((chat) => (
          <li key={chat.id}>
            {chat.id !== "main" && chat.title ? <em>{chat.title}</em> : null}
            <LineText line={deedLine(chat)} />
            {chat.since > 0 ? <span>{formatSeconds((now - chat.since) / 1000)}</span> : null}
          </li>
        ))}
        {shown.map((helper) => (
          <li key={helper.key}>
            <em>{helper.name}</em>
            <span>{helper.tier}</span>
            <LineText line={helperLine(helper)} />
          </li>
        ))}
        {helpers.length > shown.length ? <li>{shown.length > 0 ? "还有 " : ""}{helpers.length - shown.length} 个帮手</li> : null}
      </ul>
    </div>
  );
}

/** Free sky to the right of the roof, or above it where the house takes the whole width; in CSS pixels. */
function inscriptionPlace(house: House, portrait: boolean, head: number): CSSProperties & { maxHeight: number } {
  const [top, next] = house.storeys;
  const { unit } = house;
  if (portrait) return { left: 108, right: 14, top: 14, maxHeight: 72 };
  const beside = (house.width - top.x - top.width - OVERHANG) * unit;
  const floor = next && next.x < top.x - 40 ? next.y - EAVE - 26 : top.y + house.roomHeight * 0.5;
  if (beside > 250) return { width: Math.min(420, beside - 52), right: 30, top: head + 10, maxHeight: Math.max(96, floor * unit - head - 34) };
  return { width: Math.min(460, house.width * unit * 0.38), right: 30, top: head + 10, maxHeight: Math.max(60, (top.y - EAVE - 44) * unit - head) };
}

/** The room above, below or beside the one that has the focus. */
function neighbour(house: House, index: number, key: string) {
  const here = house.rooms[index];
  const sameStorey = house.rooms.map((room, at) => ({ ...room, at })).sort((left, right) => left.x - right.x);
  if (key === "ArrowLeft" || key === "ArrowRight") {
    const row = sameStorey.filter(({ storey }) => storey === here.storey);
    return row[row.findIndex(({ at }) => at === index) + (key === "ArrowRight" ? 1 : -1)]?.at;
  }
  const storey = here.storey + (key === "ArrowDown" ? 1 : -1);
  return sameStorey.filter((room) => room.storey === storey)
    .sort((left, right) => Math.abs(left.x - here.x) - Math.abs(right.x - here.x))[0]?.at;
}

export function Facade({ residents, visible, portrait, scheme, still, theatre, lastAlias, loading, error, actions, onOpen }: {
  residents: readonly Resident[];
  visible: boolean;
  portrait: boolean;
  scheme: HouseScheme;
  still: boolean;
  theatre: Theatre;
  /** The room that was open last: it is the one that one comes out of. */
  lastAlias: string;
  loading: boolean;
  error: string;
  actions: ReactNode;
  onOpen: (alias: string, room: Element | null) => void;
}) {
  const view = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0, head: 0 });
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
      const head = portrait ? 0 : element.previousElementSibling?.clientHeight ?? 0;
      if (width > 0 && height > 0) setSize((last) => last.width === width && last.height === height && last.head === head ? last : { width, height, head });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [portrait]);

  const count = residents.length;
  const house = useMemo(
    () => size.width > 0 && count > 0 ? buildHouse({ width: size.width, height: size.height, count, portrait, dpr }) : null,
    [count, dpr, portrait, size.height, size.width],
  );
  const pixel = (house?.unit ?? 1) * dpr;
  // Carved for one size and one light; the old ones are thrown away with it.
  const carvings = useMemo(() => new Carvings(pixel), [pixel, scheme]);
  const frame = useMemo<Frame>(() => ({ width: house?.roomWidth ?? 1, crop: 0, unit: house?.unit ?? 1, dpr }), [dpr, house]);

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

  // Typing anywhere in front of the house looks for an agent. With a keyboard the field has the focus
  // from the start, because an input method for Chinese only catches the first letter in a field.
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

  const roomOf = useCallback((alias: string) => view.current?.querySelector<HTMLButtonElement>(`[data-alias="${CSS.escape(alias)}"]`) ?? null, []);
  const open = useCallback((alias: string) => {
    setEntered(alias);
    onOpen(alias, roomOf(alias)?.querySelector("canvas") ?? null);
  }, [onOpen, roomOf]);

  const onKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    const index = residents.findIndex(({ bot }) => bot.alias === (document.activeElement as HTMLElement | null)?.dataset.alias);
    if (!house || index < 0 || !/^Arrow/.test(event.key)) return;
    event.preventDefault();
    const next = neighbour(house, index, event.key);
    if (next !== undefined) roomOf(residents[next].bot.alias)?.focus();
    else if (event.key === "ArrowUp") input.current?.focus();
  };

  const place = (value: number) => Math.round(value * pixel) / dpr;
  const firstTab = residents.some(({ bot }) => bot.alias === pointed) ? pointed : (found ?? residents[0])?.bot.alias;
  return (
    <main className="house-front" hidden={!visible} data-portrait={portrait || undefined}>
      <header className="house-head">
        {actions}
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
              view.current?.querySelector<HTMLButtonElement>(".house-room-front[tabindex='0']")?.focus();
            }
          }}
        />
      </header>
      <div ref={view} className="house-view">
        {house ? (
          <div
            className="house-world"
            style={{ width: place(house.width), height: place(house.height) }}
            onPointerLeave={() => setPointed("")}
          >
            <Scenery house={house} scheme={scheme} dpr={dpr} portrait={portrait} />
            <River house={house} residents={residents} scheme={scheme} dpr={dpr} theatre={theatre} still={still} />
            <Inscription resident={current} residents={residents} style={inscriptionPlace(house, portrait, size.head)} />
            <ul onKeyDown={onKeyDown}>
              {residents.map((resident, index) => (
                <Cell
                  key={resident.bot.alias}
                  resident={resident}
                  frame={frame}
                  left={place(house.rooms[index].x)}
                  top={place(house.rooms[index].y)}
                  plate={place(house.plate)}
                  scheme={scheme}
                  carvings={carvings}
                  theatre={theatre}
                  still={still}
                  noticed={noticed === resident.bot.alias}
                  faded={!fits(resident)}
                  travels={visible && (entered || lastAlias) === resident.bot.alias}
                  tabbable={resident.bot.alias === firstTab}
                  onOpen={open}
                  onPoint={setPointed}
                />
              ))}
            </ul>
          </div>
        ) : null}
        {count === 0 || (needle && !found) ? (
          <p className="house-note" role="status">
            {error ? `读取智能体失败：${error}` : loading ? "正在开门…" : needle ? `没有名字里带“${query.trim()}”的智能体` : "还没有智能体。请先在经典界面里新建一个。"}
          </p>
        ) : null}
      </div>
    </main>
  );
}
