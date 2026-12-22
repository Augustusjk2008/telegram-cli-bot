import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { BrowserTabStatus } from "../app/BrowserTabStatus";
import { isBotBusy } from "../app/botActivity";
import { NotificationCenter } from "../app/NotificationCenter";
import { AppLogo } from "../components/AppLogo";
import type { WebBotClient } from "../services/webBotClient";
import { PersistentTerminalProvider } from "../terminal/PersistentTerminalProvider";
import { APP_NAME } from "../theme";
import { applyResolvedAppearance } from "../theme/appearanceRuntime";
import { hasCapability, isGuest } from "../utils/capabilities";
import { ClothDivider } from "./ClothDivider";
import { assignDyes, DYES, type LoomScheme } from "./dyes";
import { moveCloth, SchemeContext, useLoomScheme, usePortrait } from "./environment";
import { loomAppearance, roomProperties } from "./loomTheme";
import { usePatterns } from "./patterns";
import { Room } from "./Room";
import { classicUrl, openRoom, openWall, useRoomAlias } from "./route";
import { Shelf } from "./Shelf";
import { useLoomSession, type LoomSession } from "./useLoomSession";
import { agentName, sortByRecency, Wall, type WallAgent } from "./Wall";
import "../styles/tokens.css";
import "../styles/global.css";
import "../styles/orbit.css";
import "../styles/mobile-shell.css";
import "./loom.css";

/** Rooms kept alive, so drafts, open files and scroll positions survive a change of rooms. */
const MOST_ROOMS = 3;

/** The latest rooms stay, and with them every room that has a file with unsaved changes. */
export function keepRooms(rooms: readonly string[], alias: string, unsaved: readonly string[]) {
  const all = [...rooms.filter((item) => item !== alias), alias];
  return all.filter((item, index) => index >= all.length - MOST_ROOMS || unsaved.includes(item));
}

/** Paints the page, and the classic screens inside the rooms, in one dye. */
function useDyedPage(dye: string, scheme: LoomScheme) {
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.ui = "loom";
    root.dataset.loomScheme = scheme;
    applyResolvedAppearance(loomAppearance(dye, scheme));
    for (const [property, value] of Object.entries(roomProperties(dye, scheme))) root.style.setProperty(property, value);
  }, [dye, scheme]);
}

function SchemeButton({ scheme, onToggle }: { scheme: LoomScheme; onToggle: () => void }) {
  return (
    <button type="button" className="loom-link" onClick={onToggle} title={scheme === "day" ? "换到夜间" : "换到日间"}>
      {scheme === "day" ? "日" : "夜"}
      <span className="sr-only">间，点按切换</span>
    </button>
  );
}

function Door({ loom }: { loom: LoomSession }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void loom.login({ username, password });
  };
  return (
    <main className="loom-door">
      <form className="loom-door-card" onSubmit={submit}>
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
        {loom.error ? <p role="alert">{loom.error}</p> : null}
        <button type="submit" className="loom-primary" disabled={loom.busy || !username.trim()}>{loom.busy ? "正在登录…" : "登录"}</button>
        <p className="loom-door-more">
          <button type="button" className="loom-link" disabled={loom.busy} onClick={() => void loom.loginGuest()}>以访客身份查看</button>
          <a className="loom-link" href={classicUrl()}>用注册码注册</a>
        </p>
      </form>
    </main>
  );
}

function useSignedInHouse(loom: LoomSession, scheme: LoomScheme) {
  const { accountKey, bots, unread } = loom;
  const alias = useRoomAlias();
  const onWall = !alias;
  const list = useMemo(() => bots ?? [], [bots]);
  const dyes = useMemo(() => assignDyes(list.map((bot) => bot.alias)), [list]);

  // The order is taken when the wall comes into view; banners must not swap places under the pointer.
  const order = useRef<string[]>([]);
  const wasOnWall = useRef(false);
  const agents = useMemo<WallAgent[]>(() => {
    const fresh = sortByRecency(list).map((bot) => bot.alias);
    if ((onWall && !wasOnWall.current) || order.current.length === 0) order.current = fresh;
    else order.current = [...order.current.filter((item) => fresh.includes(item)), ...fresh.filter((item) => !order.current.includes(item))];
    if (list.length > 0) wasOnWall.current = onWall;
    const byAlias = new Map(list.map((bot) => [bot.alias, bot]));
    const unreadSet = new Set(unread);
    return order.current.map((item) => {
      const bot = byAlias.get(item)!;
      return { bot, name: agentName(bot), dye: dyes.get(item) ?? DYES[0], busy: isBotBusy(bot), unread: unreadSet.has(item) };
    });
  }, [dyes, list, onWall, unread]);

  const current = agents.find((agent) => agent.bot.alias === alias);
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
  const dye = (current ?? agents.find((agent) => agent.bot.alias === lastAlias))?.dye ?? DYES[0];
  useDyedPage(dye.hex, scheme);
  return { alias, onWall, agents, current, rooms, lastAlias, accountKey, unsaved, recordUnsaved };
}

