import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { BrowserTabStatus } from "../app/BrowserTabStatus";
import { isBotBusy } from "../app/botActivity";
import { NotificationCenter } from "../app/NotificationCenter";
import { AppLogo } from "../components/AppLogo";
import type { WebBotClient } from "../services/webBotClient";
import { PersistentTerminalProvider } from "../terminal/PersistentTerminalProvider";
import { APP_NAME } from "../theme";
import { applyResolvedAppearance } from "../theme/appearanceRuntime";
import { botDisplayName } from "../utils/botDisplayName";
import { isGuest } from "../utils/capabilities";
import { keepSame, Observer, type RoomLife } from "./activity";
import { drawRiver, drawScenery, placeMoon } from "./art/scenery";
import { OUTDOORS, type HouseScheme } from "./art/schemes";
import { Divider } from "./Divider";
import { changeRooms, useDevicePixelRatio, useHouseScheme, usePortrait, useReducedMotion } from "./environment";
import { Facade } from "./Facade";
import { houseAppearance, roomProperties } from "./houseTheme";
import { assignPlaces, householdAt } from "./people";
import { Rail } from "./Rail";
import { Room } from "./Room";
import { classicUrl, leaveRoom, openRoom, useRoomAlias } from "./route";
import { buildHouse } from "./stage/layout";
import type { Household } from "./stage/plan";
import { Theatre } from "./stage/theatre";
import { useActivity } from "./useActivity";
import { useHouseSession, type HouseSession } from "./useHouseSession";
import type { Resident } from "./words";
import "../styles/tokens.css";
import "../styles/global.css";
import "../styles/orbit.css";
import "../styles/mobile-shell.css";
import "./house.css";

/** Rooms kept alive, so drafts, open files and scroll positions survive a change of rooms. */
const MOST_ROOMS = 3;

/** The latest rooms stay, and with them every room that has a file with unsaved changes. */
export function keepRooms(rooms: readonly string[], alias: string, unsaved: readonly string[]) {
  const all = [...rooms.filter((item) => item !== alias), alias];
  return all.filter((item, index) => index >= all.length - MOST_ROOMS || unsaved.includes(item));
}

/** Paints the page, and the classic screens inside the rooms, in one dye. */
function useDyedPage(dye: string, scheme: HouseScheme) {
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.ui = "house";
    root.dataset.houseScheme = scheme;
    applyResolvedAppearance(houseAppearance(dye, scheme));
    for (const [property, value] of Object.entries(roomProperties(dye, scheme))) root.style.setProperty(property, value);
  }, [dye, scheme]);
}

function SchemeButton({ scheme, onToggle }: { scheme: HouseScheme; onToggle: () => void }) {
  return (
    <button type="button" className="house-link" onClick={onToggle} title={scheme === "day" ? "换到夜间" : "换到日间"}>
      {scheme === "day" ? "日" : "夜"}
      <span className="sr-only">间，点按切换</span>
    </button>
  );
}

/** The place where the house stands, before one is let in. */
function Landscape({ scheme }: { scheme: HouseScheme }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const dpr = useDevicePixelRatio();
  const [size, setSize] = useState({ width: window.innerWidth, height: window.innerHeight });
  useEffect(() => {
    const measure = () => setSize({ width: window.innerWidth, height: window.innerHeight });
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);
  const { width, height } = size;
  useLayoutEffect(() => {
    const c = canvas.current?.getContext("2d");
    if (!c) return;
    const house = buildHouse({ width, height, count: 1, portrait: false });
    const pixel = house.unit * dpr;
    const colors = OUTDOORS[scheme];
    c.setTransform(pixel, 0, 0, pixel, 0, 0);
    drawScenery(c, house, colors, 1 / pixel, false, true);
    // Nobody is at home yet: only the moon lies on the water.
    const { x, r } = placeMoon(house, false);
    c.translate(0, house.water);
    drawRiver(c, house.width, house.height - house.water, colors, 1 / pixel, [{ x, width: r * 3, glow: 1, color: colors.moon, tint: colors.moon }], 0);
  }, [dpr, height, scheme, width]);
  return <canvas ref={canvas} className="house-scenery" width={Math.round(width * dpr)} height={Math.round(height * dpr)} aria-hidden="true" style={{ width, height }} />;
}

function Door({ house }: { house: HouseSession }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void house.login({ username, password });
  };
  return (
    <form className="house-letter" onSubmit={submit}>
      <AppLogo size={28} decorative />
      <h1>{APP_NAME}</h1>
      <label>
        用户名
        <input value={username} autoComplete="username" autoFocus onChange={(event) => setUsername(event.target.value)} />
      </label>
      <label>
        密码
        <input type="password" value={password} autoComplete="current-password" onChange={(event) => setPassword(event.target.value)} />
      </label>
      {house.error ? <p role="alert">{house.error}</p> : null}
      <button type="submit" className="house-primary" disabled={house.busy || !username.trim()}>{house.busy ? "正在登录…" : "登录"}</button>
      <p className="house-letter-more">
        <button type="button" className="house-link" disabled={house.busy} onClick={() => void house.loginGuest()}>以访客身份查看</button>
        <a className="house-link" href={classicUrl()}>用注册码注册</a>
      </p>
    </form>
  );
}

