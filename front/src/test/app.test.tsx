import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App, buildDisplayBots, sortBotsForSwitcher } from "../app/App";
import {
  chatUnreadStoragePrefix,
  markStoredChatRead,
  reconcileStoredChatUnread,
  recordStoredChatCompletion,
} from "../app/chatUnreadState";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type {
  BotSummary,
  NotificationSubscription,
  NotificationSubscriptionOptions,
  WebNotificationEvent,
} from "../services/types";

type MockNotificationClientPrototype = MockWebBotClient & {
  subscribeNotifications?: (
    onEvent: (event: WebNotificationEvent) => void,
    options?: NotificationSubscriptionOptions,
  ) => NotificationSubscription;
};

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

afterEach(() => {
  delete (MockWebBotClient.prototype as MockNotificationClientPrototype).subscribeNotifications;
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

test("bot switcher keeps main first and sorts idle running bots by latest answer", () => {
  const bot = (alias: string, lastAnswerCompletedAt: string): BotSummary => ({
    alias,
    cliType: "codex",
    status: "running",
    activityStatus: "idle",
    workingDir: `C:\\workspace\\${alias}`,
    lastActiveText: "运行中",
    lastAnswerCompletedAt,
  });

  expect(sortBotsForSwitcher([
    bot("zeta", "2026-07-20T08:00:00Z"),
    bot("main", "2026-07-19T08:00:00Z"),
    bot("alpha", "2026-07-20T09:00:00Z"),
  ]).map(({ alias }) => alias)).toEqual(["main", "alpha", "zeta"]);
});

test("main bot switcher hides archived non-main bots but keeps the main bot", () => {
  const bot = (alias: string, archived = false): BotSummary => ({
    alias,
    cliType: "codex",
    status: "offline",
    workingDir: `C:\\workspace\\${alias}`,
    lastActiveText: "离线",
    archived,
  });

  expect(
    buildDisplayBots([bot("main", true), bot("team2", true), bot("team3")], [], {})
      .map(({ alias }) => alias),
  ).toEqual(["main", "team3"]);
});

test("bot switcher counts running, stopped and archived bots separately", async () => {
  const user = userEvent.setup();
  const bot = (alias: string, overrides: Partial<BotSummary> = {}): BotSummary => ({
    alias,
    cliType: "codex",
    status: "running",
    workingDir: `C:\\workspace\\${alias}`,
    lastActiveText: "运行中",
    ...overrides,
  });
  const bots = [
    bot("main"),
    bot("busy", { status: "busy" }),
    bot("unread", { status: "unread" }),
    bot("stopped", { status: "unread", serviceStatus: "offline" }),
    bot("archived", { status: "offline", archived: true }),
  ];
  const listBots = vi.spyOn(MockWebBotClient.prototype, "listBots")
    .mockImplementation(async (options) => bots.filter((item) => options?.includeArchived || !item.archived));
  render(<App />);

  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  const switchButton = await screen.findByRole("button", { name: "main" });
  const closeAnnouncement = screen.queryByRole("button", { name: "关闭公告" });
  if (closeAnnouncement) {
    await user.click(closeAnnouncement);
  }
  await user.click(switchButton);

  const switcher = await screen.findByRole("dialog", { name: "智能体切换" });
  expect(await within(switcher).findByText("在线 3 / 离线 1 / 归档 1")).toBeInTheDocument();
  expect(listBots).toHaveBeenCalledWith({ includeArchived: true });
  expect(within(switcher).queryByRole("button", { name: /archived/ })).not.toBeInTheDocument();
});

test("restores the current bot unread after login until it is explicitly opened", async () => {
  const user = userEvent.setup();
  reconcileStoredChatUnread("member", [
    { alias: "main", lastAnswerTerminalAt: "2026-08-27T01:00:00Z" },
  ]);
  const originalListBots = MockWebBotClient.prototype.listBots;
  vi.spyOn(MockWebBotClient.prototype, "listBots").mockImplementation(async function (this: MockWebBotClient) {
    const bots = await originalListBots.call(this);
    return bots.map((bot) => bot.alias === "main"
      ? {
          ...bot,
          lastAnswerTerminalAt: "2026-08-27T01:10:00Z",
        }
      : bot);
  });
  render(<App />);

  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));

  expect(await screen.findByTestId("bot-switcher-unread-indicator")).toBeInTheDocument();
  const closeAnnouncement = screen.queryByRole("button", { name: "关闭公告" });
  if (closeAnnouncement) {
    await user.click(closeAnnouncement);
  }
  await user.click(screen.getByRole("button", { name: "main" }));
  const switcher = await screen.findByRole("dialog", { name: "智能体切换" });
  expect(within(switcher).getByText("未读")).toBeInTheDocument();
  await user.click(within(switcher).getByRole("button", { name: /main/ }));
  await waitFor(() => expect(screen.queryByTestId("bot-switcher-unread-indicator")).not.toBeInTheDocument());
});

