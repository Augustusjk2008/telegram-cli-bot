import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { BrowserTabStatus } from "../app/BrowserTabStatus";
import { NotificationCenter } from "../app/NotificationCenter";
import { AppLogo } from "../components/AppLogo";
import { ChatMarkdownMessage, preloadChatMarkdown } from "../components/ChatMarkdownMessage";
import type { WebBotClient } from "../services/webBotClient";
import { PersistentTerminalProvider } from "../terminal/PersistentTerminalProvider";
import { AppearanceProvider, useAppearance } from "../theme/AppearanceProvider";
import { ThemeIllustrationLayer } from "../theme/ThemeIllustrationLayer";
import { hasCapability, isGuest } from "../utils/capabilities";
import { SignIn } from "./Bay";
import { useDivider } from "./Divider";
import { Door } from "./Door";
import { useDevicePixelRatio, usePageSize, usePortrait, useReducedMotion, type PageSize } from "./environment";
import { Rail } from "./Rail";
import { useResidents } from "./residents";
import { Room, type Unsaved } from "./Room";
import { classicUrl, dropRoom, leaveRoom, openRoom, useRoomAlias } from "./route";
import type { Part, Setting } from "./sheet/orders";
import { SheetProvider } from "./SheetView";
import { paletteOf, paneVariables } from "./stage/palette";
import { useHouseSession, type HouseSession } from "./useHouseSession";
import { Wall } from "./Wall";
import type { Resident } from "./words";
import "../styles/tokens.css";
import "../styles/global.css";
import "../styles/orbit.css";
import "../styles/mobile-shell.css";
import "../styles/workbench.css";
import "./house.css";
import "./room.css";
import "./door.css";

const PAGE_NAME = "光标";

/** Opened agents kept alive, so drafts, open files and scroll positions survive a change between them. */
const MOST_ROOMS = 3;

/** The latest ones stay, and with them everyone with something that would be lost. */
export function keepRooms(rooms: readonly string[], alias: string, unsaved: readonly string[]) {
  const all = [...rooms.filter((item) => item !== alias), alias];
  return all.filter((item, index) => index >= all.length - MOST_ROOMS || unsaved.includes(item));
}

/** What would be lost with the page, in words; empty if nothing would. */
export function lossOf({ message, file }: Record<Unsaved, readonly string[]>) {
  return [message.length ? "还没发出的消息" : "", file.length ? "文件里还没保存的修改" : ""].filter(Boolean).join("和");
}

/** The page wears the theme that the account has chosen, like the classic interface. */
function useAccountAppearance({ client, idleClient, session, accountKey, restoring }: HouseSession) {
  const { appearance, bindSession, previewLastAccountAppearance } = useAppearance();
  const guest = isGuest(session);
  useLayoutEffect(() => {
    if (restoring) previewLastAccountAppearance();
    else bindSession(client && accountKey
      ? { key: accountKey, client, canManage: !guest }
      : { key: "login", client: idleClient, canManage: false, previewOnly: true });
  }, [accountKey, bindSession, client, guest, idleClient, previewLastAccountAppearance, restoring]);
  return appearance;
}

function useOpenRooms(residents: readonly Resident[]) {
  const alias = useRoomAlias();
  const current = residents.find(({ bot }) => bot.alias === alias);
  const [lastAlias, setLastAlias] = useState("");
  const [rooms, setRooms] = useState<string[]>([]);
  const [unsaved, setUnsaved] = useState<Record<Unsaved, readonly string[]>>({ message: [], file: [] });
  const recordUnsaved = useCallback((room: string, what: Unsaved, there: boolean) => {
    setUnsaved((last) => last[what].includes(room) === there ? last : { ...last, [what]: there ? [...last[what], room] : last[what].filter((item) => item !== room) });
  }, []);
  if (current && lastAlias !== alias) {
    setLastAlias(alias);
    setRooms(keepRooms(rooms, alias, [...unsaved.message, ...unsaved.file]));
  }
  return { alias, current, rooms, unsaved, recordUnsaved };
}

