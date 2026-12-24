/** The services (供应商) the local agents can use besides their official account. */
import type { CliType } from "./types";

/** The official account of an agent, next to the IDs of the services an administrator added. */
export const OFFICIAL_PROVIDER = "official";

export type AgentProviderHealthState = "ok" | "usage_limit" | "balance" | "auth" | "model" | "error";

/** What the latest turn or test said about one service of one agent. */
export type AgentProviderHealth = {
  state: AgentProviderHealthState;
  at: string;
  /** The limit that was reached, in the agent's own words, e.g. "weekly". */
  limit?: string;
  resetsAt?: string;
  message?: string;
};

export type AgentSignIn = {
  state: "waiting" | "done" | "failed";
  /** Codex shows a link and a code; the other agents ask their questions in a terminal. */
  url?: string;
  code?: string;
  expiresAt?: string;
  message?: string;
};

export type AgentAccount = {
  name: string;
  /** Null until the agent answered for the first time. */
  status: { state: "signed_in" | "signed_out" | "api_key" | "unknown"; plan?: string } | null;
  /** The agent is being asked right now. */
  pending: boolean;
  health: AgentProviderHealth | null;
  bots: number;
  signIn: AgentSignIn | null;
};

export type AgentProviderLink = {
  provider: string;
  /** The name this agent's own configuration, and so its chats, know the service by. */
  route: string;
  model: string;
  health: AgentProviderHealth | null;
  testing: boolean;
  bots: number;
};

/** Where a missing agent can be downloaded from. */
export type AgentSource = { id: string; name: string; host: string };

/** What a source has for the host; the size is missing where only npm finds it out. In bytes, and bytes per second. */
export type AgentSourceOffer = { version: string; size?: number; speed: number };

/** An install that is under way or has failed; one that succeeded is simply an installed agent. */
export type AgentInstall = {
  source: string;
  state: "waiting" | "running" | "failed";
  done: number;
  total?: number;
  /** How many packages npm has looked up; for a large agent that takes a while before the download. */
  found?: number;
  message?: string;
};

export type AgentConnection = {
  id: string;
  name: string;
  cliTypes: CliType[];
  installed: boolean;
  /** Why the agent's own configuration cannot be read or written, or why the agent cannot be installed. */
  problem?: string;
  /** Only for a missing agent; hosts that cannot install one leave them out. */
  sources?: AgentSource[];
  install?: AgentInstall;
  /** The older version, of no use to Orbit, that an install takes the place of. */
  replaces?: string;
  /** `provider` is empty for a service of the user's own, which Orbit does not manage; only that one has `bots`. */
  default?: { provider: string; label: string; model: string; bots?: number };
  /** The user's own service that the current default took the place of; choosing "" returns to it. */
  replaced?: { label: string; model: string };
  account: AgentAccount | null;
  links: AgentProviderLink[];
};

export type AgentProviderModel = { id: string; name?: string; context?: number; efforts?: string[] };

export type AgentProvider = {
  id: string;
  name: string;
  preset: string;
  /** The last characters of the key; the key itself never leaves the host. */
  keyHint: string;
  host: string;
  endpoints: Record<string, string>;
  models: AgentProviderModel[];
  /** The agents this service can serve, linked or not. */
  agents: string[];
  agentModels: Record<string, string>;
};

export type AgentProviderPreset = { id: string; name: string; keyUrl: string; host: string; agents: string[] };

export type AgentProviderOverview = {
  revision: number;
  agents: AgentConnection[];
  providers: AgentProvider[];
  presets: AgentProviderPreset[];
};

/** `problems` names the agents for which something could not be written, with the reason. */
export type AgentProviderChange = AgentProviderOverview & { provider: string; problems: Record<string, string> };

/** What a service answered when it was asked with a key. */
export type AgentProviderOffer = {
  preset: string;
  name: string;
  endpoints: Record<string, string>;
  agents: string[];
  models: AgentProviderModel[];
  /** The models worth picking first. */
  selected: string[];
  agentModels: Record<string, string>;
};

/** Ask a preset or an address before saving, or a saved service again. */
export type AgentProviderCheckInput = { preset?: string; address?: string; provider?: string; key?: string };

export type AgentProviderInput = {
  preset?: string;
  name?: string;
  endpoints?: Record<string, string>;
  key?: string;
  models?: AgentProviderModel[];
  agentModels?: Record<string, string>;
  /** Only when creating; `setAgentProviderAgents` changes it later. */
  agents?: string[];
};

type RawRecord = Record<string, unknown>;

function record(raw: unknown): RawRecord {
  return raw && typeof raw === "object" && !Array.isArray(raw) ? (raw as RawRecord) : {};
}