/** Everybody who lives here, in the order of their rooms, with what they are doing. */
function useResidents(house: HouseSession, client: WebBotClient) {
  const list = useMemo(() => house.bots ?? [], [house.bots]);
  const { report, reports } = useActivity(client, list);
  const [observer] = useState(() => new Observer());
  const lives = useRef(new Map<string, RoomLife>());
  const homes = useRef(new Map<number, Household>());
  const seen = useRef(new Map<string, Resident>());
  const places = useMemo(() => assignPlaces(list.map(({ alias }) => alias)), [list]);

  const residents = useMemo(() => {
    const now = Date.now();
    const unread = new Set(house.unread);
    return [...list].sort((left, right) => places.get(left.alias)! - places.get(right.alias)!).map((bot): Resident => {
      const { alias } = bot;
      const place = places.get(alias)!;
      const home = homes.current.get(place) ?? householdAt(place);
      homes.current.set(place, home);
      const life = keepSame(lives.current.get(alias), observer.room(bot, report, { now, unread: unread.has(alias) }));
      lives.current.set(alias, life);
      const next: Resident = { bot, name: botDisplayName(bot), home, busy: isBotBusy(bot) || life.chats.length > 0, unread: unread.has(alias), life };
      const last = seen.current.get(alias);
      const same = last && (Object.keys(next) as (keyof Resident)[]).every((key) => last[key] === next[key]);
      if (!same) seen.current.set(alias, next);
      return same ? last : next;
    });
  }, [house.unread, list, observer, places, report]);
  return { list, residents, reports };
}

function useOpenRooms(residents: readonly Resident[]) {
  const alias = useRoomAlias();
  const current = residents.find(({ bot }) => bot.alias === alias);
  const [lastAlias, setLastAlias] = useState("");
  const [rooms, setRooms] = useState<string[]>([]);
  const [unsaved, setUnsaved] = useState<readonly string[]>([]);
  const recordUnsaved = useCallback((room: string, changed: boolean) => {
    setUnsaved((list) => list.includes(room) === changed ? list : changed ? [...list, room] : list.filter((item) => item !== room));
  }, []);
  if (current && lastAlias !== alias) {
    setLastAlias(alias);
    setRooms(keepRooms(rooms, alias, unsaved));
  }
  return { alias, current, lastAlias, rooms, unsaved, recordUnsaved };
}

function useTheatre() {
  const [theatre, setTheatre] = useState<Theatre | null>(null);
  useLayoutEffect(() => {
    const next = new Theatre();
    setTheatre(next);
    return () => next.close();
  }, []);
  return theatre;
}

