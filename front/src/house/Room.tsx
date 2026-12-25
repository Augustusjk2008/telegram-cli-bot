import { memo, Suspense, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState, type ComponentProps, type CSSProperties, type KeyboardEvent, type ReactNode, type UIEvent } from "react";
import { isBotBusy } from "../app/botActivity";
import {
  LazyFilesScreen as FilesScreen,
  LazyGitScreen as GitScreen,
  LazyPluginsScreen as PluginsScreen,
  LazySettingsScreen as SettingsScreen,
  LazyTerminalScreen as TerminalScreen,
} from "../app/lazyScreens";
import { ChatDraftContext, type ChatTranscript } from "../chat/chatHost";
import { useMobileFilePreview } from "../hooks/useMobileFilePreview";
import { ChatScreen } from "../screens/ChatScreen";
import { MobileFilePreviewScreen } from "../screens/MobileFilePreviewScreen";
import type { BotSummary, SessionState } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { readStoredChatEnterToSend } from "../theme";
import { ThemeIllustrationLayer } from "../theme/ThemeIllustrationLayer";
import { hasCapability, isGuest } from "../utils/capabilities";
import { Feed } from "../utils/feed";
import type { Report } from "./activity";
import { at, Silence } from "./Bay";
import { castRoom, crewOf, type Guest } from "./casting";
import type { PageSize } from "./environment";
import { BAR, planRoom } from "./plan";
import { useGuests } from "./residents";
import { useSheet } from "./SheetView";
import { useReading } from "./turns";
import { useRoomWork, WorkPane } from "./WorkPane";
import { atWork, cliTitle, type Resident } from "./words";

type Tab = "chat" | "files" | "git" | "terminal" | "plugins" | "settings";
const TAB_NAMES: Record<Tab, string> = { chat: "对话", files: "文件", git: "Git", terminal: "终端", plugins: "插件", settings: "设置" };

const panelId = (alias: string, tab: Tab) => `house-${alias}-${tab}`;

/** What is kept nowhere but in an opened agent. */
export type Unsaved = "message" | "file";
type ReportUnsaved = (alias: string, what: Unsaved, there: boolean) => void;

/** Tells whether something is written in one of the chats of an agent that has not been sent. What stands in the others the conversation keeps, but it does not say so. */
function useUnsent(alias: string, feed: Feed<ChatTranscript | null>, draft: Feed<string>, onUnsaved: ReportUnsaved) {
  useEffect(() => {
    const chats = new Set<string>();
    let told = false;
    const tell = () => { if (told !== chats.size > 0) onUnsaved(alias, "message", told = chats.size > 0); };
    // With another chat comes first what is written there, and then which one it is. With a helper the field is gone, and what stood in it.
    const note = () => queueMicrotask(() => {
      const { sessionId = "main", agentId = "main" } = feed.read() ?? {};
      chats[agentId === "main" && draft.read().trim() ? "add" : "delete"](sessionId);
      tell();
    });
    const ends = [draft.subscribe(note), feed.subscribe(note)];
    return () => {
      for (const end of ends) end();
      chats.clear();
      tell();
    };
  }, [alias, draft, feed, onUnsaved]);
}

/** The names of the tools: one stop on the way through the page. The arrows go from one to the next, and only a press opens it, because a terminal would begin to run. */
function Tabs({ alias, tabs, tab, onShow }: { alias: string; tabs: readonly Tab[]; tab: Tab; onShow: (tab: Tab) => void }) {
  const [held, setHeld] = useState<Tab | "">("");
  const stop = held && tabs.includes(held) ? held : tab;
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const { currentTarget: { children }, target } = event;
    const at = [...children].indexOf(target as HTMLElement);
    const next = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined || event.ctrlKey || event.metaKey || event.altKey) return;
    event.preventDefault();
    (children[(next + tabs.length) % tabs.length] as HTMLElement).focus();
  };
  return (
    <div className="house-tabs" role="tablist" aria-label="工具" onKeyDown={onKeyDown} onBlur={() => setHeld("")}>
      {tabs.map((id) => (
        <button key={id} type="button" role="tab" aria-selected={tab === id} aria-controls={tab === id ? panelId(alias, id) : undefined} tabIndex={stop === id ? 0 : -1} onFocus={() => setHeld(id)} onClick={() => onShow(id)}>{TAB_NAMES[id]}</button>
      ))}
    </div>
  );
}

