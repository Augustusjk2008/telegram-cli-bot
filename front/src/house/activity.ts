import { getBusyActivity, isBotBusy } from "../app/botActivity";
import { readSteps, STEP_NAMES, type WorkStep } from "../chat/workSteps";
import type { ActivitySnapshot, BotSummary, ChatMessageContextUsage, TeamTaskActivity } from "../services/types";
import { CLUSTER_TIER_LABELS } from "../utils/clusterTeam";
import { helperLook } from "./people";
import type { Doing, HelperState, HelperStatus, Rest, RoomState } from "./stage/scene";

/*
 * From what the host reports to what the people in the house do. Everybody who works does exactly
 * what the agent did last; only those without work are free to do as they like.
 */

/** A step is acted out for this long, although the agent may have needed only a moment. */
const ACTED_MS = 4_400;
const SPOKEN_MS = 2_600;
/** A message that came in this recently is still seen arriving. */
const FRESH_MS = 9_000;
/** A call that never got an answer stops counting once this many steps have followed it. */
const FORGOTTEN_AFTER = 3;

const MINUTE = 60_000;
const DAY = 24 * 60 * MINUTE;

/** One person at work: what is seen, and the same in words. */
export type Deed = {
  doing: Doing;
  /** Changes with every step. */
  step: string;
  /** Seconds since it began. */
  age: number;
  /** What the step works on: short, and in full. */
  subject: string;
  headline: string;
};

export type ChatLife = Deed & {
  id: string;
  title: string;
  /** The sentence the agent has just said, for as long as it takes to read it. */
  remark: string;
  /** When the turn began, on the clock of this browser; 0 if the host has not said. */
  since: number;
};

export type HelperLife = Deed & { key: string; name: string; tier: string; status: HelperStatus; look: HelperState["look"] };

export type RoomLife = {
  state: RoomState;
  chats: readonly ChatLife[];
  helpers: readonly HelperLife[];
  /** The host only says that somebody works, not on what. */
  vague: boolean;
};

/** The chat that is on screen in full; it is ahead of what the host reports about its turn. */
export type LiveChat = {
  chatId: string;
  /** `null` while the page does not know of a running turn; the report may be the first to say so. */
  turn: { id: string; startedAt: string; steps: readonly WorkStep[]; usage?: ChatMessageContextUsage } | null;
  /** The latest answer that is complete: a report may still speak of it as being written. */
  answered: string;
};

/** What the host said, and when: `at` on the clock of this browser. */
export type Report = { data: ActivitySnapshot | null; at: number };

const WORDS: Partial<Record<Doing, string>> = { ...STEP_NAMES, think: "正在想", plea: "等你确认", say: "说" };

/** What an agent does with its team, by the tool it uses for it. */
const TEAM_DEEDS: Record<string, string> = {
  ask_agent: "分派任务",
  wait_agent_messages: "等帮手回话",
  poll_agent_tasks: "看帮手的进展",
  configure_team: "召集帮手",
  list_agents: "清点帮手",
  cluster_status: "清点帮手",
  cancel_agent_task: "叫停帮手",
  get_agent_tiers: "查看档位",
  update_agent_tier: "调整档位",
};

export function verbOf(doing: Doing) {
  return WORDS[doing]!;
}

export function answerTime(bot: BotSummary) {
  return bot.lastAnswerTerminalAt || bot.lastAnswerCompletedAt || "";
}

/** Tea by candlelight while there is an answer to be read, or just after one; then time passes. */
export function restOf(bot: BotSummary, unread: boolean, now: number): Rest {
  const age = now - Date.parse(answerTime(bot));
  if (unread || age < 10 * MINUTE) return "tea";
  // Somebody who has never been asked is waiting for it.
  if (Number.isNaN(age) || age < DAY) return "pastime";
  return age < 30 * DAY ? "sleep" : "away";
}

function usedShare(usage: ChatMessageContextUsage | undefined) {
  const percent = usage?.contextUsedPercent ?? (usage?.contextLeftPercent === undefined ? undefined : 100 - usage.contextLeftPercent);
  return percent === undefined ? undefined : Math.min(1, Math.max(0, percent / 100));
}

const STATUSES: Record<string, HelperStatus> = { queued: "queued", running: "working", completed: "done", cancelled: "cancelled" };

type Sighting = { turn: string; step: string; at: number };

/** Remembers when every step was first seen, so that short ones are seen at all. */
export class Observer {
  private readonly sightings = new Map<string, Sighting>();
  private readonly remarks = new Map<string, { id: string; until: number }>();
  private readonly piles = new Map<string, number>();

  /** What somebody does now. `offset` leads from the host's clock to the one of this browser. */
  watch(key: string, turn: string, steps: readonly WorkStep[], now: number, offset = 0): Deed {
    const step = steps.slice(-FORGOTTEN_AFTER).filter((item) => item.running).at(-1) ?? steps.at(-1);
    const id = step?.id ?? "";
    let sighting = this.sightings.get(key);
    if (!sighting || sighting.turn !== turn || sighting.step !== id) {
      // What was over before anybody looked is not acted out again.
      const began = step?.running ? Date.parse(step.call.createdAt ?? "") + offset : -Infinity;
      sighting = { turn, step: id, at: sighting ? now : Number.isNaN(began) ? now : Math.min(now, began) };
      this.sightings.set(key, sighting);
    }
    const passed = now - sighting.at;
    if (step && (step.running || passed < (step.kind === "say" ? SPOKEN_MS : ACTED_MS))) {
      const deed = TEAM_DEEDS[(step.call.toolName ?? "").split("__").at(-1)!];
      const headline = step.kind === "team" && deed ? deed : step.headline;
      // The end of a path tells more than its beginning; with a command it is the other way round.
      return { doing: step.kind, step: id, age: passed / 1000, subject: step.kind === "run" || step.kind === "team" ? headline : step.label, headline };
    }
    return { doing: "think", step: `after ${id}`, age: 0, subject: "", headline: "" };
  }

