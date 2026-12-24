/** An in-memory stand-in for the host's services: enough to add, choose, test and sign in. */
import {
  OFFICIAL_PROVIDER,
  type AgentConnection,
  type AgentProvider,
  type AgentProviderChange,
  type AgentProviderCheckInput,
  type AgentProviderInput,
  type AgentProviderModel,
  type AgentProviderOffer,
  type AgentProviderOverview,
  type AgentProviderPreset,
} from "./agentProviders";
import { WebApiClientError } from "./types";

const ALL_AGENTS = ["claude", "codex", "opencode", "deepseek"];
const TEST_MS = 1500;

const PRESETS: AgentProviderPreset[] = [
  { id: "rnncode", name: "RNN Code", keyUrl: "https://www.rnncode.cn/console/token", host: "www.rnncode.cn", agents: ALL_AGENTS },
  { id: "deepseek", name: "DeepSeek", keyUrl: "https://platform.deepseek.com/api_keys", host: "api.deepseek.com", agents: ALL_AGENTS },
  { id: "glm", name: "智谱 GLM", keyUrl: "https://open.bigmodel.cn/usercenter/proj-mgmt/apikeys", host: "open.bigmodel.cn", agents: ALL_AGENTS },
  { id: "kimi", name: "Kimi", keyUrl: "https://platform.kimi.com/console/api-keys", host: "api.moonshot.cn", agents: ALL_AGENTS },
  { id: "openrouter", name: "OpenRouter", keyUrl: "https://openrouter.ai/settings/keys", host: "openrouter.ai", agents: ALL_AGENTS },
  { id: "openai-api", name: "OpenAI API", keyUrl: "https://platform.openai.com/api-keys", host: "api.openai.com", agents: ["codex", "opencode", "deepseek"] },
  { id: "anthropic-api", name: "Anthropic API", keyUrl: "https://platform.claude.com/settings/keys", host: "api.anthropic.com", agents: ["claude", "opencode", "deepseek"] },
];

const MODELS: Record<string, AgentProviderModel[]> = {
  rnncode: [
    { id: "claude-opus-5-6", context: 1_000_000 }, { id: "claude-sonnet-5-6", context: 1_000_000 },
    { id: "gpt-6.2-sol", context: 1_050_000 }, { id: "deepseek-v4-pro", context: 1_048_576, efforts: ["low", "high", "max"] },
    { id: "glm-5.4", context: 512_000, efforts: ["low", "high", "max"] }, { id: "kimi-k3", context: 1_048_576 },
  ],
  deepseek: [
    { id: "deepseek-flash", name: "DeepSeek Flash", context: 1_048_576, efforts: ["low", "high", "max"] },
    { id: "deepseek-v4-pro", name: "DeepSeek V4 Pro", context: 1_048_576, efforts: ["low", "high", "max"] },
  ],
  glm: [
    { id: "glm-5.4", name: "GLM-5.4", context: 512_000, efforts: ["low", "high", "max"] },
    { id: "glm-5.3-flash", name: "GLM-5.3-Flash", context: 512_000, efforts: ["low", "high", "max"] },
  ],
  kimi: [{ id: "kimi-k3.1-pro", name: "Kimi K3.1 Pro", context: 1_048_576 }, { id: "kimi-k3", name: "Kimi K3", context: 1_048_576 }],
  openrouter: [
    { id: "~anthropic/claude-opus-latest", name: "Claude Opus", context: 1_000_000 },
    { id: "~openai/gpt-sol-latest", name: "GPT Sol", context: 1_050_000 },
  ],
  "openai-api": [{ id: "gpt-6.2-sol", context: 1_050_000 }],
  "anthropic-api": [{ id: "claude-opus-5-6", name: "Claude Opus 5.6", context: 1_000_000 }],
};

function favouriteModel(agentId: string, models: AgentProviderModel[]): string {
  const family = agentId === "claude" ? "claude" : agentId === "codex" ? "gpt" : "";
  return (models.find((model) => family && model.id.includes(family)) || models[0])?.id || "";
}

function provider(id: string, name: string, preset: string, keyHint: string, models: AgentProviderModel[]): AgentProvider {
  const source = PRESETS.find((item) => item.id === preset);
  const agents = source?.agents || ALL_AGENTS;
  return {
    id, name, preset, keyHint, models, agents,
    host: source?.host || "",
    endpoints: {},
    agentModels: Object.fromEntries(agents.map((agent) => [agent, favouriteModel(agent, models)])),
  };
}