test("a visible current-bot completion clears a stale red dot", async () => {
  const user = userEvent.setup();
  let emitNotification: ((event: WebNotificationEvent) => void) | null = null;
  recordStoredChatCompletion("member", "main", "2026-08-27T01:00:00Z", true);
  (MockWebBotClient.prototype as MockNotificationClientPrototype).subscribeNotifications = function (
    onEvent: (event: WebNotificationEvent) => void,
    options?: NotificationSubscriptionOptions,
  ): NotificationSubscription {
    emitNotification = onEvent;
    options?.onStatus?.("open");
    return { close: vi.fn(), sendPresenceUpdate: vi.fn() };
  };
  render(<App />);

  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  expect(await screen.findByTestId("bot-switcher-unread-indicator")).toBeInTheDocument();
  await waitFor(() => expect(emitNotification).toBeTruthy());

  act(() => emitNotification?.({
    type: "chat_completed",
    id: "visible-current-completion",
    dedupeKey: "visible-current-completion",
    botAlias: "main",
    agentId: "main",
    conversationId: "conversation-1",
    status: "success",
    title: "聊天已完成",
    preview: "回复完成",
    completedAt: "2026-08-27T01:10:00Z",
  }));

  await waitFor(() => expect(screen.queryByTestId("bot-switcher-unread-indicator")).not.toBeInTheDocument());
});

test("returning to a hidden current-bot page acknowledges its unread completion", async () => {
  const user = userEvent.setup();
  let emitNotification: ((event: WebNotificationEvent) => void) | null = null;
  (MockWebBotClient.prototype as MockNotificationClientPrototype).subscribeNotifications = function (
    onEvent: (event: WebNotificationEvent) => void,
    options?: NotificationSubscriptionOptions,
  ): NotificationSubscription {
    emitNotification = onEvent;
    options?.onStatus?.("open");
    return { close: vi.fn(), sendPresenceUpdate: vi.fn() };
  };
  render(<App />);

  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  await waitFor(() => expect(emitNotification).toBeTruthy());

  let visibilityState: DocumentVisibilityState = "hidden";
  const originalVisibility = Object.getOwnPropertyDescriptor(document, "visibilityState");
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    get: () => visibilityState,
  });
  try {
    act(() => emitNotification?.({
      type: "chat_completed",
      id: "hidden-current-completion",
      dedupeKey: "hidden-current-completion",
      botAlias: "main",
      agentId: "main",
      conversationId: "conversation-1",
      status: "success",
      title: "聊天已完成",
      preview: "回复完成",
      completedAt: "2026-08-27T01:10:05Z",
      terminalAt: "2026-08-27T01:10:00Z",
    }));
    expect(await screen.findByTestId("bot-switcher-unread-indicator")).toBeInTheDocument();

    visibilityState = "visible";
    act(() => document.dispatchEvent(new Event("visibilitychange")));
    await waitFor(() => expect(screen.queryByTestId("bot-switcher-unread-indicator")).not.toBeInTheDocument());
  } finally {
    if (originalVisibility) {
      Object.defineProperty(document, "visibilityState", originalVisibility);
    } else {
      delete (document as Document & { visibilityState?: DocumentVisibilityState }).visibilityState;
    }
  }
});

