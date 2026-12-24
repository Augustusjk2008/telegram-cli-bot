/** The line map of the services page: who uses what, in which state, and where each line runs. */
import {
  OFFICIAL_PROVIDER,
  type AgentAccount,
  type AgentConnection,
  type AgentInstall,
  type AgentProviderChange,
  type AgentProviderHealth,
  type AgentProviderLink,
  type AgentProviderOverview,
} from "../../services/agentProviders";
import { describeAgentFailure, hasRecovered } from "../../utils/agentFailureText";
import { formatFileSize } from "../../utils/fileSize";

/** `broken` interrupts a line, `busy` lets it flow; `quiet` and `good` only word the state. */
export type LinkTone = "quiet" | "good" | "busy" | "broken";
export type LinkState = {
  tone: LinkTone;
  text: string;
  /** The agent's own words about a failure without a known cause. */
  detail?: string;
};

/** An official account or a service; every line starts at one. */
export type MapSource = { key: string; /** Slot of the line colours; official accounts are drawn in ink. */ color: number | null };

/** One thing an agent can use. The radio button of the page stands for it. */
export type MapStop = {
  key: string;
  /** Both are empty for a service in the agent's own configuration that Orbit does not manage. */
  source: string;
  provider: string;
  label: string;
  model: string;
  chosen: boolean;
  bots: number;
  state: LinkState;
};

export type MapAgent = {
  id: string;
  name: string;
  problem?: string;
  stops: MapStop[];
  /** The services it could use, while it has none and nobody is signed in. */
  offers: Array<{ id: string; name: string }>;
};

const QUIET: LinkState = { tone: "quiet", text: "" };
const REFUSALS = new Set<AgentProviderHealth["state"]>(["usage_limit", "balance", "auth"]);
/** Slots with a colour of their own; further services share a neutral one. */
export const LINE_COLORS = 5;

export const accountSource = (agentId: string) => `account:${agentId}`;
export const providerSource = (providerId: string) => `provider:${providerId}`;

function healthState(health: AgentProviderHealth, official: boolean, now: Date): LinkState {
  if (health.state === "ok") return official ? QUIET : { tone: "good", text: "可用" };
  // The host forgets a limit once it has ended; an open page hears of that later.
  if (hasRecovered({ kind: health.state, resetsAt: health.resetsAt }, now)) return QUIET;
  return {
    tone: "broken",
    text: describeAgentFailure(health.state, { official, resetsAt: health.resetsAt }, now),
    ...(health.message ? { detail: health.message } : {}),
  };
}

const PLAN_NAMES: Record<string, string> = { prolite: "Pro Lite", promax: "Pro Max" };

/** The subscription as its vendor writes it, or how else the account is signed in. */
export function accountPlan(account: AgentAccount): string {
  const { status } = account;
  if (!status) return account.pending ? "正在查询" : "";
  if (status.state === "signed_out") return "未登录";
  if (status.state === "unknown") return "状态未知";
  if (status.state === "api_key") return "API Key";
  const plan = status.plan || "";
  return PLAN_NAMES[plan]
    || plan.split("_").filter(Boolean).map((word) => word[0].toUpperCase() + word.slice(1)).join(" ")
    || "已登录";
}

export function accountState(account: AgentAccount, now = new Date()): LinkState {
  if (account.status?.state === "signed_out") return { tone: "broken", text: "未登录" };
  return account.health && account.health.state !== "ok" ? healthState(account.health, true, now) : QUIET;
}

/** A service Orbit manages, by its ID or by the name the agent's chats know it by. */
export function linkOf(agent: AgentConnection, service: string): AgentProviderLink | undefined {
  return agent.links.find((link) => link.provider === service || link.route === service);
}

/** Whether an agent's account or service is known to refuse every question for now. */
export function refuses(agent: AgentConnection, service: string, now = new Date()): boolean {
  const official = service === OFFICIAL_PROVIDER;
  if (official && agent.account?.status?.state === "signed_out") return true;
  const health = official ? agent.account?.health : linkOf(agent, service)?.health;
  // A test can also fail for a reason that has passed since, or because of its model alone.
  return Boolean(health && REFUSALS.has(health.state) && healthState(health, official, now).tone === "broken");
}

export function mapSources(overview: AgentProviderOverview): { accounts: MapSource[]; providers: MapSource[] } {
  return {
    accounts: overview.agents
      .filter((agent) => agent.installed && agent.account)
      .map((agent) => ({ key: accountSource(agent.id), color: null })),
    providers: overview.providers.map((provider, index) => ({
      key: providerSource(provider.id), color: Math.min(index, LINE_COLORS),
    })),
  };
}