function House({ house, client, theatre, scheme, onScheme }: {
  house: HouseSession;
  client: WebBotClient;
  theatre: Theatre;
  scheme: HouseScheme;
  onScheme: () => void;
}) {
  const session = house.session!;
  const { accountKey, enterRoom, recordCompletion } = house;
  const { list, residents, reports } = useResidents(house, client);
  const { alias, current, lastAlias, rooms, unsaved, recordUnsaved } = useOpenRooms(residents);
  const portrait = usePortrait();
  const still = useReducedMotion();
  const guest = isGuest(session);
  useDyedPage((current ?? residents.find(({ bot }) => bot.alias === lastAlias) ?? residents[0])?.home.look.dye ?? householdAt(0).look.dye, scheme);

  const open = useCallback((next: string, room?: Element | null) => changeRooms(() => openRoom(next), room), []);
  const leave = useCallback(() => changeRooms(leaveRoom), []);
  const logout = () => {
    if (unsaved.length === 0 || window.confirm("有文件还没保存，退出会丢失这些修改。确定退出吗？")) house.logout();
  };

  const openAlias = current?.bot.alias ?? "";
  useEffect(() => {
    enterRoom(openAlias);
    // The host keeps the last opened agent of an account; the classic interface starts there.
    if (openAlias && !guest) void client.setCurrentBot?.(openAlias).catch(() => undefined);
  }, [client, enterRoom, guest, openAlias]);

  // A link to an agent that is gone, or that this account cannot see, leads outside.
  const unknown = Boolean(alias) && Boolean(house.bots) && !current;
  useEffect(() => { if (unknown) leaveRoom(); }, [unknown]);

  const bar = useMemo(() => {
    const doorButton = (
      <button type="button" className="house-out" onClick={leave}>
        <svg viewBox="0 0 22 16" width="22" height="16" aria-hidden="true"><path d="M1 7C6 6 9 4 11 1C13 4 16 6 21 7M4 7V15H18V7M9 15V10H13V15" /></svg>
        <span className={portrait ? "sr-only" : undefined}>全楼</span>
      </button>
    );
    return { doorButton, scheme: <SchemeButton scheme={scheme} onToggle={onScheme} /> };
  }, [leave, onScheme, portrait, scheme]);
  const roomBar = useMemo(() => portrait ? { start: bar.doorButton, end: bar.scheme } : {}, [bar, portrait]);

  return (
    <PersistentTerminalProvider client={client}>
      <Facade
        residents={residents}
        visible={!current}
        portrait={portrait}
        scheme={scheme}
        still={still}
        theatre={theatre}
        lastAlias={lastAlias}
        loading={!house.bots}
        error={house.botsError}
        onOpen={open}
        actions={(
          <>
            <span className="house-mark"><AppLogo size={22} decorative />{APP_NAME}</span>
            <nav aria-label="页面">
              {bar.scheme}
              <a className="house-link" href={classicUrl()}>经典界面</a>
              <button type="button" className="house-link" data-account onClick={logout}>退出 {session.username}</button>
            </nav>
          </>
        )}
      />
      <div className="house-inside" hidden={!current} data-portrait={portrait || undefined}>
        {portrait ? null : (
          <Rail residents={residents} current={openAlias} scheme={scheme} doorButton={bar.doorButton} onOpen={open}>
            {bar.scheme}
          </Rail>
        )}
        {residents.filter(({ bot }) => rooms.includes(bot.alias)).map(({ bot, name, home }) => (
          <Room
            key={bot.alias}
            client={client}
            session={session}
            accountKey={accountKey}
            bot={bot}
            name={name}
            home={home}
            reports={reports}
            scheme={scheme}
            theatre={theatre}
            still={still}
            active={bot.alias === openAlias}
            portrait={portrait}
            bar={roomBar}
            onResult={recordCompletion}
            onUnsaved={recordUnsaved}
          />
        ))}
        {portrait ? null : <Divider />}
      </div>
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
        page={current ? { title: current.name, botAlias: openAlias } : { title: "灯影" }}
        bots={list}
        unreadBots={house.unread as string[]}
      />
    </PersistentTerminalProvider>
  );
}

function Outside({ house, scheme }: { house: HouseSession; scheme: HouseScheme }) {
  useDyedPage(householdAt(0).look.dye, scheme);
  return (
    <main className="house-door" aria-busy={house.restoring || undefined}>
      <Landscape scheme={scheme} />
      {house.restoring ? null : <Door house={house} />}
    </main>
  );
}

/** An experimental interface: a house cut open, with an agent in every room who does what it really does. */
export function HouseApp({ createClient }: { createClient: () => WebBotClient }) {
  const house = useHouseSession(createClient);
  const theatre = useTheatre();
  const [scheme, toggleScheme] = useHouseScheme();
  return house.client && house.session && theatre
    ? <House key={house.accountKey} house={house} client={house.client} theatre={theatre} scheme={scheme} onScheme={toggleScheme} />
    : <Outside house={house} scheme={scheme} />;
}
