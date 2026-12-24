import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { BrowserTabStatus } from "../app/BrowserTabStatus";
import { isBotBusy } from "../app/botActivity";
import { NotificationCenter } from "../app/NotificationCenter";
import { AppLogo } from "../components/AppLogo";
import type { WebBotClient } from "../services/webBotClient";
import { PersistentTerminalProvider } from "../terminal/PersistentTerminalProvider";
import { AppearanceProvider, useAppearance } from "../theme/AppearanceProvider";
import { ThemeIllustrationLayer } from "../theme/ThemeIllustrationLayer";
import { botDisplayName } from "../utils/botDisplayName";
import { isGuest } from "../utils/capabilities";
import { keepSame, Observer, type RoomLife } from "./activity";
import { Divider } from "./Divider";
import { Door } from "./Door";
import { changeRooms, usePortrait, useReducedMotion } from "./environment";
import { assignPlaces } from "./people";
import { Rail } from "./Rail";
import { Room } from "./Room";
import { classicUrl, leaveRoom, openRoom, useRoomAlias } from "./route";
import { paletteOf, paneVariables, type Palette } from "./stage/palette";
import { Theatre } from "./stage/theatre";
import { useActivity } from "./useActivity";
import { useHouseSession, type HouseSession } from "./useHouseSession";
import { Wall } from "./Wall";
import { atWork, type Resident } from "./words";
import "../styles/tokens.css";
import "../styles/global.css";
import "../styles/orbit.css";
import "../styles/mobile-shell.css";
import "../styles/workbench.css";
import "./house.css";

const PAGE_NAME = "光标";

/** Opened agents kept alive, so drafts, open files and scroll positions survive a change between them. */
const MOST_ROOMS = 3;

/** The latest ones stay, and with them everyone who has a file with unsaved changes. */
export function keepRooms(rooms: readonly string[], alias: string, unsaved: readonly string[]) {
  const all = [...rooms.filter((item) => item !== alias), alias];
  return all.filter((item, index) => index >= all.length - MOST_ROOMS || unsaved.includes(item));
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

/** Everybody in the order of their places, with what they are doing. */
function useResidents(house: HouseSession, client: WebBotClient) {
  const list = useMemo(() => house.bots ?? [], [house.bots]);
  const { report, reports } = useActivity(client, list);
  const [observer] = useState(() => new Observer());
  const lives = useRef(new Map<string, RoomLife>());
  const seen = useRef(new Map<string, Resident>());
  const places = useMemo(() => assignPlaces(list.map(({ alias }) => alias)), [list]);

  const residents = useMemo(() => {
    const now = Date.now();
    const unread = new Set(house.unread);
    return [...list].sort((left, right) => places.get(left.alias)! - places.get(right.alias)!).map((bot): Resident => {
      const { alias } = bot;
      const life = keepSame(lives.current.get(alias), observer.room(bot, report, { now, unread: unread.has(alias) }));
      lives.current.set(alias, life);
      const busy = isBotBusy(bot) || life.chats.length > 0 || atWork(life.helpers).length > 0;
      const next: Resident = { bot, name: botDisplayName(bot), place: places.get(alias)!, busy, unread: unread.has(alias), life };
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

function House({ house, client, theatre, palette, themeId }: {
  house: HouseSession;
  client: WebBotClient;
  theatre: Theatre;
  palette: Palette;
  themeId: string;
}) {
  const session = house.session!;
  const { accountKey, enterRoom, recordCompletion } = house;
  const { list, residents, reports } = useResidents(house, client);
  const { alias, current, lastAlias, rooms, unsaved, recordUnsaved } = useOpenRooms(residents);
  const portrait = usePortrait();
  const still = useReducedMotion();
  const guest = isGuest(session);

  const open = useCallback((next: string, pane?: Element | null) => changeRooms(() => openRoom(next), pane), []);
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

  // A link to an agent that is gone, or that this account cannot see, leads back to the wall.
  const unknown = Boolean(alias) && Boolean(house.bots) && !current;
  useEffect(() => { if (unknown) leaveRoom(); }, [unknown]);

  const back = useMemo(() => (
    <button type="button" className="house-back" onClick={leave}>
      <svg viewBox="0 0 18 14" width="18" height="14" aria-hidden="true"><path d="M.75.75H17.25V13.25H.75ZM10 .75V13.25M10 7H17.25" /></svg>
      <span className={portrait ? "sr-only" : undefined}>全部</span>
    </button>
  ), [leave, portrait]);

  return (
    <PersistentTerminalProvider client={client}>
      <Wall
        residents={residents}
        visible={!current}
        palette={palette}
        still={still}
        theatre={theatre}
        lastAlias={lastAlias}
        loading={!house.bots}
        error={house.botsError}
        onOpen={open}
        mark={<h1 className="house-mark"><AppLogo size={20} decorative />{PAGE_NAME}</h1>}
        links={(
          <nav aria-label="页面">
            <a className="house-link" href={classicUrl()}>经典界面</a>
            <button type="button" className="house-link" data-account onClick={logout}>退出 {session.username}</button>
          </nav>
        )}
      />
      <div className="house-inside" hidden={!current} data-portrait={portrait || undefined}>
        {portrait ? null : <Rail residents={residents} current={openAlias} palette={palette} back={back} onOpen={open} />}
        {residents.filter(({ bot }) => rooms.includes(bot.alias)).map(({ bot, name, place }) => (
          <Room
            key={bot.alias}
            client={client}
            session={session}
            accountKey={accountKey}
            bot={bot}
            name={name}
            place={place}
            reports={reports}
            palette={palette}
            themeId={themeId}
            theatre={theatre}
            still={still}
            active={bot.alias === openAlias}
            portrait={portrait}
            bar={portrait ? back : null}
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
        page={current ? { title: current.name, botAlias: openAlias } : { title: PAGE_NAME }}
        bots={list}
        unreadBots={house.unread as string[]}
      />
    </PersistentTerminalProvider>
  );
}

function Page({ createClient }: { createClient: () => WebBotClient }) {
  const house = useHouseSession(createClient);
  const theatre = useTheatre();
  const still = useReducedMotion();
  const appearance = useAccountAppearance(house);
  const palette = useMemo(() => paletteOf(appearance), [appearance]);
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.ui = "house";
    for (const [name, value] of Object.entries(paneVariables(palette))) root.style.setProperty(name, value);
  }, [palette]);
  return (
    <>
      <div className="orbit-canvas house-canvas" aria-hidden="true"><ThemeIllustrationLayer surface="workbench" /></div>
      {house.client && house.session && theatre ? (
        <House key={house.accountKey} house={house} client={house.client} theatre={theatre} palette={palette} themeId={appearance.themeId} />
      ) : (
        <main className="house-door" aria-busy={house.restoring || undefined}>
          {house.restoring || !theatre ? null : <Door house={house} palette={palette} theatre={theatre} still={still} />}
        </main>
      )}
    </>
  );
}

/** An experimental interface: every agent in a terminal pane, with the girl of its CLI doing what it really does. */
export function HouseApp({ createClient }: { createClient: () => WebBotClient }) {
  return <AppearanceProvider><Page createClient={createClient} /></AppearanceProvider>;
}