test("synchronizes unread and read watermarks written by another browser tab", async () => {
  const user = userEvent.setup();
  render(<App />);

  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  await screen.findByRole("button", { name: "聊天" });

  recordStoredChatCompletion("member", "team2", "2026-08-27T01:10:00Z", true);
  act(() => window.dispatchEvent(new StorageEvent("storage", {
    key: `${chatUnreadStoragePrefix("member")}terminal:team2:remote`,
  })));
  expect(await screen.findByTestId("bot-switcher-unread-indicator")).toBeInTheDocument();

  markStoredChatRead("member", "team2");
  act(() => window.dispatchEvent(new StorageEvent("storage", {
    key: `${chatUnreadStoragePrefix("member")}read:team2:remote`,
  })));
  await waitFor(() => expect(screen.queryByTestId("bot-switcher-unread-indicator")).not.toBeInTheDocument());
});

function withBotTerminals(terminals: Record<string, string>) {
  const originalListBots = MockWebBotClient.prototype.listBots;
  vi.spyOn(MockWebBotClient.prototype, "listBots").mockImplementation(async function (this: MockWebBotClient, options) {
    const bots = await originalListBots.call(this, options);
    return bots.map((bot) => terminals[bot.alias] ? { ...bot, lastAnswerTerminalAt: terminals[bot.alias] } : bot);
  });
}

async function loginAsMember(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
}

test("a new browser takes the account's unread state from the host instead of marking everything read", async () => {
  const user = userEvent.setup();
  let emitNotification: ((event: WebNotificationEvent) => void) | null = null;
  (MockWebBotClient.prototype as MockNotificationClientPrototype).subscribeNotifications = function (
    onEvent: (event: WebNotificationEvent) => void,
    options?: NotificationSubscriptionOptions,
  ): NotificationSubscription {
    emitNotification = onEvent;
    options?.onStatus?.("open");
    return { close: vi.fn(), sendPresenceUpdate: vi.fn() };
  };
  withBotTerminals({ main: "2026-08-27T01:00:00Z", team2: "2026-08-27T01:10:00Z" });
  // Another device read main but not the newer team2 answer.
  vi.spyOn(MockWebBotClient.prototype, "getChatReadState").mockResolvedValue({
    initialized: true,
    reads: { main: "2026-08-27T01:00:00Z", team2: "2026-08-27T01:00:00Z" },
  });
  const markChatRead = vi.spyOn(MockWebBotClient.prototype, "markChatRead");
  render(<App />);
  await loginAsMember(user);

  expect(await screen.findByTestId("bot-switcher-unread-indicator")).toBeInTheDocument();
  expect(markChatRead).not.toHaveBeenCalled();

  // Reading team2 on the other device reaches this page through the notifications socket.
  await waitFor(() => expect(emitNotification).toBeTruthy());
  act(() => emitNotification?.({ type: "chat_read", reads: { team2: "2026-08-27T01:10:00Z" } }));
  await waitFor(() => expect(screen.queryByTestId("bot-switcher-unread-indicator")).not.toBeInTheDocument());
});