function roomAccess(session: SessionState, bot: BotSummary) {
  const canOperate = bot.canOperate !== false;
  const can = (capability: Parameters<typeof hasCapability>[1]) => hasCapability(session, capability);
  const isAdmin = can("admin_ops");
  const remote = Boolean(bot.remoteWorkspace);
  const tabs: Tab[] = ["chat", "files"];
  if (!isGuest(session)) {
    if (can("git_ops")) tabs.push("git");
    if (can("terminal_exec")) tabs.push("terminal");
    if (can("view_plugins") && !remote) tabs.push("plugins");
    if (isAdmin || canOperate) tabs.push("settings");
  }
  return {
    tabs,
    canOperate,
    isAdmin,
    allowTrace: can("view_chat_trace"),
    readOnly: !can("chat_send") || !canOperate,
    disabledReason: !can("chat_send") ? "主机已关闭聊天，当前无法发送消息" : canOperate ? "" : "你无权限使用此智能体聊天",
    terminalReason: canOperate ? "" : "你无权限使用此智能体终端",
    canRead: canOperate && can("read_file_content"),
    canWrite: canOperate && can("write_files"),
    canRunPlugins: canOperate && can("run_plugins"),
    canComplete: !remote && canOperate && can("inline_completion"),
  };
}
type RoomAccess = ReturnType<typeof roomAccess>;

/** The usual tools of an opened agent, kept apart from the geometry around it. */
const RoomSide = memo(function RoomSide({
  client, session, accountKey, bot, name, themeId, access, tab, active, portrait, filesOpened, showTab,
  feed, draft, enterToSend, onScroll, onResult, onUnsaved,
}: {
  client: WebBotClient;
  session: SessionState;
  accountKey: string;
  bot: BotSummary;
  name: string;
  themeId: string;
  access: RoomAccess;
  tab: Tab;
  active: boolean;
  portrait: boolean;
  filesOpened: boolean;
  showTab: (tab: Tab) => void;
  feed: Feed<ChatTranscript | null>;
  draft: Feed<string>;
  enterToSend: boolean;
  onScroll: (event: UIEvent<HTMLElement>) => void;
  onResult: (alias: string, completedAt?: string, unread?: boolean) => void;
  onUnsaved: ReportUnsaved;
}) {
  const remote = bot.remoteWorkspace;
  const workspace = remote?.root || bot.workingDir;
  const reportUnsaved = useCallback((unsaved: boolean) => onUnsaved(bot.alias, "file", unsaved), [bot.alias, onUnsaved]);
  const preview = useMobileFilePreview({
    client,
    accountId: accountKey,
    botAlias: bot.alias,
    workspace,
    remote,
    canRead: access.canRead,
    canWrite: access.canWrite,
    canUsePlugins: access.canRunPlugins,
    canReadAbsolute: access.isAdmin,
  }, (next) => { if (tab !== next) showTab(next); });
  const origin = preview.preview?.request.origin;
  const workspaceIdentity = useMemo(() => ({
    accountId: accountKey, botAlias: bot.alias, root: workspace, connectionId: remote?.connectionId || "", platform: remote?.platform || "windows",
  }), [accountKey, bot.alias, remote?.connectionId, remote?.platform, workspace]);

  const layer = (id: Tab, keep: boolean, content: () => ReactNode) => {
    if (tab !== id && origin !== id && !keep) return null;
    const hidden = tab !== id || origin === id;
    return (
      <div key={id} id={panelId(bot.alias, id)} className="house-layer" role="tabpanel" aria-label={TAB_NAMES[id]} data-tab={id} hidden={tab !== id && origin !== id} inert={hidden} aria-hidden={hidden || undefined}>
        {content()}
      </div>
    );
  };

  return (
    <div className={portrait ? "house-bench" : "house-bench desktop-workbench-root utility-controls"} onScrollCapture={onScroll}>
      <Suspense fallback={<p className="house-bench-note" role="status">正在加载…</p>}>
        {layer("chat", true, () => (
          <ChatDraftContext.Provider value={draft.publish}>
            <ChatScreen
              botAlias={bot.alias}
              accountId={accountKey}
              client={client}
              embedded
              mobileLayout={portrait}
              isVisible={active && tab === "chat"}
              readOnly={access.readOnly}
              disabledReason={access.disabledReason}
              allowTrace={access.allowTrace}
              enterToSend={enterToSend}
              onTranscriptChange={feed.publish}
              onRequestMobilePreview={preview.open}
              mobilePreviewOpen={origin === "chat"}
              onOpenBotSettings={access.tabs.includes("settings") ? () => showTab("settings") : undefined}
              onUnreadResult={onResult}
            />
          </ChatDraftContext.Provider>
        ))}
        {layer("files", filesOpened, () => (
          <FilesScreen
            botAlias={bot.alias}
            botName={name}
            client={client}
            remoteWorkspace={remote}
            structureOnly={!access.canRead}
            canWriteFiles={access.canWrite}
            canBrowseExternalPaths={!remote && access.isAdmin && access.canOperate}
            canOpenSystemFolder={!remote && Boolean(session.isLocalAdmin) && access.isAdmin && access.canOperate}
            canUseInlineCompletion={access.canComplete}
            onDirtyChange={reportUnsaved}
            onRequestMobilePreview={preview.open}
          />
        ))}
        {layer("git", false, () => (
          <GitScreen
            botAlias={bot.alias}
            botName={name}
            client={client}
            remote={Boolean(remote)}
            workspaceIdentity={workspaceIdentity}
            sessionCapabilities={session.capabilities}
          />
        ))}
        {layer("terminal", false, () => (
          <TerminalScreen
            authToken={session.token || ""}
            botAlias={bot.alias}
            client={client}
            isVisible={active}
            preferredWorkingDir={workspace}
            remote={Boolean(remote)}
            themeName={themeId}
            disabledReason={access.terminalReason}
          />
        ))}
        {layer("plugins", false, () => (
          <PluginsScreen
            client={client}
            botAlias={bot.alias}
            canOperate={access.canRunPlugins}
            onApplyHostEffects={preview.pluginPage.applyHostEffects}
            onOpenPluginView={preview.pluginPage.openPluginView}
          />
        ))}
        {layer("settings", false, () => (
          <SettingsScreen
            botAlias={bot.alias}
            client={client}
            onCliSwitched={() => showTab("chat")}
            sessionCapabilities={session.capabilities}
          />
        ))}
      </Suspense>
      {preview.preview ? (
        <MobileFilePreviewScreen
          key={preview.preview.id}
          controller={preview}
          foreground={origin === tab}
          remote={remote}
          canWrite={access.canWrite}
        />
      ) : null}
      {preview.notice ? <p className="house-bench-notice" role="status">{preview.notice}</p> : null}
    </div>
  );
});

