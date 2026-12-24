import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { AgentProvidersPanel } from "../components/agents/AgentProvidersPanel";
import { ChatFailureActions } from "../components/ChatFailureActions";
import type { AgentAccount, AgentProviderHealth, AgentProviderOverview } from "../services/agentProviders";
import { MockWebBotClient } from "../services/mockWebBotClient";
import { WebApiClientError, type ChatTurnFailure, type CliParamsPayload } from "../services/types";

type Row = { text: string; isWrapped?: boolean };
const terminal = vi.hoisted(() => ({
  rows: [] as Row[], written: () => {}, ownerId: "", sent: [] as string[], disposed: 0,
}));

vi.mock("../services/terminalSession", () => ({
  createTerminalSession: (_container: HTMLElement, options: { ownerId: string; onOpen?: () => void }) => {
    terminal.ownerId = options.ownerId;
    return {
      term: {
        onWriteParsed: (listener: () => void) => {
          terminal.written = listener;
          return { dispose: () => {} };
        },
        buffer: {
          active: {
            get length() { return terminal.rows.length; },
            getLine: (index: number) => ({
              isWrapped: Boolean(terminal.rows[index].isWrapped), translateToString: () => terminal.rows[index].text,
            }),
          },
        },
      },
      connect: () => options.onOpen?.(),
      fit: () => null,
      sendText: (text: string) => { terminal.sent.push(text); },
      dispose: () => { terminal.disposed += 1; },
    };
  },
}));

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Object.assign(terminal, { rows: [], sent: [], ownerId: "", disposed: 0 });
});

function agentOf(overview: AgentProviderOverview, id: string) {
  const agent = overview.agents.find((item) => item.id === id);
  if (!agent) throw new Error(`no agent ${id}`);
  return agent;
}

async function openPage(change?: (overview: AgentProviderOverview) => AgentProviderOverview, missing = "") {
  const client = new MockWebBotClient();
  if (missing) client.agentProviders.uninstall(missing);
  if (change) client.agentProviders.replace(change);
  render(<AgentProvidersPanel client={client} refreshKey={0} />);
  await screen.findByRole("radiogroup", { name: "Codex" });
  const rows = (agent: string) => within(screen.getByRole("radiogroup", { name: agent }));
  return { client, rows, user: userEvent.setup() };
}

