import type { BotSummary } from "../services/types";
import { cliTypeLabel } from "../utils/cliType";

export type BotActivityChange = Pick<BotSummary, "activityStatus" | "busyAgentIds" | "busyAgentNames" | "busyAgentCount"> & {
  agentId?: string;
  agentName?: string;
};

export type BotAgentActivityOverride = {
  name: string;
  busy: boolean;
  updatedAt: number;
};

export type BotAgentActivityOverrides = Record<string, Record<string, BotAgentActivityOverride>>;

const BOT_AGENT_ACTIVITY_TTL_MS = 2 * 60 * 1000;

export function isBotBusy(bot: BotSummary) {
  return bot.activityStatus === "busy" || bot.status === "busy" || Boolean(
    bot.busyAgentCount || bot.busyAgentIds?.length || bot.busyAgentNames?.length || bot.busyChatSessions?.length,
  );
}

/** A running top-level chat: the default chat (`main`) or a named Web chat. */
export type BusyChatActivity = {
  id: string;
  /** "主 Agent" for the default chat, otherwise the chat title (with an ID suffix when titles repeat). */
  name: string;
  cliType: string;
  /** Display label of the effective CLI, empty when the host does not report it. */
  tool: string;
};

/** A running cluster child agent, named by its team role when known. */
export type BusySubAgentActivity = { id: string; name: string };

export type BotBusyActivity = { chats: BusyChatActivity[]; subAgents: BusySubAgentActivity[] };

const NO_BUSY_ACTIVITY: BotBusyActivity = { chats: [], subAgents: [] };

/** What is running on a Bot, split into top-level chats and cluster child agents. */
export function getBusyActivity(bot: BotSummary): BotBusyActivity {
  if (bot.canOperate === false) return NO_BUSY_ACTIVITY;
  const ids = bot.busyAgentIds || [];
  const names = bot.busyAgentNames || [];
  const subAgents: BusySubAgentActivity[] = [];
  ids.forEach((id, index) => {
    if (id !== "main") subAgents.push({ id, name: String(names[index] || id).trim() || id });
  });
  const sessions = bot.busyChatSessions;
  if (!sessions) {
    // Older hosts only report agent IDs: the physical main agent stands for the default chat.
    const chats = ids.includes("main") ? [{ id: "main", name: "主 Agent", cliType: "", tool: "" }] : [];
    return { chats, subAgents };
  }
  const chats = sessions.map((chat) => {
    const repeated = sessions.some((other) => other.id !== chat.id && other.title === chat.title);
    const name = chat.id === "main" ? "主 Agent" : `${chat.title}${repeated ? ` · ${chat.id.slice(-8)}` : ""}`;
    const cliType = chat.effectiveCliType || "";
    const tool = cliType === "unknown" ? "未知工具" : cliTypeLabel(cliType);
    return { id: chat.id, name, cliType, tool };
  });
  return { chats, subAgents };
}

/** Full text labels of the running chats and child agents, for search and assistive text. */
export function busyActivityLabels(activity: BotBusyActivity): string[] {
  return [
    ...activity.chats.map((chat) => {
      const name = chat.id === "main" ? chat.name : `Agent「${chat.name}」`;
      return chat.tool ? `${name}（${chat.tool}）` : name;
    }),
    ...activity.subAgents.map((agent) => `子 Agent「${agent.name}」`),
  ];
}

export function getBusyActivityNames(bot: BotSummary): string[] {
  return busyActivityLabels(getBusyActivity(bot));
}

function isOffline(bot: BotSummary) {
  return bot.serviceStatus === "offline" || bot.status === "offline";
}

function normalizeAgentId(agentId: string | undefined) {
  const trimmed = String(agentId || "").trim();
  return trimmed || "main";
}

function normalizeAgentName(name: string | undefined, agentId: string) {
  const trimmed = String(name || "").trim();
  if (trimmed) {
    return trimmed;
  }
  return agentId === "main" ? "主 agent" : agentId;
}

function collectBackendBusyAgents(bot: BotSummary) {
  const busyById = new Map<string, string>();
  const ids = bot.busyAgentIds || [];
  const names = bot.busyAgentNames || [];

  ids.forEach((id, index) => {
    const agentId = normalizeAgentId(id);
    busyById.set(agentId, normalizeAgentName(names[index], agentId));
  });

  if (busyById.size === 0 && (bot.activityStatus === "busy" || bot.status === "busy")) {
    busyById.set("main", "主 agent");
  }

  return busyById;
}

export function updateBotAgentActivityOverrides(
  previous: BotAgentActivityOverrides,
  alias: string,
  activity: BotActivityChange,
  now = Date.now(),
): BotAgentActivityOverrides {
  const agentId = normalizeAgentId(activity.agentId || activity.busyAgentIds?.[0]);
  const agentName = normalizeAgentName(activity.agentName || activity.busyAgentNames?.[0], agentId);
  const busy = activity.activityStatus === "busy" || (activity.busyAgentCount || 0) > 0;
  const currentBotOverrides = previous[alias] || {};
  const nextBotOverrides = { ...currentBotOverrides };

  if (busy) {
    nextBotOverrides[agentId] = {
      name: agentName,
      busy: true,
      updatedAt: now,
    };
  } else {
    delete nextBotOverrides[agentId];
  }

  const next = { ...previous };
  if (Object.keys(nextBotOverrides).length > 0) {
    next[alias] = nextBotOverrides;
  } else {
    delete next[alias];
  }
  return next;
}

export function mergeBotActivity(
  bot: BotSummary,
  overrides: Record<string, BotAgentActivityOverride> | undefined,
  now = Date.now(),
): BotSummary {
  // The session-aware snapshot identifies every running chat, including turns in other tabs.
  if (bot.busyChatSessions !== undefined) return bot;
  const busyById = collectBackendBusyAgents(bot);

  Object.entries(overrides || {}).forEach(([agentId, activity]) => {
    if (!activity.busy || now - activity.updatedAt > BOT_AGENT_ACTIVITY_TTL_MS) {
      return;
    }
    const normalizedId = normalizeAgentId(agentId);
    busyById.set(normalizedId, normalizeAgentName(activity.name, normalizedId));
  });

  const backendCount = bot.busyAgentCount || 0;
  const busyAgentIds = Array.from(busyById.keys());
  const busyAgentNames = Array.from(busyById.values());
  const busyAgentCount = Math.max(backendCount, busyAgentIds.length);
  const busy = busyAgentCount > 0 || bot.activityStatus === "busy" || bot.status === "busy";
  const offline = isOffline(bot);

  return {
    ...bot,
    activityStatus: busy ? "busy" : "idle",
    busyAgentIds,
    busyAgentNames,
    busyAgentCount,
    status: busy ? "busy" : offline ? "offline" : "running",
    lastActiveText: busy ? "处理中" : offline ? "离线" : "运行中",
  };
}

export function applyBotActivityOverrides(
  bots: BotSummary[],
  overrides: BotAgentActivityOverrides,
  now = Date.now(),
) {
  return bots.map((bot) => mergeBotActivity(bot, overrides[bot.alias], now));
}