  private listen(key: string, turn: string, steps: readonly WorkStep[], now: number) {
    const remark = steps.filter(({ kind }) => kind === "say").at(-1);
    const id = remark ? `${turn} ${remark.id}` : "";
    let heard = this.remarks.get(key);
    if (heard?.id !== id) {
      // What was said before anybody listened is only repeated if nothing has happened since.
      const missed = !heard && steps.at(-1) !== remark;
      heard = { id, until: remark && !missed ? now + Math.min(13_000, 3_200 + remark.label.length * 70) : 0 };
      this.remarks.set(key, heard);
    }
    return remark && now < heard.until ? remark.label : "";
  }

  private follow(key: string, turn: string, steps: readonly WorkStep[], now: number, offset = 0) {
    return { ...this.watch(key, turn, steps, now, offset), remark: this.listen(key, turn, steps, now) };
  }

  private helpersOf(tasks: readonly TeamTaskActivity[], now: number, offset: number): HelperLife[] {
    return tasks.map((task) => {
      const status = STATUSES[task.status] ?? "failed";
      const deed = this.watch(`task ${task.taskId}`, task.taskId, readSteps(task.trace), now, offset);
      return {
        ...deed,
        key: task.taskId,
        name: task.name,
        tier: CLUSTER_TIER_LABELS[task.modelTier as keyof typeof CLUSTER_TIER_LABELS] ?? task.modelTier,
        status,
        look: helperLook(task.name || task.taskId, task.modelTier),
      };
    });
  }

  /** Everything that goes on in the room of one agent. */
  room(bot: BotSummary, report: Report, { now, unread, attention = false, live }: {
    now: number;
    unread: boolean;
    attention?: boolean;
    live?: LiveChat;
  }): RoomLife {
    const { data } = report;
    const offset = data ? report.at - Date.parse(data.now) || 0 : 0;
    const item = data?.items.find(({ alias }) => alias === bot.alias);
    const since = (time: string) => Date.parse(time) + offset || 0;
    const vague = !data && !live?.turn && isBotBusy(bot);

    const chats: ChatLife[] = [];
    const fresh = new Set<string>();
    const add = (id: string, title: string, began: number, deed: Deed & { remark: string }) => {
      if (began > 0 && now - began < FRESH_MS) fresh.add(id);
      chats.push({ ...deed, id, title, since: began });
    };
    for (const chat of item?.chats ?? []) {
      if (chat.id === live?.chatId && (live.turn || (live.answered && chat.answerId === live.answered))) continue;
      const deed = this.follow(`${bot.alias} ${chat.id}`, chat.turnId, readSteps(chat.trace), now, offset);
      add(chat.id, chat.title, since(chat.startedAt), chat.waitingApproval ? { ...deed, doing: "plea", step: "plea" } : deed);
      const used = usedShare(chat.contextUsage);
      if (used !== undefined) this.piles.set(bot.alias, used);
    }
    if (!data && isBotBusy(bot)) {
      const busy = getBusyActivity(bot).chats;
      for (const { id, name } of busy.length > 0 ? busy : [{ id: "main", name: "" }]) {
        if (id !== live?.chatId || !live.turn) add(id, name, 0, { doing: "think", step: "", age: 0, subject: "", headline: "", remark: "" });
      }
    }
    if (live?.turn) {
      const { turn } = live;
      const reported = item?.chats.find((chat) => chat.id === live.chatId);
      const deed = this.follow(`${bot.alias} ${live.chatId}`, turn.id, turn.steps, now);
      const began = Date.parse(turn.startedAt) || 0;
      const title = reported?.title ?? "";
      const pleads = Boolean(reported?.waitingApproval);
      if (began > 0 && now - began < FRESH_MS) fresh.add(live.chatId);
      // The chat on screen is the one the agent itself works on.
      chats.unshift({ ...(pleads ? { ...deed, doing: "plea" as const, step: "plea" } : deed), id: live.chatId, title, since: began });
      const used = usedShare(turn.usage);
      if (used !== undefined) this.piles.set(bot.alias, used);
    }

    const helpers = this.helpersOf(item?.tasks ?? [], now, offset);
    return {
      chats,
      helpers,
      vague,
      state: {
        workers: chats.map(({ id, doing, step, age }) => ({ key: id, doing, step, age, fresh: fresh.has(id) })),
        helpers: helpers.map(({ key, look, status, doing, step }) => ({ key, look, status, doing, step })),
        rest: restOf(bot, unread, now),
        pile: Math.round((this.piles.get(bot.alias) ?? 0.16) * 24) / 24,
        attention,
      },
    };
  }
}

/** The same reading as before stays the same object: a room is only touched when something happens in it. */
export function keepSame(last: RoomLife | undefined, next: RoomLife): RoomLife {
  const plain = (life: RoomLife) => JSON.stringify(life, (key, value) => key === "age" || key === "fresh" ? undefined : key === "since" ? value > 0 : value);
  return last && plain(last) === plain(next) ? last : next;
}