test("reads in this browser are stored on the host, which never takes an older watermark", async () => {
  const user = userEvent.setup();
  // This browser last saw main at 01:00; the host already knows it was read through 01:05.
  reconcileStoredChatUnread("member", [{ alias: "main", lastAnswerTerminalAt: "2026-08-27T01:00:00Z" }]);
  withBotTerminals({ main: "2026-08-27T01:10:00Z" });
  vi.spyOn(MockWebBotClient.prototype, "getChatReadState").mockResolvedValue({
    initialized: true,
    reads: { main: "2026-08-27T01:05:00Z" },
  });
  const markChatRead = vi.spyOn(MockWebBotClient.prototype, "markChatRead");
  render(<App />);
  await loginAsMember(user);

  expect(await screen.findByTestId("bot-switcher-unread-indicator")).toBeInTheDocument();
  expect(markChatRead).not.toHaveBeenCalled();
  const closeAnnouncement = screen.queryByRole("button", { name: "关闭公告" });
  if (closeAnnouncement) {
    await user.click(closeAnnouncement);
  }
  await user.click(screen.getByRole("button", { name: "清除全部未读" }));

  await waitFor(() => expect(markChatRead).toHaveBeenCalledWith({ main: "2026-08-27T01:10:00Z" }));
  await waitFor(() => expect(screen.queryByTestId("bot-switcher-unread-indicator")).not.toBeInTheDocument());
});

test("opening the desktop chat pane acknowledges that bot unread", async () => {
  localStorage.setItem("web-view-mode", "desktop");
  const user = userEvent.setup();
  let emitNotification: ((event: WebNotificationEvent) => void) | null = null;
  (MockWebBotClient.prototype as MockNotificationClientPrototype).subscribeNotifications = function (
    onEvent: (event: WebNotificationEvent) => void,
    options?: NotificationSubscriptionOptions,
  ): NotificationSubscription {
    emitNotification = onEvent;
    options?.onStatus?.("open");
    return { close: vi.fn(), sendPresenceUpdate: vi.fn() };
  };
  render(<App />);

  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  const closeAnnouncement = screen.queryByRole("button", { name: "关闭公告" });
  if (closeAnnouncement) {
    await user.click(closeAnnouncement);
  }
  await user.click(await screen.findByRole("button", { name: "隐藏聊天" }));
  await waitFor(() => expect(emitNotification).toBeTruthy());

  act(() => emitNotification?.({
    type: "chat_completed",
    id: "desktop-hidden-chat",
    dedupeKey: "desktop-hidden-chat",
    botAlias: "main",
    agentId: "main",
    conversationId: "conversation-1",
    status: "success",
    title: "聊天已完成",
    preview: "回复完成",
    completedAt: "2026-08-27T01:10:05Z",
    terminalAt: "2026-08-27T01:10:00Z",
  }));
  expect(await screen.findByTestId("bot-switcher-unread-indicator")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "显示聊天" }));
  await waitFor(() => expect(screen.queryByTestId("bot-switcher-unread-indicator")).not.toBeInTheDocument());
});

test("guest session exposes browsing but withholds member and admin entry points", async () => {
  const user = userEvent.setup();
  const listBots = vi.spyOn(MockWebBotClient.prototype, "listBots");
  render(<App />);

  await user.click(screen.getByRole("button", { name: "以 guest 进入" }));

  expect(await screen.findByRole("button", { name: "聊天" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "文件" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "设置" })).not.toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "main" }));
  expect(await screen.findByRole("dialog", { name: "智能体切换" })).toBeInTheDocument();
  expect(listBots).toHaveBeenCalledWith({ includeArchived: false });
  expect(listBots).not.toHaveBeenCalledWith({ includeArchived: true });
  expect(screen.queryByRole("button", { name: "智能体管理" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "模型评测" })).not.toBeInTheDocument();
});