/** At the latest so long after the wall has come. */
const SOON_MS = 1_200;
/**
 * The first answer that is read stands there in its form at once. Its code comes as soon as the browser
 * has nothing else to do, or somebody points at an agent. That is not enough: whatever is loaded late is
 * first shown without its form, even if it has long arrived. So one is written where nobody sees it.
 */
const FirstAnswer = memo(function FirstAnswer({ due, at }: { due: boolean; at: string }) {
  const [wanted, setWanted] = useState(false);
  const now = wanted || Boolean(at);
  useEffect(() => {
    if (now) return preloadChatMarkdown();
    const want = () => setWanted(true);
    const point = ({ target }: PointerEvent) => { if ((target as Element).closest?.("[data-alias]")) want(); };
    document.addEventListener("pointerover", point, { passive: true });
    const idle = due && typeof window.requestIdleCallback === "function" ? window.requestIdleCallback(want, { timeout: SOON_MS }) : 0;
    const timer = due && !idle ? window.setTimeout(want, SOON_MS) : 0;
    return () => {
      document.removeEventListener("pointerover", point);
      if (idle) window.cancelIdleCallback(idle);
      window.clearTimeout(timer);
    };
  }, [due, now]);
  return now ? <div hidden><ChatMarkdownMessage content="…" /></div> : null;
});

function House({ house, client, themeId, size, onWall }: {
  house: HouseSession;
  client: WebBotClient;
  themeId: string;
  size: PageSize;
  /** The page is as high as the wall needs it to be; so much of that is the board. */
  onWall: (high: number, board: number) => void;
}) {
  const session = house.session!;
  const { accountKey, enterRoom, recordCompletion } = house;
  const { list, residents, reports } = useResidents(house, client);
  const { alias, current, rooms, unsaved, recordUnsaved } = useOpenRooms(residents);
  const portrait = usePortrait();
  const { share, dragged, divider } = useDivider(size.w);
  const guest = isGuest(session);
  const loss = lossOf(unsaved);
  const mayLeave = () => !loss || window.confirm(`${loss}会丢失，仍要继续吗？`);
  const logout = () => { if (mayLeave()) house.logout(); };
  // Nothing is ended there: somebody may have signed in again in another tab.
  const signIn = () => { if (mayLeave()) house.leave(); };

  const openAlias = current?.bot.alias ?? "";
  // Whoever is opened from the wall comes a little later than somebody from the list.
  const [way, setWay] = useState({ alias: openAlias, arrives: false });
  if (way.alias !== openAlias) setWay({ alias: openAlias, arrives: !way.alias });
  useEffect(() => {
    enterRoom(openAlias);
    // The host keeps the last opened agent of an account; the classic interface starts there.
    if (openAlias && !guest) void client.setCurrentBot?.(openAlias).catch(() => undefined);
  }, [client, enterRoom, guest, openAlias]);

  // A link to an agent that is gone, or that this account cannot see, leads back to the wall.
  const unknown = Boolean(alias) && Boolean(house.bots) && !current;
  useEffect(() => { if (unknown) dropRoom(); }, [unknown]);

  const back = useMemo(() => (
    <button type="button" className="house-back" onClick={leaveRoom}>
      <svg viewBox="0 0 18 14" width="18" height="14" aria-hidden="true"><path d="M.75.75H17.25V13.25H.75ZM10 .75V13.25M10 7H17.25" /></svg>
      <span className={portrait ? "sr-only" : undefined}>全部</span>
    </button>
  ), [portrait]);

  return (
    <PersistentTerminalProvider client={client}>
      <SignIn.Provider value={signIn}>
        <div className="house-ink" aria-hidden="true" />
        <FirstAnswer due={Boolean(house.bots)} at={openAlias} />
        <Wall
          residents={residents}
          size={size}
          opened={openAlias}
          loading={!house.bots}
          error={house.botsError}
          mayCreate={hasCapability(session, "manage_bots") || hasCapability(session, "admin_ops")}
          onPlan={onWall}
          onOpen={openRoom}
          mark={<h1 className="house-mark"><AppLogo size={20} decorative />{PAGE_NAME}</h1>}
          links={(
            <nav aria-label="页面">
              <a className="house-link" href={classicUrl()}>经典界面</a>
              <button type="button" className="house-link" data-account onClick={logout}>退出 {session.username}</button>
            </nav>
          )}
        />
        <div className="house-inside" hidden={!current} data-portrait={portrait || undefined} data-arrives={way.arrives || undefined}>
          {portrait || !current ? null : <Rail residents={residents} current={openAlias} high={size.h} back={back} onOpen={openRoom} />}
          {residents.filter(({ bot }) => rooms.includes(bot.alias)).map((resident) => (
            <Room
              key={resident.bot.alias}
              client={client}
              session={session}
              accountKey={accountKey}
              resident={resident}
              reports={reports}
              themeId={themeId}
              size={size}
              share={share}
              dragged={dragged}
              active={resident.bot.alias === openAlias}
              portrait={portrait}
              bar={portrait ? back : null}
              onResult={recordCompletion}
              onUnsaved={recordUnsaved}
            />
          ))}
          {portrait ? null : divider}
        </div>
      </SignIn.Provider>
      <NotificationCenter
        client={client}
        enabled
        currentBotAlias={openAlias || null}
        visibleChatBotAlias={openAlias || null}
        onUnreadBot={(bot, completedAt) => recordCompletion(bot, completedAt, true)}
        onReadBot={(bot, completedAt) => recordCompletion(bot, completedAt, false)}
        onChatRead={house.applyRemoteReads}
      />
      <BrowserTabStatus
        client={client}
        page={current ? { title: current.name, botAlias: openAlias } : { title: PAGE_NAME }}
        bots={list}
        unreadBots={house.unread as string[]}
      />
    </PersistentTerminalProvider>
  );
}