/** One agent, opened: her pane with the steps of a turn, and beside it the usual tools. */
function OpenedRoom({ client, session, accountKey, resident, reports, themeId, size, share, dragged, active, portrait, bar, onResult, onUnsaved }: {
  client: WebBotClient;
  session: SessionState;
  accountKey: string;
  resident: Resident;
  /** What the host says about everybody's work, again and again; only the pane listens. */
  reports: Feed<Report>;
  themeId: string;
  size: PageSize;
  /** The part of the width beside the list that her pane takes from the conversation. */
  share: number;
  dragged: boolean;
  active: boolean;
  portrait: boolean;
  /** The way back on phones; on wide pages it stands in the list. */
  bar: ReactNode;
  onResult: (alias: string, completedAt?: string, unread?: boolean) => void;
  onUnsaved: ReportUnsaved;
}) {
  const { bot, name } = resident;
  const access = useMemo(() => roomAccess(session, bot), [session, bot]);
  const [wanted, setTab] = useState<Tab>("chat");
  const tab = access.tabs.includes(wanted) ? wanted : "chat";
  const [filesOpened, setFilesOpened] = useState(false);
  const [stepsOpen, setStepsOpen] = useState(false);
  const [feed] = useState(() => new Feed<ChatTranscript | null>(null));
  const [draft] = useState(() => new Feed(""));
  useUnsent(bot.alias, feed, draft, onUnsaved);
  const room = useRef<HTMLDivElement>(null);
  const { reading, onScroll } = useReading(feed, room);
  const [enterToSend] = useState(readStoredChatEnterToSend);
  /** On a phone the pane is a strip above the conversation until it is opened over it. */
  const unfolded = portrait && stepsOpen;
  const folded = portrait && !stepsOpen;
  const work = useRoomWork({
    bot, reports, feed, reading, draft, allowTrace: access.allowTrace, active, portrait, folded,
  });

  const rich = useMemo<Resident>(() => {
    const busy = isBotBusy(bot) || work.life.chats.length > 0 || atWork(work.life.helpers).length > 0;
    return { ...resident, life: work.life, busy };
  }, [bot, resident, work.life]);
  const guests = useGuests(useMemo(() => [rich], [rich]));
  const guest = useMemo<Guest>(() => guests.get(bot.alias) ?? { resident: rich, over: null }, [bot.alias, guests, rich]);
  const plan = useMemo(
    () => size.w > 0 && size.h > 0 ? planRoom(size, { alias: bot.alias, crew: crewOf(guest), share, portrait, unfolded }) : null,
    [bot.alias, guest, portrait, share, size, unfolded],
  );
  // On a phone her words come and go in a line of their own. The conversation gets or loses that room at once: if it glided, the field where somebody writes would move with it.
  const foot = useRef({ y: 0, strip: 0, glides: true });
  if (plan && plan.side.y !== foot.current.y) foot.current = { y: plan.side.y, strip: plan.bay.box.h, glides: plan.bay.box.h !== foot.current.strip };
  const part = useMemo(
    () => active && plan ? { ...castRoom(guest, plan, work.attention), dragged } : null,
    [active, dragged, guest, plan, work.attention],
  );
  // Under a name of its own: whoever is left must not take away what the one who is opened has just asked for.
  useSheet(`room ${bot.alias}`, part);

  const showTab = useCallback((next: Tab) => {
    if (next === "files") setFilesOpened(true);
    setTab(next);
    if (unfolded) setStepsOpen(false);
  }, [unfolded]);
  const toggleSteps = useCallback(() => setStepsOpen((value) => !value), []);

  // The first picture is only her, on her way here. The conversation and the tools take longer to be written.
  const furnished = useDeferredValue(true, false);
  // Whoever comes here can begin to write, as soon as the conversation has been read and unless they
  // have turned to something else by then. Where one types on glass this would bring up the keyboard.
  useEffect(() => {
    if (!active || window.matchMedia("(pointer: coarse)").matches) return;
    const from = document.activeElement;
    const begin = () => {
      const field = room.current?.querySelector<HTMLElement>("textarea[name='message']:enabled");
      if (!field) return;
      end();
      const { activeElement: now, body } = document;
      if (now === from || !now || now === body) field.focus({ preventScroll: true });
    };
    const end = feed.subscribe(begin);
    begin();
    return end;
  }, [active, feed]);

  const [chat] = work.life.chats;
  const cli = chat?.cli ?? bot.cliType;
  const model = chat?.usage?.model ?? "";
  const rootStyle = { "--house-edge": `${portrait ? 12 : 18}px` } as CSSProperties;
  const barStyle = plan ? {
    ...at({ x: plan.pane.x, y: 0, w: size.w - plan.pane.x, h: BAR }),
    "--house-pane-w": `${plan.pane.w}px`,
  } as CSSProperties : undefined;

  return (
    <div
      ref={room}
      className="house-room"
      hidden={!active}
      style={rootStyle}
      data-portrait={portrait || undefined}
      data-unfolded={unfolded || undefined}
      data-dragged={dragged || undefined}
    >
      {plan ? (
        <>
          <header className="house-bar" data-portrait={portrait || undefined} style={barStyle}>
            <div className="house-bar-title">
              {bar}
              <div className="house-bar-name">
                <h1>{name}</h1>
                {portrait ? null : <span className="house-bar-meta">{cliTitle(cli)}{model ? <> · {model}</> : null}</span>}
              </div>
              <Silence />
            </div>
            <Tabs alias={bot.alias} tabs={access.tabs} tab={tab} onShow={showTab} />
          </header>
          <WorkPane name={name} plan={plan} work={work} guest={guest} unfolded={unfolded} onToggle={toggleSteps} />
          <section className="house-side" aria-label={`${name} 的工作台`} data-still={!foot.current.glides || undefined} style={at(plan.side)}>
            {portrait ? null : <div className="house-side-art" aria-hidden="true" style={{ ...at({ x: -plan.side.x - 1, y: -plan.side.y, w: size.w, h: size.h }), visibility: tab === "chat" ? undefined : "hidden" }}><ThemeIllustrationLayer surface="workbench" /></div>}
            {furnished ? (
              <RoomSide
                client={client}
                session={session}
                accountKey={accountKey}
                bot={bot}
                name={name}
                themeId={themeId}
                access={access}
                tab={tab}
                active={active}
                portrait={portrait}
                filesOpened={filesOpened}
                showTab={showTab}
                feed={feed}
                draft={draft}
                enterToSend={enterToSend}
                onScroll={onScroll}
                onResult={onResult}
                onUnsaved={onUnsaved}
              />
            ) : null}
          </section>
        </>
      ) : null}
    </div>
  );
}

/** What changes with every move of the divider or the window. */
const GEOMETRY: ReadonlySet<string> = new Set(["size", "share", "dragged"]);
/** Whoever is kept in the background only gets it when she comes back. */
export const Room = memo(OpenedRoom, (last, next) => (Object.keys(next) as (keyof ComponentProps<typeof OpenedRoom>)[])
  .every((key) => last[key] === next[key] || (!last.active && !next.active && GEOMETRY.has(key))));