test("a remote desktop opens chat history before requesting the file tree", async () => {
  localStorage.setItem("web-view-mode", "desktop");
  const remoteWorkspace = { connectionId: "ssh-1", host: "linux.test", port: 22, username: "dev", root: "/srv/project", hostKeyFingerprint: "SHA256:test" };
  vi.spyOn(MockWebBotClient.prototype, "listBots").mockResolvedValue([{
    alias: "main", cliType: "codex", status: "running", workingDir: "C:/control", lastActiveText: "", remoteWorkspace,
  }]);
  let finishHistory!: () => void;
  const history = vi.spyOn(MockWebBotClient.prototype, "listMessages").mockImplementation(() => new Promise((resolve) => {
    finishHistory = () => resolve({ items: [{
      id: "saved-reply", role: "assistant", text: "上次远程会话的回复", createdAt: "2026-08-27T01:10:00Z", state: "done",
    }] });
  }));
  let finishListing!: () => void;
  const files = vi.spyOn(MockWebBotClient.prototype, "listFiles").mockImplementation(() => new Promise((resolve) => {
    finishListing = () => resolve({ workingDir: remoteWorkspace.root, entries: [{ name: "remote.txt", isDir: false }] });
  }));
  const user = userEvent.setup();
  render(<App />);
  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));

  await waitFor(() => expect(history).toHaveBeenCalledWith("main"));
  expect(files).not.toHaveBeenCalled();
  await act(async () => finishHistory());
  await waitFor(() => expect(screen.getByText("上次远程会话的回复")).toBeVisible());
  await waitFor(() => expect(files).toHaveBeenCalledTimes(1));
  await act(async () => finishListing());
  expect(await screen.findByRole("button", { name: "打开 remote.txt" })).toBeVisible();
});

test("mobile remote workspace exposes Files and Git with the remote Git request boundary", async () => {
  localStorage.setItem("web-view-mode", "mobile");
  const user = userEvent.setup();
  const remoteWorkspace = { connectionId: "ssh-1", host: "linux.test", port: 22, username: "dev", root: "/srv/project", hostKeyFingerprint: "SHA256:test" };
  const listBots = MockWebBotClient.prototype.listBots;
  vi.spyOn(MockWebBotClient.prototype, "listBots").mockImplementation(async function (this: MockWebBotClient) {
    return (await listBots.call(this)).map((bot) => ({ ...bot, remoteWorkspace }));
  });
  const getBotOverview = MockWebBotClient.prototype.getBotOverview;
  vi.spyOn(MockWebBotClient.prototype, "getBotOverview").mockImplementation(async function (this: MockWebBotClient, alias) {
    return { ...await getBotOverview.call(this, alias), remoteWorkspace };
  });
  const git = vi.spyOn(MockWebBotClient.prototype, "getGitOverview");
  const graph = vi.spyOn(MockWebBotClient.prototype, "getGitCommitGraph");
  render(<App />);
  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  const closeAnnouncement = screen.queryByRole("button", { name: "关闭公告" });
  if (closeAnnouncement) await user.click(closeAnnouncement);
  await screen.findByRole("button", { name: "SSH 连接" });
  expect(screen.getByRole("button", { name: "文件" })).toBeInTheDocument();
  expect(within(screen.getByLabelText("主导航")).queryByText("插件")).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Git" }));
  expect(await screen.findByRole("heading", { name: "提交图" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "最近提交" })).not.toBeInTheDocument();
  expect(git).toHaveBeenCalledWith("main");
  expect(graph).toHaveBeenCalledWith("main", expect.objectContaining({ scope: "all" }));
  await user.click(screen.getByRole("button", { name: "文件" }));
  expect(await screen.findByRole("button", { name: "Home" })).toBeInTheDocument();
});