test("one click makes another service the default, and the agent's own configuration stays within reach", async () => {
  const { client, rows, user } = await openPage((overview) => {
    agentOf(overview, "deepseek").default = { provider: "", label: "mine.example", model: "v4" };
    return overview;
  });

  expect(rows("Codex").getByRole("radio", { name: /^ChatGPT 账号\s?额度用尽/ })).toBeChecked();
  await user.click(rows("Codex").getByRole("radio", { name: /^RNN Code\s?gpt-6\.2-sol\s?可用/ }));
  await waitFor(() => expect(agentOf(client.agentProviders.overview(), "codex").default?.provider).toBe("rnncode"));
  expect(rows("Codex").getByRole("radio", { name: /^RNN Code/ })).toBeChecked();

  vi.spyOn(client, "setAgentDefaultProvider").mockImplementationOnce(async (agent, provider) => ({
    ...client.agentProviders.setDefault(agent, provider), problems: { deepseek: "无法保存 app_settings.json" },
  }));
  await user.click(rows("DeepSeek Harness").getByRole("radio", { name: /^DeepSeek/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("DeepSeek Harness：无法保存 app_settings.json");
  const own = await waitFor(() => {
    const radio = rows("DeepSeek Harness").getByRole("radio", { name: /^mine\.example\s?v4\s?原有配置/ });
    expect(radio).toBeEnabled();
    expect(radio).not.toBeChecked();
    return radio;
  });
  await user.click(own);
  await waitFor(() => expect(own).toBeChecked());
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("a service is added from a key alone, and a refused key keeps the form", async () => {
  const { client, rows, user } = await openPage();
  await user.click(screen.getByRole("button", { name: "添加" }));
  await user.click(within(screen.getByRole("group", { name: "供应商" })).getByRole("button", { name: "智谱 GLM" }));
  expect(screen.getByLabelText("API Key")).toHaveFocus();
  await user.keyboard("wrong{Enter}");
  expect(await screen.findByRole("alert")).toHaveTextContent("服务商拒绝了这个 API Key");

  await user.clear(screen.getByLabelText("API Key"));
  await user.type(screen.getByLabelText("API Key"), "sk-right-key-77ab");
  await user.click(screen.getByRole("button", { name: "下一步" }));
  const dialog = within(await screen.findByRole("dialog", { name: "添加 智谱 GLM" }));
  // Everything that can use it is chosen beforehand.
  await user.click(dialog.getByRole("checkbox", { name: "Codex" }));
  await user.selectOptions(dialog.getByLabelText("Claude Code 的模型"), "glm-5.3-flash");
  const create = vi.spyOn(client, "createAgentProvider");
  await user.click(dialog.getByRole("button", { name: "添加" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(create).toHaveBeenCalledWith(expect.objectContaining({
    preset: "glm", key: "sk-right-key-77ab", agents: ["claude", "opencode", "deepseek"],
  }));
  expect(rows("Claude Code").getByRole("radio", { name: /^智谱 GLM\s?glm-5\.3-flash/ })).toBeInTheDocument();
  expect(rows("Codex").queryByRole("radio", { name: /^智谱 GLM/ })).not.toBeInTheDocument();
  expect(document.body.innerHTML).not.toContain("sk-right-key");
});

test("editing sends the key only when a new one was typed, and names agents that could not be written", async () => {
  const { client, user } = await openPage();
  const update = vi.spyOn(client, "updateAgentProvider");
  const setAgents = vi.spyOn(client, "setAgentProviderAgents").mockImplementation(async (id, agents) => ({
    ...client.agentProviders.setAgents(id, agents), problems: { claude: "settings.json 不是有效的 JSON" },
  }));

  await user.click(screen.getByRole("button", { name: "编辑 RNN Code" }));
  await user.clear(screen.getByLabelText("名称"));
  await user.type(screen.getByLabelText("名称"), "公司网关");
  await user.click(screen.getByRole("checkbox", { name: "DeepSeek Harness" }));
  await user.click(screen.getByRole("button", { name: "保存" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Claude Code：settings.json 不是有效的 JSON");
  expect(update.mock.calls[0]).toEqual(["rnncode", expect.objectContaining({ name: "公司网关" })]);
  expect(update.mock.calls[0][1]).not.toHaveProperty("key");
  expect(setAgents).toHaveBeenCalledWith("rnncode", ["claude", "codex", "opencode", "deepseek"]);

  await user.click(screen.getByRole("button", { name: "编辑 公司网关" }));
  await user.type(screen.getByLabelText("API Key"), "sk-new-key-0001");
  await user.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => expect(update.mock.calls[1]?.[1]).toHaveProperty("key", "sk-new-key-0001"));
  expect(setAgents).toHaveBeenCalledTimes(1);
});

test("another address needs the key again, which the window asks for", async () => {
  const { client, user } = await openPage((overview) => {
    Object.assign(overview.providers[0], { preset: "", endpoints: { chat: "https://gate.example/v1" } });
    return overview;
  });
  const update = vi.spyOn(client, "updateAgentProvider");
  vi.spyOn(client, "checkAgentProvider").mockImplementationOnce(async () => {
    throw new WebApiClientError("地址变了，请重新填写 API Key", { status: 400, code: "provider_key_required" });
  });
  await user.click(screen.getByRole("button", { name: "编辑 RNN Code" }));
  await user.clear(screen.getByLabelText("地址"));
  await user.type(screen.getByLabelText("地址"), "https://other.example");
  await user.click(screen.getByRole("button", { name: "保存" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("地址变了，请重新填写 API Key");
  expect(screen.getByLabelText("API Key")).toHaveFocus();
  expect(update).not.toHaveBeenCalled();

  await user.keyboard("sk-other-key-01");
  await user.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => expect(update).toHaveBeenCalledWith("rnncode", expect.objectContaining({
    key: "sk-other-key-01", endpoints: expect.objectContaining({ anthropic: "https://other.example" }),
  })));
});

test("deleting asks first, says which agents return to their earlier configuration, and what is left", async () => {
  const { client, user } = await openPage();
  await user.click(screen.getByRole("button", { name: "编辑 DeepSeek" }));
  await user.click(screen.getByRole("button", { name: "删除" }));
  expect(await screen.findByText(/Claude Code、OpenCode、DeepSeek Harness/)).toBeInTheDocument();
  // Escape answers the question and leaves the window below it open.
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog", { name: "删除供应商" })).not.toBeInTheDocument();
  expect(client.agentProviders.overview().providers).toHaveLength(2);

  vi.spyOn(client, "deleteAgentProvider").mockImplementation(async (id) => ({
    ...client.agentProviders.remove(id), problems: { opencode: "opencode.json 里还有 DeepSeek 的设置，请手动移除" },
  }));
  await user.click(within(screen.getByRole("dialog", { name: "编辑 DeepSeek" })).getByRole("button", { name: "删除" }));
  await user.click(within(screen.getByRole("dialog", { name: "删除供应商" })).getByRole("button", { name: "删除" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("OpenCode：opencode.json 里还有 DeepSeek 的设置，请手动移除");
  expect(screen.queryByRole("button", { name: "编辑 DeepSeek" })).not.toBeInTheDocument();
  expect(client.agentProviders.overview().providers.map((item) => item.id)).toEqual(["rnncode"]);
});

test("Codex is signed in with a code, and the window notices when that is done", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { client } = await openPage();
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  await user.click(screen.getByRole("button", { name: "更换 ChatGPT 账号" }));
  expect(await screen.findByLabelText("验证码")).toHaveTextContent("MOCK-1234");
  expect(screen.getByRole("link", { name: "打开登录页" })).toHaveAttribute("href", "https://auth.openai.com/codex/device");

  client.agentProviders.replace((overview) => {
    const { account } = agentOf(overview, "codex");
    if (account) Object.assign(account, { signIn: { state: "done" }, status: { state: "signed_in", plan: "pro" } });
    return overview;
  });
  await act(async () => vi.advanceTimersByTimeAsync(1_500));

  expect(await screen.findByText("已登录 · Pro")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "完成" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("a sign-in that was ended elsewhere can be started again, after the host has let go of it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { client } = await openPage();
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  await user.click(screen.getByRole("button", { name: "更换 ChatGPT 账号" }));
  await screen.findByLabelText("验证码");
  client.agentProviders.cancelSignIn("codex");
  await act(async () => vi.advanceTimersByTimeAsync(1_500));
  expect(screen.getByRole("alert")).toHaveTextContent("登录没有完成");

  let letGo = () => {};
  vi.spyOn(client, "cancelAgentSignIn").mockImplementation(() => new Promise((resolve) => {
    letGo = () => resolve(client.agentProviders.cancelSignIn("codex"));
  }));
  const start = vi.spyOn(client, "startAgentSignIn");
  await user.click(screen.getByRole("button", { name: "重试" }));
  await act(async () => vi.advanceTimersByTimeAsync(100));
  expect(start).not.toHaveBeenCalled();
  letGo();
  expect(await screen.findByLabelText("验证码")).toHaveTextContent("MOCK-1234");
  expect(start).toHaveBeenCalledTimes(1);
});

test("Claude is signed in by its own command: the printed link becomes a button and the code reaches the terminal", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  const { client, user } = await openPage();
  const start = vi.spyOn(client, "startAgentSignIn");
  const cancel = vi.spyOn(client, "cancelAgentSignIn");
  await user.click(screen.getByRole("button", { name: "更换 Claude 账号" }));
  const code = await screen.findByLabelText("登录页给出的代码");
  await waitFor(() => expect(terminal.ownerId).toMatch(/^sign-in-[0-9a-f]{32}$/));
  expect(start).toHaveBeenCalledWith("claude", terminal.ownerId);
  expect(screen.queryByRole("link", { name: "打开登录页" })).not.toBeInTheDocument();

  // A long link wraps, and an earlier one is out of date.
  terminal.rows = [
    { text: "See https://example.com/help" }, { text: "visit: https://claude.com/cai/oauth/auth" },
    { text: "orize?code=true&state=ab", isWrapped: true }, { text: "Paste code here if prompted >" },
  ];
  act(() => terminal.written());
  expect(screen.getByRole("link", { name: "打开登录页" }))
    .toHaveAttribute("href", "https://claude.com/cai/oauth/authorize?code=true&state=ab");

  await user.type(code, "  abc#def ");
  await user.click(screen.getByRole("button", { name: "提交" }));
  expect(terminal.sent).toEqual(["abc#def\r"]);

  await user.click(screen.getByRole("button", { name: "关闭" }));
  expect(cancel).toHaveBeenCalledWith("claude");
  expect(terminal.disposed).toBe(1);
});

test("a missing agent comes from the source that is clearly faster, and a saved service is one click away", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { client, rows } = await openPage(undefined, "opencode");
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  const start = vi.spyOn(client, "startAgentInstall");
  const link = vi.spyOn(client, "setAgentProviderAgents");
  await user.click(screen.getByRole("button", { name: "安装 OpenCode" }));
  const dialog = within(screen.getByRole("dialog", { name: "安装 OpenCode" }));
  expect(dialog.getAllByText("正在测速")).toHaveLength(2);
  expect(dialog.getByRole("button", { name: "安装" })).toBeDisabled();
  await act(async () => vi.advanceTimersByTimeAsync(1_000));
  expect(dialog.getByRole("radio", { name: /^国内镜像\s?11\.3 MB\/s\s?registry\.npmmirror\.com\s?2\.6\.7/ })).toBeChecked();
  await user.click(dialog.getByRole("button", { name: "安装" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(start.mock.calls).toEqual([["opencode", "npmmirror"]]);

  await act(async () => vi.advanceTimersByTimeAsync(5_000));
  const share = Number(screen.getByRole("progressbar", { name: "安装 OpenCode" }).getAttribute("aria-valuenow"));
  expect(share).toBeGreaterThan(20);
  expect(share).toBeLessThan(100);
  expect(screen.getByRole("button", { name: "取消安装 OpenCode" })).toBeEnabled();

  await act(async () => vi.advanceTimersByTimeAsync(6_000));
  // Somebody else has just taken it away from Codex, which this page does not know yet.
  client.agentProviders.setAgents("rnncode", ["claude"]);
  await user.click(screen.getByRole("button", { name: "OpenCode 接入 RNN Code" }));
  await waitFor(() => expect(rows("OpenCode").getByRole("radio", { name: /^RNN Code/ })).toBeChecked());
  expect(link.mock.calls).toEqual([["rnncode", ["claude", "opencode"]]]);
  expect(screen.queryByRole("button", { name: /^OpenCode 接入/ })).not.toBeInTheDocument();
});

test("a failed install says why, and the user may insist on a source", async () => {
  const { client, user } = await openPage((overview) => {
    agentOf(overview, "antigravity").install = { source: "official", state: "failed", done: 0, message: "磁盘空间不足" };
    return overview;
  });
  vi.spyOn(client, "checkAgentSource").mockImplementation(async (_agent, source) => {
    if (source === "official") throw new WebApiClientError("连接 storage.googleapis.com 超时", { status: 409, code: "agent_source_unavailable" });
    return { version: "1.6.4", speed: 3_000 };
  });
  const start = vi.spyOn(client, "startAgentInstall").mockRejectedValueOnce(new Error("后端没有响应"));
  expect(screen.getByText("磁盘空间不足")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "重新安装 Antigravity" }));
  const dialog = within(screen.getByRole("dialog", { name: "安装 Antigravity" }));
  expect(await dialog.findByText("连接 storage.googleapis.com 超时")).toBeInTheDocument();
  await waitFor(() => expect(dialog.getByRole("radio", { name: /^GitHub/ })).toBeChecked());

  await user.click(dialog.getByRole("radio", { name: /^官方/ }));
  await user.click(dialog.getByRole("button", { name: "安装" }));
  expect(await dialog.findByRole("alert")).toHaveTextContent("后端没有响应");
  await user.click(dialog.getByRole("button", { name: "安装" }));
  // Taking away what is there already can last a few seconds.
  let letGo = () => {};
  vi.spyOn(client, "cancelAgentInstall").mockImplementation((agent) => new Promise((resolve) => {
    letGo = () => resolve(client.agentProviders.cancelInstall(agent));
  }));
  await user.click(await screen.findByRole("button", { name: "取消安装 Antigravity" }));
  expect(screen.getByText("正在取消")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "取消安装 Antigravity" })).toBeDisabled();
  // Which does not concern the other agents.
  expect(screen.getByRole("radio", { name: /^Claude 账号/ })).toBeEnabled();
  act(() => letGo());
  expect(await screen.findByRole("button", { name: "安装 Antigravity" })).toBeEnabled();
  expect(start.mock.calls).toEqual([["antigravity", "official"], ["antigravity", "official"]]);
});

test("the reason of a failed install outlives a look at the sources, and a little faster is no reason to leave the vendor", async () => {
  const { client, user } = await openPage((overview) => {
    agentOf(overview, "antigravity").install = { source: "github", state: "failed", done: 0, message: "磁盘空间不足" };
    return overview;
  });
  vi.spyOn(client, "checkAgentSource").mockImplementation(async (_agent, source) => (
    { version: "1.6.4", speed: source === "official" ? 8_000_000 : 10_000_000 }
  ));
  await user.click(screen.getByRole("button", { name: "重新安装 Antigravity" }));
  const dialog = within(screen.getByRole("dialog", { name: "安装 Antigravity" }));
  await waitFor(() => expect(dialog.queryByText("正在测速")).not.toBeInTheDocument());
  expect(dialog.getByRole("radio", { name: /^官方/ })).toBeChecked();
  const cancel = vi.spyOn(client, "cancelAgentInstall");
  await user.click(dialog.getByRole("button", { name: "关闭" }));
  expect(screen.getByText("磁盘空间不足")).toBeInTheDocument();
  // On an outdated page this would end the attempt that somebody else has just begun.
  expect(cancel).not.toHaveBeenCalled();
});

test("nothing is offered where npm is missing, or by a host that cannot install yet", async () => {
  await openPage((overview) => {
    delete agentOf(overview, "antigravity").sources;
    agentOf(overview, "opencode").problem = "需要 Node.js，本机没有找到 npm";
    return overview;
  }, "opencode");
  expect(screen.getByText("需要 Node.js，本机没有找到 npm")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Antigravity" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^安装/ })).not.toBeInTheDocument();
});

const SERVICES = {
  cliType: "claude", params: {}, defaults: {}, schema: {},
  providerOptions: [
    { id: "official", label: "Claude 账号" }, { id: "rnncode", label: "RNN Code" }, { id: "deepseek", label: "DeepSeek" },
  ],
  modelOptionsByProvider: { rnncode: [{ id: "claude-opus-5-6" }, { id: "claude-sonnet-5-6" }] },
} as unknown as CliParamsPayload;
const WITHOUT_SERVICES = { cliType: "claude", params: {}, defaults: {}, schema: {} } as unknown as CliParamsPayload;
const later = () => new Date(Date.now() + 3_600_000).toISOString();
const earlier = () => new Date(Date.now() - 60_000).toISOString();

type Situation = {
  failure: ChatTurnFailure; selected?: string; params?: CliParamsPayload; canManage?: boolean; canChoose?: boolean;
  /** What the host knows about Claude Code's services. */
  known?: { account?: Partial<AgentAccount>; links?: Record<string, AgentProviderHealth> };
};

const health = (state: AgentProviderHealth["state"], resetsAt?: string): AgentProviderHealth => ({
  state, at: earlier(), ...(resetsAt ? { resetsAt } : {}),
});

function tell(client: MockWebBotClient, { account, links = {} }: NonNullable<Situation["known"]>) {
  client.agentProviders.replace((overview) => {
    const claude = agentOf(overview, "claude");
    Object.assign(claude.account || {}, account);
    for (const link of claude.links) link.health = links[link.provider] || link.health;
    return overview;
  });
}

async function showFailure({
  failure, selected = "official", params = SERVICES, canManage = true, canChoose = true, known = {},
}: Situation) {
  const client = new MockWebBotClient();
  tell(client, known);
  const [onContinue, onServicesChanged] = [vi.fn(), vi.fn()];
  const getAgentProviders = vi.spyOn(client, "getAgentProviders");
  render(
    <ChatFailureActions
      client={client} failure={failure} cliParams={params} selectedProvider={selected} selectedModel="claude-opus-5-6"
      canChoose={canChoose} canManage={canManage} disabled={false} onContinue={onContinue} onServicesChanged={onServicesChanged}
    />,
  );
  if (canManage) await act(async () => { await getAgentProviders.mock.results[0].value; });
  const row = within(screen.getByRole("group", { name: "处理失败的回答" }));
  return { client, row, onContinue, onServicesChanged, user: userEvent.setup() };
}

test.each<[string, Situation, string[]]>([
  ["a limit offers the other services", { failure: { kind: "usage_limit", provider: "official", resetsAt: later() } },
    ["改用 RNN Code 继续", "改用 DeepSeek 继续"]],
  ["a limit that has ended just goes on", { failure: { kind: "usage_limit", provider: "official", resetsAt: earlier() } },
    ["继续", "改用 RNN Code 继续", "改用 DeepSeek 继续"]],
  ["a chat that moved on already keeps its new service", { failure: { kind: "balance", provider: "official" }, selected: "rnncode" },
    ["用 RNN Code 继续", "改用 DeepSeek 继续"]],
  ["an expired sign-in can be renewed", { failure: { kind: "auth", provider: "official" } },
    ["重新登录", "改用 RNN Code 继续", "改用 DeepSeek 继续"]],
  ["a refused key can be replaced", { failure: { kind: "auth", provider: "rnncode" }, selected: "rnncode" },
    ["更换 Key", "改用 Claude 账号 继续", "改用 DeepSeek 继续"]],
  ["a missing model offers the others of the service", { failure: { kind: "model", provider: "rnncode" }, selected: "rnncode" },
    ["改用 claude-sonnet-5-6 继续"]],
  ["a busy service is asked again first", { failure: { kind: "busy", provider: "official" }, params: WITHOUT_SERVICES }, ["继续"]],
  ["without any service one can be added", { failure: { kind: "usage_limit" }, params: WITHOUT_SERVICES, selected: "" }, ["添加供应商"]],
  ["an account nobody is signed in to is no way on",
    { failure: { kind: "balance", provider: "rnncode" }, selected: "rnncode", known: { account: { status: { state: "signed_out" } } } },
    ["改用 DeepSeek 继续"]],
  ["neither is a service that does not work itself, unless its limit has ended",
    { failure: { kind: "usage_limit", provider: "official" }, known: { links: { rnncode: health("usage_limit", earlier()), deepseek: health("balance") } } },
    ["改用 RNN Code 继续"]],
  ["a test that failed for another reason rules nothing out",
    { failure: { kind: "usage_limit", provider: "official" }, known: { links: { rnncode: health("error"), deepseek: health("model") } } },
    ["改用 RNN Code 继续", "改用 DeepSeek 继续"]],
  ["when nothing else works a service can be added",
    { failure: { kind: "usage_limit", provider: "official" }, known: { links: { rnncode: health("auth"), deepseek: health("usage_limit", later()) } } },
    ["添加供应商"]],
  ["members choose but do not manage", { failure: { kind: "auth", provider: "official" }, canManage: false },
    ["改用 RNN Code 继续", "改用 DeepSeek 继续"]],
  ["others only read the reason", { failure: { kind: "auth", provider: "official" }, canManage: false, canChoose: false }, []],
])("failed message: %s", async (_name, situation, buttons) => {
  const { row } = await showFailure(situation);
  expect(row.queryAllByRole("button").map((button) => button.textContent)).toEqual(buttons);
});

test("failed message: the choices wait until it is known who is signed in, and all are offered without an answer", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const failure: ChatTurnFailure = { kind: "balance", provider: "rnncode" };
  const asked = await showFailure({ failure, selected: "rnncode", known: { account: { status: null, pending: true } } });
  expect(asked.row.queryAllByRole("button")).toEqual([]);
  tell(asked.client, { account: { status: { state: "signed_out" }, pending: false } });
  await act(async () => vi.advanceTimersByTimeAsync(1_500));
  expect(asked.row.getAllByRole("button").map((button) => button.textContent)).toEqual(["改用 DeepSeek 继续"]);
  cleanup();

  vi.spyOn(MockWebBotClient.prototype, "getAgentProviders").mockRejectedValue(new Error("offline"));
  render(
    <ChatFailureActions
      client={new MockWebBotClient()} failure={failure} cliParams={SERVICES} selectedProvider="rnncode" selectedModel=""
      canChoose canManage disabled={false} onContinue={vi.fn()} onServicesChanged={vi.fn()}
    />,
  );
  expect(await screen.findByRole("button", { name: "改用 Claude 账号 继续" })).toBeEnabled();
});

test("failed message: switching continues at once, and after a new key the chat can go on", async () => {
  const limit = await showFailure({ failure: { kind: "usage_limit", provider: "official" } });
  await limit.user.click(limit.row.getByRole("button", { name: "改用 RNN Code 继续" }));
  expect(limit.onContinue).toHaveBeenCalledWith({ provider: "rnncode" });
  cleanup();

  const refused = await showFailure({ failure: { kind: "auth", provider: "rnncode" }, selected: "rnncode" });
  await refused.user.click(refused.row.getByRole("button", { name: "更换 Key" }));
  await refused.user.type(screen.getByLabelText("API Key"), "sk-new-key-0002");
  await refused.user.click(screen.getByRole("button", { name: "保存" }));
  await refused.user.click(await refused.row.findByRole("button", { name: "继续" }));
  expect(refused.onServicesChanged).toHaveBeenCalledTimes(1);
  expect(refused.onContinue).toHaveBeenCalledWith({});
});