function agent(id: string, name: string, cliTypes: AgentConnection["cliTypes"], rest: Partial<AgentConnection>): AgentConnection {
  return { id, name, cliTypes, installed: true, account: null, links: [], default: { provider: "", label: "", model: "" }, ...rest };
}

function initialOverview(): AgentProviderOverview {
  const at = new Date().toISOString();
  const ok = { state: "ok" as const, at };
  const account = (name: string, plan: string, bots: number) => ({
    name, status: { state: "signed_in" as const, plan }, pending: false, health: ok, bots, signIn: null,
  });
  const link = (id: string, model: string, bots = 0, health: AgentConnection["links"][number]["health"] = ok) => ({
    provider: id, route: id, model, health, testing: false, bots,
  });
  const overview: AgentProviderOverview = {
    revision: 1,
    agents: [
      agent("claude", "Claude Code", ["claude"], {
        account: account("Claude 账号", "max", 3),
        default: { provider: OFFICIAL_PROVIDER, label: "", model: "" },
        links: [link("rnncode", "claude-opus-5-6", 1), link("deepseek", "deepseek-v4-pro")],
      }),
      agent("codex", "Codex", ["codex", "codex_server"], {
        account: {
          ...account("ChatGPT 账号", "plus", 2),
          health: { state: "usage_limit", at, resetsAt: new Date(Date.now() + 3 * 3_600_000).toISOString() },
        },
        default: { provider: OFFICIAL_PROVIDER, label: "", model: "" },
        links: [link("rnncode", "gpt-6.2-sol")],
      }),
      agent("opencode", "OpenCode", ["opencode"], {
        default: { provider: "rnncode", label: "RNN Code", model: "claude-sonnet-5-6" },
        links: [link("rnncode", "claude-sonnet-5-6", 1), link("deepseek", "deepseek-flash", 0, { state: "balance", at })],
      }),
      agent("deepseek", "DeepSeek Harness", ["deepseek"], {
        default: { provider: "deepseek", label: "DeepSeek", model: "deepseek-flash" },
        links: [link("deepseek", "deepseek-flash", 1, { state: "balance", at })],
      }),
      agent("antigravity", "Antigravity", ["antigravity"], { installed: false, default: undefined }),
    ],
    providers: [
      provider("rnncode", "RNN Code", "rnncode", "4c1f", MODELS.rnncode),
      provider("deepseek", "DeepSeek", "deepseek", "9ab2", MODELS.deepseek),
    ],
    presets: PRESETS,
  };
  for (const { id: agentId, links } of overview.agents) {
    for (const { provider: providerId, model } of links) {
      Object.assign(overview.providers.find((item) => item.id === providerId)?.agentModels || {}, { [agentId]: model });
    }
  }
  return overview;
}

export class MockAgentProviders {
  private state = initialOverview();
  private counter = 0;

  /** Replaces the starting data, e.g. to show the page before anything was added. */
  replace(change: (overview: AgentProviderOverview) => AgentProviderOverview) {
    this.state = change(structuredClone(this.state));
  }

  overview(): AgentProviderOverview {
    return structuredClone(this.state);
  }

  private agent(agentId: string) {
    const found = this.state.agents.find((item) => item.id === agentId);
    if (!found) throw new WebApiClientError("未知的智能体", { status: 404, code: "agent_not_found" });
    return found;
  }

  private provider(providerId: string) {
    const found = this.state.providers.find((item) => item.id === providerId);
    if (!found) throw new WebApiClientError("供应商不存在", { status: 404, code: "provider_not_found" });
    return found;
  }

  check(input: AgentProviderCheckInput): AgentProviderOffer {
    const saved = input.provider ? this.provider(input.provider) : null;
    const preset = PRESETS.find((item) => item.id === (saved ? saved.preset : input.preset));
    if (input.key?.includes("wrong") || (!saved && preset && !input.key?.trim())) {
      throw new WebApiClientError("服务商拒绝了这个 API Key", { status: 400, code: "provider_key_rejected" });
    }
    const models = structuredClone(MODELS[preset?.id || "rnncode"]);
    const agents = preset?.agents || ALL_AGENTS;
    return {
      preset: preset?.id || "",
      name: preset?.name || new URL(input.address || "https://gateway.example").hostname,
      endpoints: preset ? {} : { chat: `${input.address}/v1`, responses: `${input.address}/v1`, anthropic: input.address || "" },
      agents,
      models,
      selected: models.map((model) => model.id),
      agentModels: Object.fromEntries(agents.map((id) => [id, favouriteModel(id, models)])),
    };
  }