test.each([true, false])("portrait Plugins tab opens catalog views full-page, or is read-only without run_plugins (%s)", async (canRun) => {
  localStorage.setItem("web-view-mode", "mobile");
  vi.spyOn(window.history, "pushState").mockImplementation(() => undefined);
  const originalLogin = MockWebBotClient.prototype.login;
  vi.spyOn(MockWebBotClient.prototype, "login").mockImplementation(
    async function (this: MockWebBotClient, input: { username: string; password: string } | string) {
      const session = await originalLogin.call(this, input);
      return canRun ? session : { ...session, capabilities: session.capabilities.filter((capability) => capability !== "run_plugins") };
    },
  );
  const user = userEvent.setup();
  render(<App />);
  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  const closeAnnouncement = screen.queryByRole("button", { name: "关闭公告" });
  if (closeAnnouncement) await user.click(closeAnnouncement);

  await user.click(within(await screen.findByRole("navigation", { name: "主导航" })).getByRole("button", { name: "插件" }));
  const timing = within(await screen.findByTestId("plugin-catalog-item-rtl-hierarchy")).getByRole("button", { name: "打开 Timing" });
  if (!canRun) {
    expect(screen.getByText(/^只读：/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "安装插件" })).toBeDisabled();
    expect(timing).toBeDisabled();
    return;
  }
  await user.click(timing);
  const view = await screen.findByRole("region", { name: "插件视图 timing.rpt" });
  expect(screen.getByTestId("plugins-catalog").closest("[inert]")).not.toBeNull();
  await user.click(within(view).getByRole("button", { name: "返回" }));
  expect(screen.queryByRole("region", { name: "插件视图 timing.rpt" })).not.toBeInTheDocument();
  expect(screen.getByTestId("plugins-catalog").closest("[inert]")).toBeNull();
});

test.each([["127.0.0.1", true], ["member", false]])("the evaluation page lies over the workbench, and only some accounts may run evaluations (%s)", async (account, allowed) => {
  const user = userEvent.setup();
  render(<App />);
  await user.type(screen.getByLabelText("访问口令"), account);
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  const switchButton = await screen.findByRole("button", { name: "main" });
  const closeAnnouncement = screen.queryByRole("button", { name: "关闭公告" });
  if (closeAnnouncement) await user.click(closeAnnouncement);
  const composer = await screen.findByPlaceholderText(/^输入消息/);
  await user.type(composer, "还没发送");
  await user.click(switchButton);
  const switcher = within(await screen.findByRole("dialog", { name: "智能体切换" }));
  await user.click(switcher.getByRole("button", { name: "模型评测" }));

  const page = within(await screen.findByRole("dialog", { name: "模型评测" }));
  expect(composer.closest("[inert]")).not.toBeNull();
  expect(page.queryAllByRole("button", { name: "新评测" })).toHaveLength(allowed ? 1 : 0);
  await user.click(page.getByRole("button", { name: "返回" }));
  expect(screen.queryByRole("dialog", { name: "模型评测" })).not.toBeInTheDocument();
  expect(composer.closest("[inert]")).toBeNull();
  expect(composer).toHaveValue("还没发送");
});

test("without unsafe CLI permission, create form disables bypass and submits false", async () => {
  const user = userEvent.setup();
  const originalLogin = MockWebBotClient.prototype.login;
  const addBot = vi.spyOn(MockWebBotClient.prototype, "addBot");
  vi.spyOn(MockWebBotClient.prototype, "login").mockImplementation(
    async function (this: MockWebBotClient, input: { username: string; password: string } | string) {
      const session = await originalLogin.call(this, input);
      return {
        ...session,
        capabilities: session.capabilities.filter((capability) => capability !== "admin_ops" && capability !== "run_unsafe_cli"),
      };
    },
  );
  render(<App />);

  await user.type(screen.getByLabelText("访问口令"), "member");
  await user.type(screen.getByLabelText("密码"), "password");
  await user.click(screen.getByRole("button", { name: "登录" }));
  await user.click(await screen.findByRole("button", { name: "main" }));
  await user.click(await screen.findByRole("button", { name: "智能体管理" }));

  const bypassToggle = await screen.findByLabelText("新智能体默认绕过审批和沙箱");
  expect(bypassToggle).toBeDisabled();
  expect(bypassToggle).not.toBeChecked();

  await user.type(screen.getByLabelText("新智能体别名"), "no-unsafe");
  await user.type(screen.getByLabelText("新智能体工作目录"), "C:\\workspace\\no-unsafe");
  await user.click(screen.getByRole("button", { name: "创建智能体" }));

  await waitFor(() => expect(addBot).toHaveBeenCalledWith(expect.objectContaining({
    alias: "no-unsafe",
    bypassApprovalAndSandbox: false,
  })));
});

