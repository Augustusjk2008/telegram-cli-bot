/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { clearInviteCodeFromLocation } from "../utils/inviteLink";
import { RemoteSshMenu } from "../components/RemoteSshMenu";
import { Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { ChatTranscript } from "../chat/chatHost";
import type { ChatComposerHandle } from "../components/ChatComposer";
import { clsx } from "clsx";
import type { MobileFilePreviewRequest, MobilePluginPageActions } from "../hooks/useMobileFilePreview";
import { BrowserTabStatus, type BrowserTabPage } from "./BrowserTabStatus";
import { MobileShell, type AppTab } from "./MobileShell";
import { NotificationCenter } from "./NotificationCenter";
import { useChatReadSync } from "./useChatReadSync";
import { watchChatActivity } from "../services/watchChatActivity";
import {
  chatUnreadStoragePrefix,
  markAllStoredChatsRead,
  markStoredChatRead,
  markStoredChatUnread,
  reconcileStoredChatUnread,
  recordStoredChatCompletion,
  type ChatUnreadState,
} from "./chatUnreadState";
import {
  readStoredViewMode,
  readViewportWidth,
  resolveEffectiveLayoutMode,
  storeViewMode,
  type ViewMode,
} from "./layoutMode";
import {
  applyBotActivityOverrides,
  updateBotAgentActivityOverrides,
  type BotActivityChange,
  type BotAgentActivityOverrides,
} from "./botActivity";
import { BotSwitcherSheet } from "../components/BotSwitcherSheet";
import { DesktopBotSwitcherPopover } from "../components/DesktopBotSwitcherPopover";
import { AnnouncementButton } from "../components/AnnouncementButton";
import { ClearUnreadButton } from "../components/ClearUnreadButton";
import { AnnouncementDialog } from "../components/AnnouncementDialog";
import { createWebBotClient, usesMockWebBotClient } from "./webBotClientFactory";
import { AppSplash } from "./AppSplash";
import type { AnnouncementListResult, BotStatus, BotSummary, GitWorkspaceIdentity, PublicHostInfo, SessionState } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { ChatScreen } from "../screens/ChatScreen";
import { LoginScreen } from "../screens/LoginScreen";
import { PersistentTerminalProvider } from "../terminal/PersistentTerminalProvider";
import { AppearanceProvider, useAppearance } from "../theme/AppearanceProvider";
import type { ChatWorkbenchStatus } from "../workbench/workbenchTypes";
import {
  APP_NAME,
  persistChatEnterToSend,
  readStoredChatEnterToSend,
  type UiThemeName,
} from "../theme";
import { hasCapability, isGuest } from "../utils/capabilities";
import {
  LazyAdminCenterScreen as AdminCenterScreen,
  LazyBenchmarkScreen as BenchmarkScreen,
  LazyBotListScreen as BotListScreen,
  LazyDesktopBotManagerScreen as DesktopBotManagerScreen,
  LazyDesktopWorkbench as DesktopWorkbench,
  LazyFilesScreen as FilesScreen,
  LazyGitScreen as GitScreen,
  LazyMobileDebugScreen as MobileDebugScreen,
  LazyPluginsScreen as PluginsScreen,
  LazySettingsScreen as SettingsScreen,
  LazyTerminalScreen as TerminalScreen,
  preloadDesktopWorkbench,
} from "./lazyScreens";
import "../styles/tokens.css";
import "../styles/global.css";
import "../styles/orbit.css";

import { botDisplayName } from "../utils/botDisplayName";
const SESSION_TOKEN_STORAGE_KEY = "web-session-token";
// Set while this browser holds a signed-in session; only used to start loading screens early.
const SESSION_HINT_STORAGE_KEY = "orbit:session-hint:v1";
const LEGACY_TOKEN_STORAGE_KEY = "web-api-token";
const MAX_CACHED_CHAT_SCREENS = 3;
const EMPTY_ANNOUNCEMENT_STATE: AnnouncementListResult = {
  items: [],
  latestId: "",
  lastSeenId: "",
  hasUnseen: false,
};

const lazyFallback = (
  <div className="flex h-full min-h-[160px] items-center justify-center text-sm text-[var(--muted)]">
    正在加载...
  </div>
);

function readStoredToken() {
  try {
    return (
      sessionStorage.getItem(SESSION_TOKEN_STORAGE_KEY)?.trim()
      || sessionStorage.getItem(LEGACY_TOKEN_STORAGE_KEY)?.trim()
      || localStorage.getItem(SESSION_TOKEN_STORAGE_KEY)?.trim()
      || localStorage.getItem(LEGACY_TOKEN_STORAGE_KEY)?.trim()
      || ""
    );
  } catch {
    return "";
  }
}

function isLoopbackHost() {
  const host = window.location.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  return host === "localhost" || host === "::1" || /^127(?:\.\d{1,3}){3}$/.test(host);
}

function readSessionHint() {
  try {
    return localStorage.getItem(SESSION_HINT_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

function storeSessionHint(signedIn: boolean) {
  try {
    if (signedIn) {
      localStorage.setItem(SESSION_HINT_STORAGE_KEY, "1");
    } else {
      localStorage.removeItem(SESSION_HINT_STORAGE_KEY);
    }
  } catch {
    // The hint only speeds up loading.
  }
}

function clearStoredToken() {
  try {
    sessionStorage.removeItem(SESSION_TOKEN_STORAGE_KEY);
    sessionStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY);
    localStorage.removeItem(SESSION_TOKEN_STORAGE_KEY);
    localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage failures and keep the in-memory state.
  }
}

function sessionAccountKey(session: SessionState | null) {
  return (session?.accountId || session?.username || "").trim();
}

function updateUnreadBotsState(
  setUnreadBots: (update: (current: string[]) => string[]) => void,
  state: ChatUnreadState,
) {
  setUnreadBots((current) => (
    current.length === state.unreadBots.length
    && current.every((alias, index) => alias === state.unreadBots[index])
      ? current
      : state.unreadBots
  ));
}

function applyUnreadStatus(bots: BotSummary[], unreadBots: string[]) {
  const unreadSet = new Set(unreadBots);
  return bots.map((bot) => {
    if (bot.status === "busy") {
      return bot;
    }
    if (!unreadSet.has(bot.alias)) {
      return bot;
    }
    return {
      ...bot,
      status: "unread" as const,
      lastActiveText: "未读",
    };
  });
}

const BOT_SWITCHER_STATUS_PRIORITY: Record<BotStatus, number> = {
  unread: 0,
  busy: 1,
  running: 2,
  offline: 3,
};

function isMainBot(bot: BotSummary) {
  return Boolean(bot.isMain || bot.alias === "main");
}

export function sortBotsForSwitcher(bots: BotSummary[]) {
  return [...bots].sort((left, right) => {
    const leftIsMain = isMainBot(left);
    const rightIsMain = isMainBot(right);
    if (leftIsMain !== rightIsMain) {
      return leftIsMain ? -1 : 1;
    }

    const statusDelta = BOT_SWITCHER_STATUS_PRIORITY[left.status] - BOT_SWITCHER_STATUS_PRIORITY[right.status];
    if (statusDelta !== 0) {
      return statusDelta;
    }

    if (left.status === "running" && right.status === "running") {
      const leftTime = Date.parse(left.lastAnswerCompletedAt || "");
      const rightTime = Date.parse(right.lastAnswerCompletedAt || "");
      const leftSortTime = Number.isNaN(leftTime) ? Number.NEGATIVE_INFINITY : leftTime;
      const rightSortTime = Number.isNaN(rightTime) ? Number.NEGATIVE_INFINITY : rightTime;
      if (leftSortTime !== rightSortTime) {
        return rightSortTime - leftSortTime;
      }
    }

    return left.alias.localeCompare(right.alias, "zh-CN", {
      numeric: true,
      sensitivity: "base",
    });
  });
}

export function buildDisplayBots(
  bots: BotSummary[],
  unreadBots: string[],
  botActivityOverrides: BotAgentActivityOverrides,
) {
  const activeBots = bots.filter((bot) => isMainBot(bot) || bot.archived !== true);
  return sortBotsForSwitcher(applyUnreadStatus(applyBotActivityOverrides(activeBots, botActivityOverrides), unreadBots));
}

function chatInstanceKeyFor(accountKey: string, alias: string | null) {
  if (!alias) {
    return "";
  }
  return accountKey ? `${accountKey}:${alias}` : alias;
}

function chatAliasFromInstanceKey(instanceKey: string) {
  const separatorIndex = instanceKey.indexOf(":");
  return separatorIndex >= 0 ? instanceKey.slice(separatorIndex + 1) : instanceKey;
}

function updateMountedChatBots(prev: string[], currentBot: string | null, accountKey: string) {
  const instanceKey = chatInstanceKeyFor(accountKey, currentBot);
  if (!instanceKey) {
    return prev;
  }

  const next = [...prev.filter((key) => key !== instanceKey), instanceKey].slice(-MAX_CACHED_CHAT_SCREENS);
  if (next.length === prev.length && next.every((alias, index) => alias === prev[index])) {
    return prev;
  }
  return next;
}

async function resolveVisibleBotSelection(
  client: WebBotClient,
  session: SessionState,
): Promise<{ bots: BotSummary[]; alias: string | null }> {
  let visibleBots: BotSummary[] = [];
  try {
    visibleBots = await client.listBots();
  } catch {
    return { bots: [], alias: null };
  }
  visibleBots = visibleBots.filter((bot) => isMainBot(bot) || bot.archived !== true);
  const aliases = new Set(visibleBots.map((bot) => bot.alias));
  const preferredAlias = session.currentBotAlias || "";
  const alias = preferredAlias && aliases.has(preferredAlias)
    ? preferredAlias
    : visibleBots[0]?.alias || null;
  return { bots: visibleBots, alias };
}

export function App() {
  return <AppearanceProvider><AppContent /></AppearanceProvider>;
}

function AppContent() {
  const useMockClient = usesMockWebBotClient;
  const [client, setClient] = useState<WebBotClient>(() => createWebBotClient());
  // The mock only restores an explicit token; the real host may also hold a cookie session.
  const [restoringSession, setRestoringSession] = useState(() => !useMockClient || Boolean(readStoredToken()));
  const { appearance, bindSession, previewLastAccountAppearance, selectTheme } = useAppearance();
  const themeName = appearance.themeId;
  const [chatEnterToSend, setChatEnterToSend] = useState(() => readStoredChatEnterToSend());
  const [viewMode, setViewMode] = useState<ViewMode>(() => readStoredViewMode());
  const [viewportWidth, setViewportWidth] = useState(() => readViewportWidth());
  const [session, setSession] = useState<SessionState | null>(null);
  const [currentTab, setCurrentTab] = useState<AppTab>("chat");
  const [currentBot, setCurrentBot] = useState<string | null>(null);
  const [showBotManager, setShowBotManager] = useState(false);
  const [showAdminCenter, setShowAdminCenter] = useState(false);
  /** Lies over the workbench, which stays as it is. */
  const [showBenchmark, setShowBenchmark] = useState(false);
  const [showSwitcher, setShowSwitcher] = useState(false);
  const [botSwitcherAnchorRect, setBotSwitcherAnchorRect] = useState<DOMRect | null>(null);
  const [desktopHasDirtyTabs, setDesktopHasDirtyTabs] = useState(false);
  const [bots, setBots] = useState<BotSummary[]>([]);
  const [unreadBots, setUnreadBots] = useState<string[]>([]);
  const [botActivityOverrides, setBotActivityOverrides] = useState<BotAgentActivityOverrides>({});
  const [loginError, setLoginError] = useState("");
  const [loginLoading, setLoginLoading] = useState(false);
  const [publicHostInfo, setPublicHostInfo] = useState<PublicHostInfo | null>(null);
  const hostInfoRequestedRef = useRef(false);
  const [mountedChatBots, setMountedChatBots] = useState<string[]>([]);
  const [desktopChatStatusByBot, setDesktopChatStatusByBot] = useState<Record<string, ChatWorkbenchStatus>>({});
  const [desktopChatPaneVisible, setDesktopChatPaneVisible] = useState(true);
  const [remoteReconnectRevision, setRemoteReconnectRevision] = useState(0);
  const [isChatImmersive, setIsChatImmersive] = useState(false);
  const [isTerminalImmersive, setIsTerminalImmersive] = useState(false);
  const [announcementState, setAnnouncementState] = useState<AnnouncementListResult>(EMPTY_ANNOUNCEMENT_STATE);
  const [announcementOpen, setAnnouncementOpen] = useState(false);
  const [lanChatReadRevision, setLanChatReadRevision] = useState(0);
  const [hasUnreadLanChat, setHasUnreadLanChat] = useState(false);
  const announcementAutoOpenedRef = useRef(false);
  const visibleChatBotAliasRef = useRef<string | null>(null);
  const desktopChatPaneVisibleRef = useRef(desktopChatPaneVisible);
  desktopChatPaneVisibleRef.current = desktopChatPaneVisible;
  const isLoggedIn = Boolean(session?.isLoggedIn);
  const chatReadOnly = !hasCapability(session, "chat_send");
  const allowTrace = hasCapability(session, "view_chat_trace");
  const canUseTerminal = hasCapability(session, "terminal_exec");
  const canUseDebug = hasCapability(session, "debug_exec");
  const canUseGit = hasCapability(session, "git_ops");
  const canViewPlugins = hasCapability(session, "view_plugins");
  const canRunPlugins = hasCapability(session, "run_plugins");
  const canUseInlineCompletion = hasCapability(session, "inline_completion");
  const canUseHostSettings = hasCapability(session, "admin_ops");
  const canManageBots = hasCapability(session, "manage_bots") || hasCapability(session, "admin_ops");
  const canCreateWorkdirDirectory = hasCapability(session, "create_workdir_directory") || canManageBots;
  const canRunUnsafeCli = hasCapability(session, "run_unsafe_cli") || hasCapability(session, "admin_ops");
  const canOpenAdminCenter = hasCapability(session, "admin_ops");
  const canManageEnvConfig = hasCapability(session, "admin_ops");
  // Everybody shares the results. Starting an evaluation or changing something takes its own right.
  const canViewBenchmarks = !isGuest(session);
  const canRunBenchmarks = canViewBenchmarks && hasCapability(session, "run_benchmarks") && hasCapability(session, "chat_send");
  const canManageRegisterCodes = hasCapability(session, "manage_register_codes");
  const displayBots = useMemo(() => buildDisplayBots(bots, unreadBots, botActivityOverrides), [botActivityOverrides, bots, unreadBots]);
  const botSummaryByAlias = useMemo(() => new Map(displayBots.map((bot) => [bot.alias, bot] as const)), [displayBots]);
  const hasUnreadOtherBots = useMemo(() => {
    if (unreadBots.length === 0) {
      return false;
    }
    const knownAliases = new Set(displayBots.map((bot) => bot.alias));
    return unreadBots.some((alias) => knownAliases.has(alias));
  }, [displayBots, unreadBots]);
  const effectiveLayoutMode = resolveEffectiveLayoutMode(viewMode, viewportWidth);
  const currentBotSummary = useMemo(() => {
    if (!currentBot) {
      return null;
    }
    return botSummaryByAlias.get(currentBot) || bots.find((bot) => bot.alias === currentBot) || null;
  }, [botSummaryByAlias, bots, currentBot]);
  const currentBotName = botDisplayName(currentBotSummary, currentBot || "");
  const remoteWorkspace = currentBotSummary?.remoteWorkspace;
  const canOperateCurrentBot = currentBotSummary?.canOperate !== false;
  const canUseSettings = canUseHostSettings || Boolean(currentBotSummary && canOperateCurrentBot);
  const canReadCurrentBotFiles = canOperateCurrentBot && hasCapability(session, "read_file_content");
  const canWriteCurrentBotFiles = canOperateCurrentBot && hasCapability(session, "write_files");
  const structureOnly = !canReadCurrentBotFiles;
  const canUseCurrentBotTerminal = canUseTerminal && canOperateCurrentBot;
  const chatDisabledReason = chatReadOnly
    ? "主机已关闭聊天，当前无法发送消息"
    : canOperateCurrentBot
      ? ""
      : "你无权限使用此智能体聊天";
  const terminalDisabledReason = !canUseTerminal
    ? "你无权限使用终端"
    : canUseCurrentBotTerminal
      ? ""
      : "你无权限使用此智能体终端";
  const accountKey = sessionAccountKey(session);
  // Registered before the unread effect below, so its reset for a new account runs first.
  const chatReadSync = useChatReadSync({
    client,
    accountKey,
    enabled: isLoggedIn,
    serverSupported: !isGuest(session),
    onState: (state) => updateUnreadBotsState(setUnreadBots, state),
  });
  const chatReadSyncMode = chatReadSync.mode;
  const flushChatReads = chatReadSync.flush;
  const gitWorkspaceIdentity = useMemo<GitWorkspaceIdentity | undefined>(() => currentBot
    ? {
      accountId: accountKey,
      botAlias: currentBot,
      root: remoteWorkspace?.root || currentBotSummary?.workingDir || "",
      connectionId: remoteWorkspace?.connectionId || "",
      platform: remoteWorkspace?.platform || "windows",
    }
    : undefined, [accountKey, currentBot, currentBotSummary?.workingDir, remoteWorkspace?.connectionId, remoteWorkspace?.platform, remoteWorkspace?.root]);
  const chatInstanceKey = chatInstanceKeyFor(accountKey, currentBot);
  const visibleChatBotAlias = currentBot
    && !showBotManager
    && !showAdminCenter
    && !showBenchmark
    && (
      effectiveLayoutMode === "desktop"
        ? (Boolean(remoteWorkspace) || desktopChatPaneVisible)
        : currentTab === "chat"
    )
    ? currentBot
    : null;
  visibleChatBotAliasRef.current = visibleChatBotAlias;

  function handleSelectBot(alias: string | null) {
    if (alias) {
      markBotRead(alias);
    }
    setCurrentBot(alias);
    setShowBotManager(false);
    setShowAdminCenter(false);
    setIsChatImmersive(false);
    setIsTerminalImmersive(false);
  }

  function commitBotSelection(alias: string | null) {
    handleSelectBot(alias);
  }

  function requestBotSelection(alias: string | null) {
    if (desktopHasDirtyTabs && (effectiveLayoutMode === "desktop" || remoteWorkspace)) {
      const confirmed = window.confirm("当前桌面工作台有未保存文件，切换智能体会丢失这些修改。确定继续吗？");
      if (!confirmed) {
        return false;
      }
    }
    commitBotSelection(alias);
    setCurrentTab("chat");
    return true;
  }

  function openBotSwitcher(anchorRect?: DOMRect) {
    setBotSwitcherAnchorRect(anchorRect || null);
    setShowSwitcher(true);
  }

  useEffect(() => {
    if (!showSwitcher || !isLoggedIn) return;
    let active = true;
    const stop = watchChatActivity(client, async () => {
      try {
        const next = await client.listBots({ includeArchived: canManageBots });
        if (active) setBots(next);
      } catch {
        // Keep the previous snapshot until the next refresh.
      }
    });
    return () => { active = false; stop(); };
  }, [showSwitcher, isLoggedIn, accountKey, canManageBots, client]);

  function closeBotSwitcher() {
    setShowSwitcher(false);
    setBotSwitcherAnchorRect(null);
  }

  function openAdminCenter() {
    setShowAdminCenter(true);
    setShowBotManager(false);
    setShowSwitcher(false);
    setIsChatImmersive(false);
    setIsTerminalImmersive(false);
  }

  function openBenchmark() {
    setShowBenchmark(true);
    closeBotSwitcher();
  }

  function openBotSettings(alias: string | null = currentBot) {
    if (!alias) return;
    setCurrentBot(alias);
    setCurrentTab("settings");
    setShowBotManager(false);
    setShowAdminCenter(false);
    setShowSwitcher(false);
    setIsChatImmersive(false);
    setIsTerminalImmersive(false);
  }

  async function refreshAnnouncements(nextClient = client, autoOpen = false) {
    try {
      const result = await nextClient.listAnnouncements();
      setAnnouncementState(result);
      if (autoOpen && !announcementAutoOpenedRef.current && result.hasUnseen && result.items.length > 0) {
        announcementAutoOpenedRef.current = true;
        setAnnouncementOpen(true);
      }
    } catch {
      setAnnouncementState(EMPTY_ANNOUNCEMENT_STATE);
    }
  }

  async function handleCloseAnnouncements(latestId: string) {
    setAnnouncementOpen(false);
    if (!latestId) {
      return;
    }
    try {
      const result = await client.markAnnouncementsSeen(latestId);
      setAnnouncementState(result);
    } catch {
      setAnnouncementState((current) => ({
        ...current,
        hasUnseen: false,
        lastSeenId: latestId,
      }));
    }
  }

  useEffect(() => {
    if (!isLoggedIn || bots.length > 0) {
      return;
    }
    client.listBots().then(setBots).catch(() => setBots([]));
  }, [bots.length, client, isLoggedIn]);

  const allowedTabs = useMemo(() => {
    const nextTabs: AppTab[] = ["chat", "files"];
    if (canUseDebug && !remoteWorkspace) {
      nextTabs.push("debug");
    }
    if (canUseTerminal) {
      nextTabs.push("terminal");
    }
    if (canUseGit) {
      nextTabs.push("git");
    }
    // Plugins read the local workspace only, as in the landscape activity bar.
    if (canViewPlugins && !remoteWorkspace) {
      nextTabs.push("plugins");
    }
    if (canUseSettings) {
      nextTabs.push("settings");
    }
    return nextTabs;
  }, [canUseDebug, canUseGit, canUseSettings, canUseTerminal, canViewPlugins, remoteWorkspace]);

  useEffect(() => {
    if (!isLoggedIn) {
      return;
    }
    if (!allowedTabs.includes(currentTab)) {
      setCurrentTab("chat");
      setIsChatImmersive(false);
      setIsTerminalImmersive(false);
    }
  }, [allowedTabs, currentTab, isLoggedIn]);

  useEffect(() => {
    storeViewMode(viewMode);
  }, [viewMode]);

  useEffect(() => {
    const handleResize = () => {
      setViewportWidth(readViewportWidth());
    };

    window.addEventListener("resize", handleResize);
    return () => {
      window.removeEventListener("resize", handleResize);
    };
  }, []);

  // Host details are only shown on the login page; read them once, when it first appears.
  const showsLoginScreen = !isLoggedIn && !restoringSession;
  useEffect(() => {
    if (!showsLoginScreen || hostInfoRequestedRef.current) {
      return;
    }
    hostInfoRequestedRef.current = true;
    client.getPublicHostInfo()
      .then(setPublicHostInfo)
      .catch(() => {
        // Let a later visit to the login page try again.
        hostInfoRequestedRef.current = false;
      });
  }, [client, showsLoginScreen]);

  useLayoutEffect(() => {
    if (!isLoggedIn && restoringSession) {
      // Neither the login theme nor its illustrations are needed until restoring fails.
      previewLastAccountAppearance();
      return;
    }
    bindSession(isLoggedIn && accountKey
      ? { key: accountKey, client, canManage: !isGuest(session) }
      : { key: "login", client, canManage: false, previewOnly: true });
  }, [accountKey, bindSession, client, isLoggedIn, previewLastAccountAppearance, restoringSession, session?.role]);

  useEffect(() => {
    persistChatEnterToSend(chatEnterToSend);
  }, [chatEnterToSend]);

  useEffect(() => {
    // Once logged in, BrowserTabStatus keeps the title.
    if (!isLoggedIn) document.title = APP_NAME;
  }, [isLoggedIn]);
  const browserTabPage: BrowserTabPage = showAdminCenter ? { title: "管理中心" }
    : showBenchmark ? { title: "模型评测" }
    : showBotManager || !currentBot ? { title: "智能体管理" }
      : currentTab === "terminal" ? { title: "终端" }
        : { title: currentBotName, botAlias: currentBot };

  useEffect(() => {
    if (canOpenAdminCenter || !showAdminCenter) {
      return;
    }
    setShowAdminCenter(false);
  }, [canOpenAdminCenter, showAdminCenter]);

  useEffect(() => {
    if (canManageBots || !showBotManager || !currentBot) {
      return;
    }
    setShowBotManager(false);
  }, [canManageBots, currentBot, showBotManager]);

  useEffect(() => {
    if (!isLoggedIn || bots.length === 0) {
      return;
    }

    if (showBotManager || showAdminCenter) {
      return;
    }

    const activeBots = bots.filter((bot) => isMainBot(bot) || bot.archived !== true);
    if (currentBot && activeBots.some((bot) => bot.alias === currentBot)) {
      return;
    }
    setCurrentBot(activeBots[0]?.alias || null);
  }, [accountKey, bots, currentBot, isLoggedIn, showAdminCenter, showBotManager]);

  useEffect(() => {
    const storedToken = readStoredToken();
    if (!storedToken && useMockClient) {
      return;
    }
    const nextClient = createWebBotClient();
    // Fetch the desktop workbench alongside the session check when a session is likely.
    if (
      (storedToken || readSessionHint() || isLoopbackHost())
      && resolveEffectiveLayoutMode(readStoredViewMode(), readViewportWidth()) === "desktop"
    ) {
      preloadDesktopWorkbench();
    }
    setLoginLoading(true);
    nextClient.restoreSession(storedToken)
      .then(async (nextSession) => {
        if (storedToken) {
          clearStoredToken();
        }
        const { bots: visibleBots, alias: restoredAlias } = await resolveVisibleBotSelection(nextClient, nextSession);
        setClient(nextClient);
        setSession(nextSession);
        setBots(visibleBots);
        setUnreadBots([]);
        setCurrentBot(restoredAlias || null);
        setShowBotManager(false);
        setShowAdminCenter(false);
        setMountedChatBots(restoredAlias ? [chatInstanceKeyFor(sessionAccountKey(nextSession), restoredAlias)] : []);
        setDesktopChatStatusByBot({});
        setLoginError("");
        setIsTerminalImmersive(false);
        storeSessionHint(true);
        void refreshAnnouncements(nextClient, true);
      })
      .catch(() => {
        storeSessionHint(false);
        if (storedToken) {
          clearStoredToken();
          setLoginError("本地登录已失效，请重登");
        }
      })
      .finally(() => {
        setLoginLoading(false);
        setRestoringSession(false);
      });
  }, [useMockClient]);

  async function handleLogin(input: { username: string; password: string; remember?: boolean }) {
    const nextClient = createWebBotClient();
    setLoginLoading(true);
    setLoginError("");
    try {
      const nextSession = await nextClient.login(input);
      const { bots: visibleBots, alias: restoredAlias } = await resolveVisibleBotSelection(nextClient, nextSession);
      setClient(nextClient);
      setSession(nextSession);
      setBots(visibleBots);
      setUnreadBots([]);
      setCurrentBot(restoredAlias || null);
      setShowBotManager(false);
      setShowAdminCenter(false);
      setMountedChatBots(restoredAlias ? [chatInstanceKeyFor(sessionAccountKey(nextSession), restoredAlias)] : []);
      setDesktopChatStatusByBot({});
      setIsTerminalImmersive(false);
      storeSessionHint(true);
      void refreshAnnouncements(nextClient, true);
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "登录失败");
    } finally {
      setLoginLoading(false);
    }
  }

  async function handleRegister(input: { username: string; password: string; registerCode: string; remember?: boolean }) {
    const nextClient = createWebBotClient();
    setLoginLoading(true);
    setLoginError("");
    try {
      const nextSession = await nextClient.register(input);
      clearInviteCodeFromLocation();
      const { bots: visibleBots, alias: restoredAlias } = await resolveVisibleBotSelection(nextClient, nextSession);
      setClient(nextClient);
      setSession(nextSession);
      setBots(visibleBots);
      setUnreadBots([]);
      setCurrentBot(restoredAlias || null);
      setShowBotManager(false);
      setShowAdminCenter(false);
      setMountedChatBots(restoredAlias ? [chatInstanceKeyFor(sessionAccountKey(nextSession), restoredAlias)] : []);
      setDesktopChatStatusByBot({});
      setIsTerminalImmersive(false);
      storeSessionHint(true);
      void refreshAnnouncements(nextClient, true);
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "注册失败");
    } finally {
      setLoginLoading(false);
    }
  }

  async function handleGuestLogin(input?: { remember?: boolean }) {
    const nextClient = createWebBotClient();
    setLoginLoading(true);
    setLoginError("");
    try {
      const nextSession = await nextClient.loginGuest();
      const { bots: visibleBots, alias: restoredAlias } = await resolveVisibleBotSelection(nextClient, nextSession);
      setClient(nextClient);
      setSession(nextSession);
      setBots(visibleBots);
      setUnreadBots([]);
      setCurrentBot(restoredAlias || null);
      setShowBotManager(false);
      setShowAdminCenter(false);
      setMountedChatBots(restoredAlias ? [chatInstanceKeyFor(sessionAccountKey(nextSession), restoredAlias)] : []);
      setDesktopChatStatusByBot({});
      setIsTerminalImmersive(false);
      storeSessionHint(true);
      void refreshAnnouncements(nextClient, true);
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "进入失败");
    } finally {
      setLoginLoading(false);
    }
  }

  function handleLogout() {
    void client.logout().catch(() => undefined);
    clearStoredToken();
    storeSessionHint(false);
    setClient(createWebBotClient());
    setSession(null);
    setCurrentBot(null);
    setShowBotManager(false);
    setShowAdminCenter(false);
    setCurrentTab("chat");
    setBots([]);
    setBotActivityOverrides({});
    setUnreadBots([]);
    setMountedChatBots([]);
    setDesktopChatStatusByBot({});
    setDesktopChatPaneVisible(true);
    setLoginError("");
    setIsChatImmersive(false);
    setIsTerminalImmersive(false);
    setAnnouncementState(EMPTY_ANNOUNCEMENT_STATE);
    setAnnouncementOpen(false);
    announcementAutoOpenedRef.current = false;
  }

  async function handleThemeChange(nextTheme: UiThemeName) {
    if (isLoggedIn && isGuest(session)) return;
    await selectTheme(nextTheme);
  }

  function handleChatEnterToSendChange(enabled: boolean) {
    setChatEnterToSend(enabled);
  }

  useEffect(() => {
    if (!currentBot) {
      return;
    }
    setMountedChatBots((prev) => updateMountedChatBots(prev, currentBot, accountKey));
  }, [accountKey, currentBot]);

  const sessionIsGuest = isGuest(session);
  useEffect(() => {
    // The host keeps the account's last opened Bot; guests share one account and keep none.
    if (!isLoggedIn || sessionIsGuest || !currentBot) return;
    void client.setCurrentBot?.(currentBot).catch(() => undefined);
  }, [client, currentBot, isLoggedIn, sessionIsGuest]);

  useEffect(() => {
    // Until the host's read state arrives, a new browser cannot tell which Bots were read.
    if (!isLoggedIn || !accountKey || chatReadSyncMode === "pending") {
      return;
    }
    const syncUnreadState = (acknowledgeVisibleBot = false) => {
      const readableAlias = acknowledgeVisibleBot
        && document.visibilityState !== "hidden"
        ? visibleChatBotAliasRef.current
        : null;
      updateUnreadBotsState(
        setUnreadBots,
        reconcileStoredChatUnread(
          accountKey,
          bots,
          readableAlias,
          { initialize: chatReadSyncMode !== "offline" },
        ),
      );
      void flushChatReads().catch(() => undefined);
    };
    syncUnreadState();
    const storagePrefix = chatUnreadStoragePrefix(accountKey);
    const handleStorage = (event: StorageEvent) => {
      if (event.key === null || event.key.startsWith(storagePrefix)) {
        syncUnreadState(true);
      }
    };
    const handleVisibilityChange = () => {
      if (document.visibilityState !== "hidden") {
        syncUnreadState(true);
      }
    };
    window.addEventListener("storage", handleStorage);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => {
      window.removeEventListener("storage", handleStorage);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, [accountKey, bots, chatReadSyncMode, flushChatReads, isLoggedIn]);

  function markBotUnread(alias: string, completedAt = "") {
    if (!accountKey) {
      setUnreadBots((prev) => (prev.includes(alias) ? prev : [...prev, alias]));
      return;
    }
    const state = completedAt
      ? recordStoredChatCompletion(accountKey, alias, completedAt, true)
      : markStoredChatUnread(accountKey, alias);
    updateUnreadBotsState(setUnreadBots, state);
  }

  function markBotRead(alias: string, completedAt = "") {
    if (!accountKey) {
      setUnreadBots((prev) => prev.filter((item) => item !== alias));
      return;
    }
    const state = completedAt
      ? recordStoredChatCompletion(accountKey, alias, completedAt, false)
      : markStoredChatRead(accountKey, alias);
    updateUnreadBotsState(setUnreadBots, state);
    void flushChatReads().catch(() => undefined);
  }

  function recordBotCompletion(alias: string, completedAt = "", unread = true) {
    if (unread) {
      markBotUnread(alias, completedAt);
    } else {
      markBotRead(alias, completedAt);
    }
  }

  async function clearAllUnread() {
    updateUnreadBotsState(setUnreadBots, markAllStoredChatsRead(accountKey));
    const results = await Promise.allSettled([
      flushChatReads(),
      announcementState.hasUnseen && announcementState.latestId
        ? client.markAnnouncementsSeen(announcementState.latestId).then(setAnnouncementState)
        : Promise.resolve(),
      hasCapability(session, "view_chat_history")
        ? client.listLanChatConversations().then(async (conversations) => {
            const reads = await Promise.allSettled(conversations
              .filter((conversation) => conversation.unreadCount > 0 && conversation.lastMessage)
              .map((conversation) => client.markLanChatRead(conversation.id, conversation.lastMessage!.seq)));
            setLanChatReadRevision((revision) => revision + 1);
            if (reads.some((result) => result.status === "rejected")) {
              throw new Error("成员聊天未读未能全部清除");
            }
          })
        : Promise.resolve(),
    ]);
    if (results.some((result) => result.status === "rejected")) {
      throw new Error("部分未读未能清除");
    }
  }

  function handleDesktopChatPaneVisibilityChange(visible: boolean) {
    const wasVisible = desktopChatPaneVisibleRef.current;
    desktopChatPaneVisibleRef.current = visible;
    setDesktopChatPaneVisible(visible);
    if (visible && !wasVisible && currentBot) {
      markBotRead(currentBot);
    }
  }

  function handleBotActivityChange(alias: string, activity: BotActivityChange) {
    if (botSummaryByAlias.get(alias)?.busyChatSessions !== undefined) return;
    setBotActivityOverrides((prev) => updateBotAgentActivityOverrides(prev, alias, activity));
  }

  const announcementButton = (
    <AnnouncementButton
      hasUnseen={announcementState.hasUnseen}
      onClick={() => {
        void refreshAnnouncements(client, false);
        setAnnouncementOpen(true);
      }}
    />
  );
  const clearUnreadButton = (
    <ClearUnreadButton
      key={accountKey}
      hasUnread={hasUnreadOtherBots || announcementState.hasUnseen || (effectiveLayoutMode === "desktop" && hasUnreadLanChat)}
      onClear={clearAllUnread}
    />
  );
  const announcementDialog = (
    <AnnouncementDialog
      open={announcementOpen}
      items={announcementState.items}
      latestId={announcementState.latestId}
      onClose={handleCloseAnnouncements}
    />
  );
  const notificationCenter = (
    <>
      <NotificationCenter
        client={client}
        enabled={isLoggedIn}
        currentBotAlias={currentBot}
        visibleChatBotAlias={visibleChatBotAlias}
        onUnreadBot={markBotUnread}
        onReadBot={markBotRead}
        onChatRead={chatReadSync.applyRemoteReads}
      />
      <BrowserTabStatus key={accountKey} client={client} page={browserTabPage} bots={bots} unreadBots={unreadBots} />
    </>
  );

  if (!isLoggedIn && restoringSession) {
    return <AppSplash />;
  }

  if (!isLoggedIn) {
    return (
      <LoginScreen
        onLogin={handleLogin}
        onRegister={handleRegister}
        onGuestLogin={handleGuestLogin}
        isLoading={loginLoading}
        error={loginError}
        hostInfo={publicHostInfo}
        themeName={themeName}
        onThemeChange={handleThemeChange}
      />
    );
  }

  if (showAdminCenter && canOpenAdminCenter) {
    return (
      <>
        <Suspense fallback={lazyFallback}>
          <AdminCenterScreen
            client={client}
            onClose={() => setShowAdminCenter(false)}
            initialBots={bots}
            onBotsChange={setBots}
            canManageRegisterCodes={canManageRegisterCodes}
            canManageEnvConfig={canManageEnvConfig}
            viewerCapabilities={session?.capabilities}
            viewerIsAdmin={session?.role === "admin" || Boolean(session?.isLocalAdmin)}
            currentBotAlias={currentBot}
            themeName={themeName}
            onThemeChange={handleThemeChange}
            chatEnterToSend={chatEnterToSend}
            onChatEnterToSendChange={handleChatEnterToSendChange}
          />
        </Suspense>
        {notificationCenter}
        {announcementDialog}
      </>
    );
  }

  if (showBotManager || !currentBot) {
    if (effectiveLayoutMode === "desktop") {
      return (
        <>
          <Suspense fallback={lazyFallback}>
            <DesktopBotManagerScreen
              client={client}
              currentAlias={currentBot}
              onSelect={handleSelectBot}
              onLogout={handleLogout}
              onBotsChange={setBots}
              canManage={canManageBots}
              canCreateWorkdirDirectory={canCreateWorkdirDirectory}
              canRunUnsafeCli={canRunUnsafeCli}
            />
          </Suspense>
          {notificationCenter}
          {announcementDialog}
        </>
      );
    }
    return (
      <>
        <Suspense fallback={lazyFallback}>
          <BotListScreen
            client={client}
            onSelect={handleSelectBot}
            onLogout={handleLogout}
            onOpenBotSettings={openBotSettings}
            onBotCreated={openBotSettings}
            onBotsChange={setBots}
            canManage={canManageBots}
            canCreateWorkdirDirectory={canCreateWorkdirDirectory}
            canRunUnsafeCli={canRunUnsafeCli}
          />
        </Suspense>
        {notificationCenter}
        {announcementDialog}
      </>
    );
  }

  const hideOuterChrome = (currentTab === "chat" && isChatImmersive)
    || (currentTab === "terminal" && isTerminalImmersive);
  let activeScreen: ReactNode = null;

  function renderDesktopChatStack(options: {
    requestPreview?: (path: string) => void;
    requestOpenFile?: (path: string) => void;
    onDraftTargetChange?: (target: ChatComposerHandle | null) => void;
    onInitialLoadSettled?: () => void;
    onTranscriptChange?: (transcript: ChatTranscript) => void;
    keepConnected?: boolean;
    currentVisible: boolean;
  }) {
    return (
      <div className="h-full">
        {mountedChatBots.map((instanceKey) => {
          const alias = chatAliasFromInstanceKey(instanceKey);
          return (
            <div key={`desktop-chat-${instanceKey}`} className={clsx("h-full", instanceKey === chatInstanceKey ? "block" : "hidden")}>
              <ChatScreen
                botAlias={alias}
                mobileLayout={false}
                accountId={accountKey}
                client={client}
                isVisible={instanceKey === chatInstanceKey && options.currentVisible}
                readOnly={chatReadOnly || !canOperateCurrentBot}
                disabledReason={chatDisabledReason}
                allowTrace={allowTrace}
                embedded
                enterToSend={chatEnterToSend}
                onOpenBotSettings={() => openBotSettings(alias)}
                onOpenGlobalPromptSettings={openAdminCenter}
                onRequestDesktopPreview={options.requestPreview}
                onRequestDesktopOpenFile={options.requestOpenFile}
                onDraftTargetChange={instanceKey === chatInstanceKey ? options.onDraftTargetChange : undefined}
                onInitialLoadSettled={instanceKey === chatInstanceKey ? options.onInitialLoadSettled : undefined}
                onTranscriptChange={instanceKey === chatInstanceKey ? options.onTranscriptChange : undefined}
                keepConnected={instanceKey === chatInstanceKey && options.keepConnected}
                onUnreadResult={recordBotCompletion}
                onBotActivityChange={handleBotActivityChange}
                onWorkbenchStatusChange={(status) => {
                  setDesktopChatStatusByBot((prev) => {
                    const currentStatus = prev[alias];
                    if (
                      currentStatus?.state === status.state
                      && currentStatus.processing === status.processing
                      && currentStatus.agentId === status.agentId
                      && currentStatus.workingDir === status.workingDir
                      && currentStatus.elapsedSeconds === status.elapsedSeconds
                      && currentStatus.lastError === status.lastError
                    ) {
                      return prev;
                    }
                    return {
                      ...prev,
                      [alias]: status,
                    };
                  });
                }}
              />
            </div>
          );
        })}
      </div>
    );
  }

  function renderMobileChat(open: (request: MobileFilePreviewRequest) => void, previewOpen: boolean) {
    return (
      <div className="absolute inset-0">
        {mountedChatBots.map((instanceKey) => {
          const alias = chatAliasFromInstanceKey(instanceKey);
          return (
            <div key={`chat-${instanceKey}`} className={clsx("h-full", instanceKey === chatInstanceKey ? "block" : "hidden")}>
              <ChatScreen
                botAlias={alias}
                mobileLayout
                onRequestMobilePreview={open}
                mobilePreviewOpen={previewOpen && instanceKey === chatInstanceKey}
                accountId={accountKey}
                client={client}
                isVisible={instanceKey === chatInstanceKey && currentTab === "chat"}
                readOnly={chatReadOnly || !canOperateCurrentBot}
                disabledReason={chatDisabledReason}
                allowTrace={allowTrace}
                enterToSend={chatEnterToSend}
                onOpenBotSettings={() => openBotSettings(alias)}
                onOpenGlobalPromptSettings={openAdminCenter}
                isImmersive={instanceKey === chatInstanceKey ? isChatImmersive : false}
                onToggleImmersive={instanceKey === chatInstanceKey
                  ? () => setIsChatImmersive((prev) => !prev)
                  : undefined}
                onUnreadResult={recordBotCompletion}
                onBotActivityChange={handleBotActivityChange}
              />
            </div>
          );
        })}
      </div>
    );
  }

  function renderMobileFiles(open: (request: MobileFilePreviewRequest) => void) {
    if (!currentBot) return null;
    return (
      <div className="absolute inset-0">
        <FilesScreen
          key={`files-${currentBot}`}
          onRequestMobilePreview={open}
          botAlias={currentBot}
          botName={currentBotName}
          client={client}
          remoteWorkspace={remoteWorkspace}
          reconnectRevision={remoteReconnectRevision}
          onDirtyChange={remoteWorkspace ? setDesktopHasDirtyTabs : undefined}
          structureOnly={structureOnly}
          canWriteFiles={canWriteCurrentBotFiles}
          canBrowseExternalPaths={!remoteWorkspace && hasCapability(session, "admin_ops") && canOperateCurrentBot}
          canOpenSystemFolder={!remoteWorkspace && Boolean(session?.isLocalAdmin) && hasCapability(session, "admin_ops") && canOperateCurrentBot}
          canUseInlineCompletion={!remoteWorkspace && canOperateCurrentBot && canUseInlineCompletion}
        />
      </div>
    );
  }

  function renderMobilePlugins(actions: MobilePluginPageActions) {
    if (!currentBot || !canViewPlugins || remoteWorkspace) return null;
    return (
      <div className="absolute inset-0">
        <PluginsScreen
          key={`plugins-${currentBot}`}
          client={client}
          botAlias={currentBot}
          canOperate={canOperateCurrentBot && canRunPlugins}
          onApplyHostEffects={actions.applyHostEffects}
          onOpenPluginView={actions.openPluginView}
        />
      </div>
    );
  }

  if (currentTab === "debug" && canUseDebug && !remoteWorkspace) {
    activeScreen = (
      <div className="absolute inset-0">
        <MobileDebugScreen
          authToken={session?.token || ""}
          botAlias={currentBot}
          client={client}
        />
      </div>
    );
  } else if (currentTab === "terminal" && canUseTerminal) {
    activeScreen = (
      <div className="absolute inset-0">
        <Suspense fallback={lazyFallback}>
          <TerminalScreen
            authToken={session?.token || ""}
            botAlias={currentBot}
            client={client}
            isVisible
            preferredWorkingDir={remoteWorkspace?.root || currentBotSummary?.workingDir || ""}
            remote={Boolean(remoteWorkspace)}
            themeName={themeName}
            isImmersive={isTerminalImmersive}
            disabledReason={terminalDisabledReason}
            onToggleImmersive={() => setIsTerminalImmersive((prev) => !prev)}
          />
        </Suspense>
      </div>
    );
  } else if (currentTab === "git" && canUseGit) {
    activeScreen = (
      <div className="absolute inset-0">
        <GitScreen
          key={`git-${currentBot}`}
          botAlias={currentBot}
          botName={currentBotName}
          client={client}
          remote={Boolean(remoteWorkspace)}
          workspaceIdentity={gitWorkspaceIdentity}
          reconnectRevision={remoteReconnectRevision}
          sessionCapabilities={session?.capabilities}
        />
      </div>
    );
  } else if (currentTab === "settings" && canUseSettings) {
    activeScreen = (
      <div className="absolute inset-0">
        <SettingsScreen
          key={`settings-${currentBot}`}
          botAlias={currentBot}
          client={client}
          onCliSwitched={() => setCurrentTab("chat")}
          sessionCapabilities={session?.capabilities}
        />
      </div>
    );
  }

  const switcher = showSwitcher ? (
    effectiveLayoutMode === "desktop" ? (
      <DesktopBotSwitcherPopover
        bots={displayBots}
        allBots={bots}
        currentAlias={currentBot}
        anchorRect={botSwitcherAnchorRect}
        onSelect={(alias) => {
          return requestBotSelection(alias);
        }}
        showManageButton={canManageBots}
        onManage={() => {
          setShowBotManager(true);
          setShowAdminCenter(false);
          closeBotSwitcher();
          setIsChatImmersive(false);
          setIsTerminalImmersive(false);
        }}
        showInviteManager={canOpenAdminCenter}
        inviteManagerActive={showAdminCenter}
        onOpenInviteManager={() => {
          openAdminCenter();
        }}
        onOpenBenchmark={canViewBenchmarks ? openBenchmark : undefined}
        onClose={closeBotSwitcher}
      />
    ) : (
      <BotSwitcherSheet
        bots={displayBots}
        allBots={bots}
        currentAlias={currentBot}
        onSelect={(alias) => {
          return requestBotSelection(alias);
        }}
        showManageButton={canManageBots}
        onManage={() => {
          setShowBotManager(true);
          setShowAdminCenter(false);
          closeBotSwitcher();
          setIsChatImmersive(false);
          setIsTerminalImmersive(false);
        }}
        showInviteManager={canOpenAdminCenter}
        inviteManagerActive={showAdminCenter}
        onOpenInviteManager={() => {
          openAdminCenter();
        }}
        onOpenBenchmark={canViewBenchmarks ? openBenchmark : undefined}
        onClose={closeBotSwitcher}
      />
    )
  ) : null;
  const benchmark = showBenchmark ? (
    <Suspense fallback={<div className="fixed inset-0 z-[60] bg-[var(--bg)]">{lazyFallback}</div>}>
      <BenchmarkScreen client={client} canRun={canRunBenchmarks} onClose={() => setShowBenchmark(false)} />
    </Suspense>
  ) : null;
  if (effectiveLayoutMode === "desktop") {
    return (
      <>
        <div className="contents" inert={showBenchmark}>
          <PersistentTerminalProvider client={client}>
            <Suspense fallback={lazyFallback}>
              <DesktopWorkbench
                authToken={session?.token || ""}
                accountId={accountKey}
                botAlias={currentBot}
                botName={currentBotName}
                remoteWorkspace={remoteWorkspace}
                client={client}
                structureOnly={structureOnly}
                canWriteFiles={canWriteCurrentBotFiles}
                gitWorkspaceIdentity={gitWorkspaceIdentity}
                reconnectRevision={remoteReconnectRevision}
                canBrowseExternalPaths={!remoteWorkspace && hasCapability(session, "admin_ops") && canOperateCurrentBot}
                canOpenSystemFolder={!remoteWorkspace && Boolean(session?.isLocalAdmin) && hasCapability(session, "admin_ops") && canOperateCurrentBot}
                canUseInlineCompletion={!remoteWorkspace && canOperateCurrentBot && canUseInlineCompletion}
                chatReadOnly={chatReadOnly || !canOperateCurrentBot}
                chatDisabledReason={chatDisabledReason}
                botCanOperate={canOperateCurrentBot}
                canManageRemoteConnection={canManageBots}
                terminalDisabledReason={terminalDisabledReason}
                allowTrace={allowTrace}
                allowCodeJump={!remoteWorkspace && !structureOnly && !isGuest(session)}
                themeName={themeName}
                chatEnterToSend={chatEnterToSend}
                sessionCapabilities={session?.capabilities}
                viewMode={viewMode}
                hasUnreadOtherBots={hasUnreadOtherBots}
                clearUnreadAction={clearUnreadButton}
                lanChatReadRevision={lanChatReadRevision}
                onLanChatUnreadChange={setHasUnreadLanChat}
                announcementAction={announcementButton}
                chatStatus={currentBot ? desktopChatStatusByBot[currentBot] : undefined}
                chatPaneContent={renderDesktopChatStack}
                deferRemoteFileTreeUntilChat
                onViewModeChange={setViewMode}
                onOpenBotSwitcher={(anchorRect) => {
                  void openBotSwitcher(anchorRect);
                }}
                onOpenBotManager={canManageBots
                  ? () => {
                      setShowBotManager(true);
                      setShowAdminCenter(false);
                      setShowSwitcher(false);
                      setIsChatImmersive(false);
                      setIsTerminalImmersive(false);
                    }
                  : undefined}
                onLogout={handleLogout}
                onDirtyTabsChange={setDesktopHasDirtyTabs}
                onChatPaneVisibilityChange={handleDesktopChatPaneVisibilityChange}
                onRemoteReconnect={() => setRemoteReconnectRevision((revision) => revision + 1)}
              />
            </Suspense>
          </PersistentTerminalProvider>
        </div>
        {benchmark}
        {switcher}
        {notificationCenter}
        {announcementDialog}
      </>
    );
  }

  return (
    <>
      <div className="contents" inert={showBenchmark}>
        <PersistentTerminalProvider client={client}>
          <MobileShell
            session={session}
            currentBot={currentBot}
            currentBotName={currentBotName}
            currentTab={currentTab}
            allowedTabs={allowedTabs}
            hideOuterChrome={hideOuterChrome}
            activeScreen={<Suspense fallback={lazyFallback}>{activeScreen}</Suspense>}
            renderChat={renderMobileChat}
            renderFiles={(open) => <Suspense fallback={lazyFallback}>{renderMobileFiles(open)}</Suspense>}
            renderPlugins={(actions) => <Suspense fallback={lazyFallback}>{renderMobilePlugins(actions)}</Suspense>}
            previewScope={{
              client,
              accountId: accountKey,
              botAlias: currentBot,
              workspace: remoteWorkspace?.root || currentBotSummary?.workingDir || "",
              remote: remoteWorkspace,
              canRead: Boolean(currentBotSummary) && canReadCurrentBotFiles,
              canWrite: canWriteCurrentBotFiles,
              canUsePlugins: canViewPlugins && canRunPlugins,
              canReadAbsolute: hasCapability(session, "admin_ops"),
            }}
            viewMode={viewMode}
            hasUnreadOtherBots={hasUnreadOtherBots}
            clearUnreadAction={clearUnreadButton}
            announcementAction={announcementButton}
            remoteAction={remoteWorkspace ? <RemoteSshMenu client={client} botAlias={currentBot} remote={remoteWorkspace} compact disabled={!canManageBots || !canOperateCurrentBot} onConnected={() => setRemoteReconnectRevision((revision) => revision + 1)} /> : undefined}
            onOpenBotSwitcher={() => {
              void openBotSwitcher();
            }}
            onViewModeChange={setViewMode}
            onTabChange={(tab) => {
              if (remoteWorkspace && desktopHasDirtyTabs && tab !== currentTab && !window.confirm("当前远程文件有未保存修改，确定离开？")) return;
              setCurrentTab(tab);
              if (tab === "chat" && currentBot) {
                markBotRead(currentBot);
              }
              if (tab !== "chat") {
                setIsChatImmersive(false);
              }
              if (tab !== "terminal") {
                setIsTerminalImmersive(false);
              }
            }}
          />
        </PersistentTerminalProvider>
      </div>
      {benchmark}
      {switcher}
      {notificationCenter}
      {announcementDialog}
    </>
  );
}
