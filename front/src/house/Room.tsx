import { memo, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode, type UIEvent } from "react";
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
import { hasCapability, isGuest } from "../utils/capabilities";
import { Feed } from "../utils/feed";
import type { Report } from "./activity";
import type { HouseScheme } from "./art/schemes";
import { reshape } from "./environment";
import type { Household } from "./stage/plan";
import type { Theatre } from "./stage/theatre";
import { turnInView } from "./turns";
import { WorkPane } from "./WorkPane";

type Tab = "chat" | "files" | "git" | "terminal" | "plugins" | "settings";
const TAB_NAMES: Record<Tab, string> = { chat: "对话", files: "文件", git: "Git", terminal: "终端", plugins: "插件", settings: "设置" };

function useRoomAccess(session: SessionState, bot: BotSummary) {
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

/** Tells the steps which turn is being read once the conversation has come to rest. */
function useReading(feed: Feed<ChatTranscript | null>) {
  const [reading] = useState(() => new Feed(""));
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const onScroll = useCallback((event: UIEvent<HTMLElement>) => {
    const container = event.target as HTMLElement;
    if (container.dataset.testid !== "chat-scroll-container") return;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => reading.publish(turnInView(container, feed.read()?.messages ?? [])), 180);
  }, [feed, reading]);
  return { reading, onScroll };
}

export const Room = memo(function Room({ client, session, accountKey, bot, name, home, reports, scheme, theatre, still, active, portrait, bar, onResult, onUnsaved }: {
  client: WebBotClient;
  session: SessionState;
  accountKey: string;
  bot: BotSummary;
  name: string;
  home: Household;
  /** What the host says about everybody's work, again and again; only the picture of the room listens. */
  reports: Feed<Report>;
  scheme: HouseScheme;
  theatre: Theatre;
  still: boolean;
  active: boolean;
  portrait: boolean;
  /** Controls in front of and behind the tabs. */
  bar: { start?: ReactNode; end?: ReactNode };
  onResult: (alias: string, completedAt?: string, unread?: boolean) => void;
  onUnsaved: (alias: string, unsaved: boolean) => void;
}) {
  const access = useRoomAccess(session, bot);
  const [wanted, setTab] = useState<Tab>("chat");
  const tab = access.tabs.includes(wanted) ? wanted : "chat";
  const [filesOpened, setFilesOpened] = useState(false);
  const [stepsOpen, setStepsOpen] = useState(false);
  const [feed] = useState(() => new Feed<ChatTranscript | null>(null));
  const [draft] = useState(() => new Feed(""));
  const { reading, onScroll } = useReading(feed);
  const [enterToSend] = useState(readStoredChatEnterToSend);
  /** On a phone the room is a strip above the conversation until it is opened over it. */
  const unfolded = portrait && stepsOpen;
  const remote = bot.remoteWorkspace;
  const workspace = remote?.root || bot.workingDir;

  const showTab = (next: Tab) => {
    if (next === "files") setFilesOpened(true);
    setTab(next);
    if (unfolded) reshape(() => setStepsOpen(false));
  };
  const reportUnsaved = useCallback((unsaved: boolean) => onUnsaved(bot.alias, unsaved), [bot.alias, onUnsaved]);
  const room = useRef<HTMLDivElement>(null);
  // Whoever comes in can begin to talk, as soon as the conversation has been read and unless they
  // have turned to something else by then. Where one types on glass this would bring up the keyboard.
  useEffect(() => {
    if (!active || window.matchMedia("(pointer: coarse)").matches) return;
    const begin = () => {
      const field = room.current?.querySelector<HTMLElement>("textarea[name='message']:enabled");
      if (!field) return;
      end();
      if (!room.current!.contains(document.activeElement)) field.focus({ preventScroll: true });
    };
    const end = feed.subscribe(begin);
    begin();
    return end;
  }, [active, feed]);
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
      <div key={id} className="house-layer" data-tab={id} hidden={tab !== id && origin !== id} inert={hidden} aria-hidden={hidden || undefined}>
        {content()}
      </div>
    );
  };

  return (
    <div ref={room} className="house-room" hidden={!active} data-portrait={portrait || undefined} data-unfolded={unfolded || undefined}>
      <WorkPane
        bot={bot}
        name={name}
        home={home}
        reports={reports}
        feed={feed}
        reading={reading}
        draft={draft}
        allowTrace={access.allowTrace}
        shape={!portrait ? "pane" : stepsOpen ? "page" : "strip"}
        active={active}
        scheme={scheme}
        theatre={theatre}
        still={still}
      >
        {portrait ? (
          <button type="button" className="house-unfold" aria-expanded={stepsOpen} onClick={() => reshape(() => setStepsOpen(!stepsOpen))}>
            <span>{stepsOpen ? "收起" : "步骤"}</span>
          </button>
        ) : null}
      </WorkPane>
      <section className="house-side" aria-label={`${name} 的工作台`}>
        <header className="house-bar">
          {bar.start}
          <h1>{name}</h1>
          <div className="house-tabs" role="tablist" aria-label="工具">
            {access.tabs.map((id) => (
              <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => showTab(id)}>{TAB_NAMES[id]}</button>
            ))}
          </div>
          {bar.end}
        </header>
        {/* As in the classic interface, only wide pages use the compact control sizes. */}
        <div className={portrait ? "house-bench" : "house-bench utility-controls"} onScrollCapture={onScroll}>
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
                themeName={`house-${scheme}`}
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
                onCliSwitched={() => setTab("chat")}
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
      </section>
    </div>
  );
});
