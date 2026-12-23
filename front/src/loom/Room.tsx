import { memo, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode, type UIEvent } from "react";
import {
  LazyFilesScreen as FilesScreen,
  LazyGitScreen as GitScreen,
  LazyPluginsScreen as PluginsScreen,
  LazySettingsScreen as SettingsScreen,
  LazyTerminalScreen as TerminalScreen,
} from "../app/lazyScreens";
import { ChatMarksContext, type ChatMarks, type ChatTranscript } from "../chat/chatHost";
import { useMobileFilePreview } from "../hooks/useMobileFilePreview";
import { ChatScreen } from "../screens/ChatScreen";
import { MobileFilePreviewScreen } from "../screens/MobileFilePreviewScreen";
import type { BotSummary, SessionState } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { readStoredChatEnterToSend } from "../theme";
import { hasCapability, isGuest } from "../utils/capabilities";
import { parseUserMessageDisplay } from "../utils/chatUserMessage";
import { Feed } from "../utils/feed";
import { ClothPane } from "./ClothPane";
import type { Dye } from "./dyes";
import { reshapeCloth } from "./environment";
import { PunchedRow, PunchedTape } from "./PunchedRow";
import { turnInView } from "./turns";

type Tab = "chat" | "files" | "git" | "terminal" | "plugins" | "settings";
const TAB_NAMES: Record<Tab, string> = { chat: "对话", files: "文件", git: "Git", terminal: "终端", plugins: "插件", settings: "设置" };

const CHAT_MARKS: ChatMarks = {
  userMessage: (message) => <PunchedRow text={parseUserMessageDisplay(message.text).visibleText} />,
  draft: (text) => <PunchedTape text={text} />,
};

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

/** Tells the cloth which turn is being read once the conversation has come to rest. */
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

export const Room = memo(function Room({ client, session, accountKey, bot, name, dye, themeName, active, portrait, bar, onResult, onUnsaved }: {
  client: WebBotClient;
  session: SessionState;
  accountKey: string;
  bot: BotSummary;
  name: string;
  dye: Dye;
  themeName: string;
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
  const [clothOpen, setClothOpen] = useState(false);
  const [feed] = useState(() => new Feed<ChatTranscript | null>(null));
  const { reading, onScroll } = useReading(feed);
  const [enterToSend] = useState(readStoredChatEnterToSend);
  /** On a phone the cloth is a strip above the conversation until it is opened over it. */
  const unfolded = portrait && clothOpen;
  const remote = bot.remoteWorkspace;
  const workspace = remote?.root || bot.workingDir;

  const showTab = (next: Tab) => {
    if (next === "files") setFilesOpened(true);
    setTab(next);
    if (unfolded) reshapeCloth(() => setClothOpen(false));
  };
  const reportUnsaved = useCallback((unsaved: boolean) => onUnsaved(bot.alias, unsaved), [bot.alias, onUnsaved]);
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
      <div key={id} className="loom-layer" data-tab={id} hidden={tab !== id && origin !== id} inert={hidden} aria-hidden={hidden || undefined}>
        {content()}
      </div>
    );
  };

  return (
    <div className="loom-room" hidden={!active} data-portrait={portrait || undefined} data-unfolded={unfolded || undefined}>
      <ClothPane
        alias={bot.alias}
        name={name}
        dye={dye.hex}
        feed={feed}
        reading={reading}
        allowTrace={access.allowTrace}
        cut={!portrait ? "pane" : clothOpen ? "page" : "strip"}
        visible={active}
      >
        {portrait ? (
          <button type="button" className="loom-cloth-toggle" aria-expanded={clothOpen} onClick={() => reshapeCloth(() => setClothOpen(!clothOpen))}>
            <span>{clothOpen ? "收起" : "展开"}<span className="sr-only">布面</span></span>
          </button>
        ) : null}
      </ClothPane>
      <section className="loom-side" aria-label={`${name} 的工作台`}>
        <header className="loom-bar">
          {bar.start}
          <h1>{name}</h1>
          <div className="loom-tabs" role="tablist" aria-label="工具">
            {access.tabs.map((id) => (
              <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => showTab(id)}>{TAB_NAMES[id]}</button>
            ))}
          </div>
          {bar.end}
        </header>
        {/* As in the classic interface, only wide pages use the compact control sizes. */}
        <div className={portrait ? "loom-stage" : "loom-stage utility-controls"} onScrollCapture={onScroll}>
          <Suspense fallback={<p className="loom-stage-note" role="status">正在加载…</p>}>
            {layer("chat", true, () => (
              <ChatMarksContext.Provider value={CHAT_MARKS}>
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
              </ChatMarksContext.Provider>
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
                themeName={themeName}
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
          {preview.notice ? <p className="loom-stage-notice" role="status">{preview.notice}</p> : null}
        </div>
      </section>
    </div>
  );
});