function agentStops(agent: AgentConnection, names: Map<string, string>, now: Date): MapStop[] {
  const chosen = agent.default?.provider || "";
  const stops: MapStop[] = [];
  const own = chosen ? agent.replaced : agent.default;
  if (own && (own.label || own.model)) {
    stops.push({
      key: `${agent.id}/`, source: "", provider: "", label: own.label || "当前配置", model: own.model,
      chosen: !chosen, bots: (!chosen && agent.default?.bots) || 0, state: { tone: "quiet", text: "原有配置" },
    });
  }
  if (agent.account) {
    stops.push({
      key: `${agent.id}/${OFFICIAL_PROVIDER}`, source: accountSource(agent.id), provider: OFFICIAL_PROVIDER,
      label: agent.account.name, model: chosen === OFFICIAL_PROVIDER ? agent.default?.model || "" : "",
      chosen: chosen === OFFICIAL_PROVIDER, bots: agent.account.bots, state: accountState(agent.account, now),
    });
  }
  for (const link of agent.links) {
    const isChosen = chosen === link.provider;
    stops.push({
      key: `${agent.id}/${link.provider}`, source: providerSource(link.provider), provider: link.provider,
      label: names.get(link.provider) || link.provider,
      model: (isChosen && agent.default?.model) || link.model,
      chosen: isChosen, bots: link.bots,
      state: link.testing ? { tone: "busy", text: "正在测试" } : link.health ? healthState(link.health, false, now) : QUIET,
    });
  }
  return stops;
}

export function mapAgents(overview: AgentProviderOverview, now = new Date()): MapAgent[] {
  const names = new Map(overview.providers.map((provider) => [provider.id, provider.name]));
  return overview.agents.filter((agent) => agent.installed).map((agent) => {
    const stops = agentStops(agent, names, now);
    const isIdle = stops.every((stop) => stop.provider === OFFICIAL_PROVIDER && agent.account?.status?.state === "signed_out");
    return {
      id: agent.id,
      name: agent.name,
      ...(agent.problem ? { problem: agent.problem } : {}),
      stops,
      offers: isIdle && !agent.problem ? overview.providers.filter((provider) => provider.agents.includes(agent.id)) : [],
    };
  });
}

/** How far an install is: in words, and as a share while anybody can tell. */
export function installProgress({ state, done, total, found }: AgentInstall): { text: string; share: number | null } {
  if (state === "failed") return { text: "安装失败", share: 0 };
  if (state === "waiting") return { text: "等待中", share: 0 };
  if (!done) return { text: found ? `已找到 ${found} 个依赖` : "正在连接", share: null };
  if (!total) return { text: `已下载 ${formatFileSize(done)}`, share: null };
  if (done >= total) return { text: "正在安装", share: 1 };
  return { text: `${formatFileSize(done)} / ${formatFileSize(total)}`, share: done / total };
}

/** Names the agents for which something could not be written; everything else has worked. */
export function describeProviderProblems(change: AgentProviderChange): string {
  return Object.entries(change.problems)
    .map(([id, problem]) => `${change.agents.find((agent) => agent.id === id)?.name || id}：${problem}`)
    .join("；");
}

/** A line exists where something is used: by default, or by a Bot that chose it. */
export function isUsed(stop: MapStop): boolean {
  return Boolean(stop.source) && (stop.chosen || stop.bots > 0 || stop.state.tone === "busy");
}

/** From the height of a source on the left to the height of a stop on the right. */
export type LineEnds = { source: string; from: number; to: number };

/** Two heights closer than this would put two lines on top of each other. */
const SAME_TRACK = 9;

type Track = { source: string; from: number; tos: number[]; top: number; bottom: number };

/** What putting `left` left of `right` costs: crossings, and above all shared tracks. */
function laneCost(left: Track, right: Track): number {
  const crosses = (y: number, track: Track) => y > track.top && y < track.bottom;
  let cost = crosses(right.from, left) ? 1 : 0;
  for (const to of left.tos) {
    if (crosses(to, right)) cost += 1;
    if (Math.abs(to - right.from) < SAME_TRACK) cost += 20;
  }
  return cost;
}

/** Gives every source that changes height a vertical lane of its own, in the order with few crossings. */
export function assignLanes(lines: LineEnds[]): string[] {
  const tracks = new Map<string, Track>();
  for (const line of lines) {
    const track = tracks.get(line.source) || { source: line.source, from: line.from, tos: [], top: line.from, bottom: line.from };
    track.tos.push(line.to);
    track.top = Math.min(track.top, line.to);
    track.bottom = Math.max(track.bottom, line.to);
    tracks.set(line.source, track);
  }
  const order = [...tracks.values()].filter((track) => track.bottom - track.top >= 1);
  // Swapping neighbours only while it helps always ends; services are few, so this is instant.
  for (let improved = true; improved;) {
    improved = false;
    for (let index = 1; index < order.length; index += 1) {
      const [left, right] = [order[index - 1], order[index]];
      if (laneCost(right, left) < laneCost(left, right)) {
        order[index - 1] = right;
        order[index] = left;
        improved = true;
      }
    }
  }
  return order.map((track) => track.source);
}

/** Straight out of the source, along the lane, straight into the stop, with round corners. */
export function linePath({ from, to }: LineEnds, lane: number, left: number, right: number, radius: number): string {
  const rise = to - from;
  if (Math.abs(rise) < 1) return `M${left} ${from}H${right}`;
  if (Math.abs(rise) < 2 * radius) {
    // Two corners do not fit into so small a step; one soft bend does.
    return `M${left} ${from}H${lane - radius}C${lane} ${from} ${lane} ${to} ${lane + radius} ${to}H${right}`;
  }
  const turn = Math.sign(rise) * radius;
  return `M${left} ${from}H${lane - radius}Q${lane} ${from} ${lane} ${from + turn}`
    + `V${to - turn}Q${lane} ${to} ${lane + radius} ${to}H${right}`;
}