test("a stored session shows a splash instead of the login form and never asks for host details", async () => {
  sessionStorage.setItem("web-session-token", "stored-token");
  const hostInfo = vi.spyOn(MockWebBotClient.prototype, "getPublicHostInfo");
  let finishRestore: () => void = () => undefined;
  const originalRestore = MockWebBotClient.prototype.restoreSession;
  vi.spyOn(MockWebBotClient.prototype, "restoreSession").mockImplementation(function (this: MockWebBotClient) {
    return new Promise((resolve) => {
      finishRestore = () => resolve(originalRestore.call(this));
    });
  });
  render(<App />);

  expect(screen.getByRole("status", { name: "正在恢复登录" })).toBeInTheDocument();
  expect(screen.queryByLabelText("访问口令")).not.toBeInTheDocument();
  await act(async () => finishRestore());

  expect(await screen.findByRole("button", { name: "聊天" })).toBeInTheDocument();
  expect(screen.queryByRole("status", { name: "正在恢复登录" })).not.toBeInTheDocument();
  expect(hostInfo).not.toHaveBeenCalled();
});

test("a reload reopens the Bot the host recorded for the account and records each switch", async () => {
  const user = userEvent.setup();
  sessionStorage.setItem("web-session-token", "stored-token");
  const originalRestore = MockWebBotClient.prototype.restoreSession;
  vi.spyOn(MockWebBotClient.prototype, "restoreSession").mockImplementation(async function (this: MockWebBotClient) {
    return { ...(await originalRestore.call(this)), currentBotAlias: "team2" };
  });
  const record = vi.spyOn(MockWebBotClient.prototype, "setCurrentBot");
  render(<App />);

  const switcherButton = await screen.findByRole("button", { name: "team2" });
  const closeAnnouncement = screen.queryByRole("button", { name: "关闭公告" });
  if (closeAnnouncement) {
    await user.click(closeAnnouncement);
  }
  await user.click(switcherButton);
  const switcher = await screen.findByRole("dialog", { name: "智能体切换" });
  await user.click(within(switcher).getByRole("button", { name: /main/ }));
  await waitFor(() => expect(record).toHaveBeenLastCalledWith("main"));
});

test("a failed restore falls back to the login page, which reads host details once", async () => {
  sessionStorage.setItem("web-session-token", "expired-token");
  const hostInfo = vi.spyOn(MockWebBotClient.prototype, "getPublicHostInfo");
  vi.spyOn(MockWebBotClient.prototype, "restoreSession").mockRejectedValue(new Error("expired"));
  render(<App />);

  expect(await screen.findByLabelText("访问口令")).toBeInTheDocument();
  expect(screen.getByText("本地登录已失效，请重登")).toBeInTheDocument();
  await waitFor(() => expect(hostInfo).toHaveBeenCalledTimes(1));
  expect(sessionStorage.getItem("web-session-token")).toBeNull();
});

test("a sign-up link opens registration with its invite code and drops the code after registering", async () => {
  const user = userEvent.setup();
  const register = vi.spyOn(MockWebBotClient.prototype, "register");
  window.history.replaceState(null, "", "/node/demo/?invite=INV-001&lang=zh#top");
  try {
    render(<App />);

    expect(await screen.findByRole("tab", { name: "注册" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("注册码")).toHaveValue("INV-001");
    await user.type(screen.getByLabelText("用户名"), "carol");
    await user.type(screen.getByLabelText("密码"), "secret-pass");
    await user.click(screen.getByRole("button", { name: "注册并登录" }));

    await waitFor(() => expect(register).toHaveBeenCalledWith(expect.objectContaining({ registerCode: "INV-001" })));
    await waitFor(() => expect(`${window.location.pathname}${window.location.search}${window.location.hash}`)
      .toBe("/node/demo/?lang=zh#top"));
  } finally {
    window.history.replaceState(null, "", "/");
  }
});