function records(raw: unknown): RawRecord[] {
  return Array.isArray(raw) ? raw.map(record) : [];
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function texts(value: unknown): string[] {
  return Array.isArray(value) ? value.map(text).filter(Boolean) : [];
}

function textMap(value: unknown): Record<string, string> {
  return Object.fromEntries(Object.entries(record(value)).map(([key, item]) => [key, text(item)]));
}

/** Leaves out empty fields, so optional ones stay absent. */
function present<T extends object>(value: T): T {
  return Object.fromEntries(Object.entries(value).filter(([, item]) => item !== "" && item !== undefined)) as T;
}

function mapHealth(raw: unknown): AgentProviderHealth | null {
  const value = record(raw);
  if (!text(value.state)) return null;
  return present({
    state: text(value.state) as AgentProviderHealthState,
    at: text(value.at),
    limit: text(value.limit),
    resetsAt: text(value.resets_at),
    message: text(value.message),
  });
}

function mapSignIn(raw: unknown): AgentSignIn | null {
  const value = record(raw);
  if (!text(value.state)) return null;
  return present({
    state: text(value.state) as AgentSignIn["state"],
    url: text(value.url),
    code: text(value.code),
    expiresAt: text(value.expires_at),
    message: text(value.message),
  });
}

function mapAccount(raw: unknown): AgentAccount | null {
  if (!raw) return null;
  const value = record(raw);
  const status = record(value.status);
  return {
    name: text(value.name),
    status: text(status.state)
      ? present({ state: text(status.state) as NonNullable<AgentAccount["status"]>["state"], plan: text(status.plan) })
      : null,
    pending: Boolean(value.pending),
    health: mapHealth(value.health),
    bots: Number(value.bots) || 0,
    signIn: mapSignIn(value.sign_in),
  };
}

function mapInstall(raw: unknown): AgentInstall {
  const value = record(raw);
  return {
    source: text(value.source),
    state: text(value.state) as AgentInstall["state"],
    done: Number(value.done) || 0,
    ...(Number(value.total) ? { total: Number(value.total) } : {}),
    ...(Number(value.found) ? { found: Number(value.found) } : {}),
    ...(text(value.message) ? { message: text(value.message) } : {}),
  };
}

function mapAgent(value: RawRecord): AgentConnection {
  const fallback = record(value.default);
  const replaced = record(value.replaced);
  return {
    id: text(value.id),
    name: text(value.name),
    cliTypes: texts(value.cli_types) as CliType[],
    installed: Boolean(value.installed),
    ...(text(value.problem) ? { problem: text(value.problem) } : {}),
    ...(value.sources ? {
      sources: records(value.sources).map((source) => ({ id: text(source.id), name: text(source.name), host: text(source.host) })),
    } : {}),
    ...(value.install ? { install: mapInstall(value.install) } : {}),
    ...(text(value.replaces) ? { replaces: text(value.replaces) } : {}),
    ...(value.default ? {
      default: {
        provider: text(fallback.provider), label: text(fallback.label), model: text(fallback.model),
        ...(Number(fallback.bots) ? { bots: Number(fallback.bots) } : {}),
      },
    } : {}),
    ...(value.replaced ? { replaced: { label: text(replaced.label), model: text(replaced.model) } } : {}),
    account: mapAccount(value.account),
    links: records(value.links).map((link) => ({
      provider: text(link.provider),
      route: text(link.route),
      model: text(link.model),
      health: mapHealth(link.health),
      testing: Boolean(link.testing),
      bots: Number(link.bots) || 0,
    })),
  };
}

function mapModels(raw: unknown): AgentProviderModel[] {
  return records(raw).map((model) => ({
    id: text(model.id),
    ...(text(model.name) ? { name: text(model.name) } : {}),
    ...(Number(model.context) ? { context: Number(model.context) } : {}),
    ...(texts(model.efforts).length ? { efforts: texts(model.efforts) } : {}),
  }));
}

export function mapAgentProviderOverview(raw: unknown): AgentProviderOverview {
  const value = record(raw);
  return {
    revision: Number(value.revision) || 0,
    agents: records(value.agents).map(mapAgent),
    providers: records(value.providers).map((provider) => ({
      id: text(provider.id),
      name: text(provider.name),
      preset: text(provider.preset),
      keyHint: text(provider.key_hint),
      host: text(provider.host),
      endpoints: textMap(provider.endpoints),
      models: mapModels(provider.models),
      agents: texts(provider.agents),
      agentModels: textMap(provider.agent_models),
    })),
    presets: records(value.presets).map((preset) => ({
      id: text(preset.id),
      name: text(preset.name),
      keyUrl: text(preset.key_url),
      host: text(preset.host),
      agents: texts(preset.agents),
    })),
  };
}

export function mapAgentProviderChange(raw: unknown): AgentProviderChange {
  const value = record(raw);
  return { ...mapAgentProviderOverview(value), provider: text(value.provider), problems: textMap(value.problems) };
}

export function mapAgentSourceOffer(raw: unknown): AgentSourceOffer {
  const value = record(raw);
  return {
    version: text(value.version),
    ...(Number(value.size) ? { size: Number(value.size) } : {}),
    speed: Number(value.speed) || 0,
  };
}

export function mapAgentProviderOffer(raw: unknown): AgentProviderOffer {
  const value = record(raw);
  return {
    preset: text(value.preset),
    name: text(value.name),
    endpoints: textMap(value.endpoints),
    agents: texts(value.agents),
    models: mapModels(value.models),
    selected: texts(value.selected),
    agentModels: textMap(value.agent_models),
  };
}

export function serializeAgentProviderInput(input: AgentProviderInput): RawRecord {
  const { agentModels, ...rest } = input;
  return { ...rest, ...(agentModels ? { agent_models: agentModels } : {}) };
}