  private test(agentId: string, providerId: string) {
    const link = this.agent(agentId).links.find((item) => item.provider === providerId);
    if (!link) return;
    Object.assign(link, { testing: true });
    window.setTimeout(() => {
      Object.assign(link, { testing: false, health: { state: "ok", at: new Date().toISOString() } });
    }, TEST_MS);
  }

  setAgents(providerId: string, agentIds: string[]): AgentProviderChange {
    const source = this.provider(providerId);
    for (const item of this.state.agents) {
      const linked = item.links.some((link) => link.provider === providerId);
      if (linked && !agentIds.includes(item.id)) {
        item.links = item.links.filter((link) => link.provider !== providerId);
        if (item.default?.provider === providerId) {
          item.default = { provider: item.account ? OFFICIAL_PROVIDER : item.links[0]?.provider || "", label: "", model: "" };
        }
      } else if (!linked && item.installed && agentIds.includes(item.id)) {
        const model = source.agentModels[item.id];
        item.links.push({ provider: providerId, route: providerId, model, health: null, testing: false, bots: 0 });
        if (!item.account && !item.default?.provider) item.default = { provider: providerId, label: source.name, model };
        this.test(item.id, providerId);
      }
    }
    return { ...this.overview(), provider: providerId, problems: {} };
  }

  create(input: AgentProviderInput): AgentProviderChange {
    this.counter += 1;
    const preset = PRESETS.find((item) => item.id === input.preset);
    const id = `${preset?.id || "service"}-${this.counter}`;
    const created = provider(id, input.name || preset?.name || "供应商", preset?.id || "", (input.key || "").slice(-4), input.models || []);
    created.host ||= new URL(Object.values(input.endpoints || {})[0] || "https://gateway.example").host;
    created.endpoints = input.endpoints || {};
    Object.assign(created.agentModels, input.agentModels);
    this.state.providers.push(created);
    return this.setAgents(id, input.agents || []);
  }

  update(providerId: string, input: AgentProviderInput): AgentProviderChange {
    const target = this.provider(providerId);
    if (input.name) target.name = input.name;
    if (input.models) target.models = input.models;
    if (input.agentModels) Object.assign(target.agentModels, input.agentModels);
    for (const item of this.state.agents) {
      const link = item.links.find((entry) => entry.provider === providerId);
      if (!link) continue;
      link.model = target.agentModels[item.id] || link.model;
      if (item.default?.provider === providerId) item.default.model = link.model;
      if (input.key) this.test(item.id, providerId);
    }
    if (input.key) target.keyHint = input.key.slice(-4);
    return { ...this.overview(), provider: providerId, problems: {} };
  }

  remove(providerId: string): AgentProviderChange {
    this.setAgents(providerId, []);
    this.state.providers = this.state.providers.filter((item) => item.id !== providerId);
    return { ...this.overview(), provider: providerId, problems: {} };
  }

  startTest(providerId: string, agentId: string): AgentProviderOverview {
    this.provider(providerId);
    this.test(agentId, providerId);
    return this.overview();
  }

  setDefault(agentId: string, providerId: string): AgentProviderChange {
    const target = this.agent(agentId);
    const link = target.links.find((item) => item.provider === providerId);
    if (!providerId) {
      target.default = { provider: "", label: "", model: "", ...target.replaced };
      delete target.replaced;
      return { ...this.overview(), provider: providerId, problems: {} };
    }
    if (target.default?.label && !target.default.provider) {
      target.replaced = { label: target.default.label, model: target.default.model };
    }
    target.default = {
      provider: providerId,
      label: link ? this.provider(providerId).name : "",
      model: link?.model || "",
    };
    return { ...this.overview(), provider: providerId, problems: {} };
  }

  startSignIn(agentId: string): AgentProviderOverview {
    const { account } = this.agent(agentId);
    if (account) {
      account.signIn = agentId === "codex"
        ? { state: "waiting", url: "https://auth.openai.com/codex/device", code: "MOCK-1234" }
        : { state: "waiting" };
    }
    return this.overview();
  }

  cancelSignIn(agentId: string): AgentProviderOverview {
    const { account } = this.agent(agentId);
    if (account) account.signIn = null;
    return this.overview();
  }
}