function House({ loom, client, scheme, onScheme }: { loom: LoomSession; client: WebBotClient; scheme: LoomScheme; onScheme: () => void }) {
  const session = loom.session!;
  const { alias, onWall, agents, current, rooms, lastAlias, accountKey, unsaved, recordUnsaved } = useSignedInHouse(loom, scheme);
  const portrait = usePortrait();
  const patterns = usePatterns(client, accountKey, loom.bots ?? [], onWall && hasCapability(session, "view_chat_trace"));
  const woven = useMemo(() => agents.map((agent) => ({ ...agent, pattern: patterns[agent.bot.alias] })), [agents, patterns]);
  const guest = isGuest(session);
  const { enterRoom, recordCompletion } = loom;
  const open = useCallback((next: string) => moveCloth(() => openRoom(next)), []);
  const leave = useCallback(() => moveCloth(openWall), []);
  const logout = () => {
    if (unsaved.length === 0 || window.confirm("有文件还没保存，退出会丢失这些修改。确定退出吗？")) loom.logout();
  };

  const openAlias = current?.bot.alias ?? "";
  useEffect(() => {
    enterRoom(openAlias);
    // The host keeps the last opened agent of an account; the classic interface starts there.
    if (openAlias && !guest) void client.setCurrentBot?.(openAlias).catch(() => undefined);
  }, [client, enterRoom, guest, openAlias]);

  // A link to an agent that is gone, or that this account cannot see, leads to the wall.
  const unknown = Boolean(alias) && Boolean(loom.bots) && !current;
  useEffect(() => { if (unknown) openWall(); }, [unknown]);

  const schemeButton = <SchemeButton scheme={scheme} onToggle={onScheme} />;
  const wallButton = (
    <button type="button" className="loom-to-wall" onClick={leave}>
      <svg viewBox="0 0 20 16" width="20" height="16" aria-hidden="true"><path d="M0 1h20M4 1v12M10 1v7M16 1v10" /></svg>
      <span className={portrait ? "sr-only" : undefined}>墙面</span>
    </button>
  );
  return (
    <PersistentTerminalProvider client={client}>
      <Wall
        agents={woven}
        visible={!current}
        portrait={portrait}
        lastAlias={lastAlias}
        loading={!loom.bots}
        error={loom.botsError}
        onOpen={open}
        actions={(
          <>
            <span className="loom-mark"><AppLogo size={22} decorative />{APP_NAME}</span>
            <nav aria-label="页面">
              {schemeButton}
              <a className="loom-link" href={classicUrl()}>经典界面</a>
              <button type="button" className="loom-link" data-account onClick={logout}>退出 {session.username}</button>
            </nav>
          </>
        )}
      />
      <div className="loom-house" hidden={!current} data-portrait={portrait || undefined}>
        {portrait ? null : (
          <Shelf agents={agents} current={openAlias} wallButton={wallButton} onOpen={open}>
            {schemeButton}
          </Shelf>
        )}
        {agents.filter((agent) => rooms.includes(agent.bot.alias)).map((agent) => (
          <Room
            key={agent.bot.alias}
            client={client}
            session={session}
            accountKey={accountKey}
            bot={agent.bot}
            name={agent.name}
            dye={agent.dye}
            themeName={`loom-${scheme}`}
            active={agent.bot.alias === openAlias}
            portrait={portrait}
            bar={{ start: portrait ? wallButton : null, end: portrait ? schemeButton : null }}
            onResult={recordCompletion}
            onUnsaved={recordUnsaved}
          />
        ))}
        {portrait ? null : <ClothDivider />}
      </div>
      <NotificationCenter
        client={client}
        enabled
        currentBotAlias={openAlias || null}
        visibleChatBotAlias={openAlias || null}
        onUnreadBot={(bot, completedAt) => recordCompletion(bot, completedAt, true)}
        onReadBot={(bot, completedAt) => recordCompletion(bot, completedAt, false)}
        onChatRead={loom.applyRemoteReads}
      />
      <BrowserTabStatus
        client={client}
        page={current ? { title: current.name, botAlias: openAlias } : { title: "墙面" }}
        bots={loom.bots ?? []}
        unreadBots={loom.unread as string[]}
      />
    </PersistentTerminalProvider>
  );
}

function Outside({ loom, scheme }: { loom: LoomSession; scheme: LoomScheme }) {
  useDyedPage(DYES[0].hex, scheme);
  return loom.restoring ? <main className="loom-door" aria-busy="true" /> : <Door loom={loom} />;
}

/** An experimental interface: every agent is a cloth, woven from the steps it really took. */
export function LoomApp({ createClient }: { createClient: () => WebBotClient }) {
  const loom = useLoomSession(createClient);
  const [scheme, toggleScheme] = useLoomScheme();
  return (
    <SchemeContext.Provider value={scheme}>
      {loom.client && loom.session
        ? <House key={loom.accountKey} loom={loom} client={loom.client} scheme={scheme} onScheme={toggleScheme} />
        : <Outside loom={loom} scheme={scheme} />}
    </SchemeContext.Provider>
  );
}