/** So much of the sheet lies above a wall that can be scrolled: room for two more on the board, see below. */
const SPARE = 480;
type Scroll = {
  open: boolean; w: number; view: number; high: number; board: number;
  /** How far the wall is scrolled, also while an agent is open. */
  left: number;
  top: number;
  lift: number;
  /** What is seen has stayed although the lanes have moved, or it could not. */
  held: boolean;
  jumps: boolean;
  /** The window has just got another width: so much of the wall was above it. How high the wall is there comes next. */
  share?: number;
};
const START: Scroll = { open: false, w: 0, view: 0, high: 0, board: 0, left: 0, top: 0, lift: 0, held: false, jumps: false };

export function scrollOn(last: Scroll, next: Pick<Scroll, "open" | "w" | "view" | "high" | "board">, at: number): Scroll {
  const { open, high, board } = next;
  const most = Math.max(0, high - next.view);
  const spare = most > 0 ? SPARE : 0;
  // As long as the page has not changed yet, the wall is where it was.
  const seen = last.open ? last.left : at;
  const placed = (left: number, share?: number): Scroll => ({ ...next, left, top: spare, lift: spare + (open ? left : 0), held: false, jumps: false, share });
  if (next.w !== last.w) return placed(seen, Math.min(1, seen / Math.max(1, last.high - last.view)));
  // The lanes stand in other rows now, so nobody is where they were; but about the same ones are in sight.
  if (last.share !== undefined) return placed(Math.round(last.share * most));
  if (next.view !== last.view || (!last.high && high)) return placed(seen);
  // The board pushes the lanes down. Where its edge is out of sight nobody would know why.
  const by = seen > last.board ? board - last.board : 0;
  const left = open ? seen + by : Math.min(seen + by, most);
  if (open) return { ...next, left, top: last.top, lift: last.open ? last.lift : last.top + seen, held: false, jumps: false };
  const lift = last.lift - (last.open ? left : by);
  // What is left over is not carried along for ever, and more than there is cannot be taken.
  const jumps = lift < 0 || lift > 2 * SPARE;
  const top = jumps ? spare : lift;
  return { ...next, left, top, lift: top, held: by !== 0 && !last.open, jumps };
}

/**
 * An opened agent has a page of its own, as high as the window, and on the way back the wall is where
 * it was left. Whoever looks at lanes further down keeps them where they are, too, if the board above
 * them becomes higher or lower. The picture and the page never change at the very same moment, so
 * everything that is seen stays in its place in the window meanwhile: the sheet begins `lift` pixels
 * above the page, and the wall `top` pixels further down on it.
 */
function useWallScroll(open: boolean, { w, h: view }: PageSize, { high, board }: { high: number; board: number }) {
  const [last, setLast] = useState(START);
  /** Where the page was scrolled to before the window has got another size: a higher one may already have pushed it up. */
  const place = useRef(0);
  let now = last;
  if (last.open !== open || last.w !== w || last.view !== view || last.high !== high || last.board !== board) {
    // Safari goes beyond the top for a moment.
    setLast(now = scrollOn(last, { open, w, view, high, board }, Math.max(0, last.w === w ? window.scrollY : place.current)));
  }
  useLayoutEffect(() => {
    const { documentElement: root } = document;
    root.toggleAttribute("data-held", now.held);
    const scroll = now.open ? 0 : now.left;
    if (window.scrollY !== scroll) window.scrollTo(0, scroll);
    place.current = scroll;
    if (!now.held) return;
    // With this the browser has seen the lanes at their new places, and they do not glide there.
    void root.offsetHeight;
    root.removeAttribute("data-held");
  }, [now]);
  useEffect(() => {
    if (!now.jumps && now.share === undefined) return;
    const timer = window.setTimeout(() => setLast((state) => state === now ? { ...state, held: false, jumps: false, share: undefined, ...(state.open ? {} : { left: window.scrollY }) } : state), 0);
    return () => window.clearTimeout(timer);
  }, [now]);
  useLayoutEffect(() => {
    const onScroll = () => { place.current = window.scrollY; };
    window.addEventListener("scroll", onScroll, { passive: true });
    // The browser remembers a place, too, and would move the page once more on the way back.
    const before = window.history.scrollRestoration;
    window.history.scrollRestoration = "manual";
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.history.scrollRestoration = before;
    };
  }, []);
  return now;
}

function Page({ createClient }: { createClient: () => WebBotClient }) {
  const house = useHouseSession(createClient);
  const still = useReducedMotion();
  const appearance = useAccountAppearance(house);
  const palette = useMemo(() => paletteOf(appearance), [appearance]);
  const measure = useRef<HTMLDivElement>(null);
  const size = usePageSize(measure);
  const dpr = useDevicePixelRatio();
  const [wall, setWall] = useState({ high: 0, board: 0 });
  const onWall = useCallback((high: number, board: number) => setWall({ high, board }), []);
  const { w, h: view } = size;
  const open = Boolean(useRoomAlias()) && Boolean(house.session);
  const h = house.session && !open ? Math.max(view, wall.high) : view;
  const { lift, top, jumps } = useWallScroll(open, size, wall);
  const setting = useMemo<Setting & Pick<Part, "dragged">>(() => ({ w, h, view, dpr, palette, still, lift, dragged: jumps }), [dpr, h, jumps, lift, palette, still, view, w]);
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.ui = "house";
    root.dataset.paper = palette.light ? "light" : "dark";
    for (const [name, value] of Object.entries(paneVariables(palette))) root.style.setProperty(name, value);
  }, [palette]);
  return (
    <div className="house-page" style={{ "--house-high": `${h + lift}px`, marginTop: -lift } as CSSProperties}>
      <div ref={measure} className="house-measure" aria-hidden="true" />
      <div className="orbit-canvas house-canvas" aria-hidden="true"><ThemeIllustrationLayer surface="workbench" /><i className="house-paper" /></div>
      <SheetProvider setting={setting}>
        <div style={{ position: "absolute", inset: `${top}px 0 0` }}>
          {house.client && house.session ? (
            <House key={house.accountKey} house={house} client={house.client} themeId={appearance.themeId} size={size} onWall={onWall} />
          ) : (
            <main className="house-door" aria-busy={house.restoring || undefined}>
              {house.restoring ? null : <Door house={house} size={size} />}
            </main>
          )}
        </div>
      </SheetProvider>
    </div>
  );
}

/** An experimental interface: every agent on one sheet of time, with the girl of its CLI doing what it really does. */
export function HouseApp({ createClient }: { createClient: () => WebBotClient }) {
  return <AppearanceProvider><Page createClient={createClient} /></AppearanceProvider>;
}
