import { getBusyActivity, isBotBusy } from "../app/botActivity";
import { readSteps, STEP_NAMES, type StepKind, type WorkStep } from "../chat/workSteps";
import type { ActivitySnapshot, BotSummary, ChatMessageContextUsage, TeamTaskActivity } from "../services/types";
import { CLUSTER_TIER_LABELS } from "../utils/clusterTeam";
import type { GirlId } from "./girls/girl";
import { girlOf, numberOf } from "./people";
import type { Act, Doing } from "./stage/act";
import type { Attention, Ended, HelperStatus, Rest, RoomState } from "./stage/scene";

/*
 * From what the host reports to what the girls do. Whoever works does exactly what the agent did
 * last; only those without work are free to do as they like.
 */

/** A step is acted out for this long, although the agent may have needed only a moment. */
const ACTED_MS = 4_400;
const SPOKEN_MS = 2_600;
/** What was seen running stays for this long after its end, for its outcome. */
const OUTCOME_MS = 2_600;
/** A message that came in this recently is still seen arriving. */
const FRESH_MS = 9_000;
/** A call that never got an answer stops counting once this many steps have followed it. */
const FORGOTTEN_AFTER = 3;

const MINUTE = 60_000;
const DAY = 24 * 60 * MINUTE;

/** Somebody at work: what is seen, and the same in words. */
export type Deed = Act & { headline: string };

export type ChatLife = Deed & {
  id: string;
  title: string;
  girl: GirlId;
  /** The sentence the agent has just said, for as long as it takes to read it. */
  remark: string;
  /** What the turn was asked for, if the page knows. */
  asked: string;
  /** When the turn began, on the clock of this browser; 0 if the host has not said. */
  since: number;
};

export type HelperLife = Deed & { key: string; name: string; tier: string; status: HelperStatus; girl: GirlId; place: number };

export type RoomLife = {
  state: RoomState;
  chats: readonly ChatLife[];
  helpers: readonly HelperLife[];
  /** The host only says that somebody works, not on what. */
  vague: boolean;
  /** How full the context is, in per cent. */
  context?: number;
};

/** The chat that is on screen in full; it is ahead of what the host reports about its turn. */
export type LiveChat = {
  chatId: string;
  /** `null` while the page does not know of a running turn; the report may be the first to say so. */
  turn: { id: string; startedAt: string; asked: string; steps: readonly WorkStep[]; usage?: ChatMessageContextUsage } | null;
  /** The latest answer that is complete: a report may still speak of it as being written. */
  answered: string;
};

/** What the host said, and when: `at` on the clock of this browser. */
export type Report = { data: ActivitySnapshot | null; at: number };

const WORDS: Record<Doing, string> = { ...STEP_NAMES, think: "思考", plea: "等你确认" };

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

/** Agents begin nearly every command by going to a folder. What they do there is what matters. */
export const withoutFolder = (command: string) => command.replace(/^(?:cd\s+(?:"[^"]*"|'[^']*'|[^\s;&|]+)\s*(?:&&|;|\n)\s*)+(?=\S)/, "");

/** A search, `git status` or `mkdir` names no file; such a step is told as it stands. */
const namesNoFile = ({ kind, target, label, headline, command }: WorkStep) => command === undefined ? kind === "read" && target !== headline : command !== label;

/** Without a file there is nothing to write in: `mkdir` is a command like any other. */
export const kindOf = (step: WorkStep): StepKind => step.kind === "edit" && namesNoFile(step) ? "run" : step.kind;

export function verbOf(doing: Doing) {
  return WORDS[doing];
}

export function answerTime(bot: BotSummary) {
  return bot.lastAnswerTerminalAt || bot.lastAnswerCompletedAt || "";
}

/** The answer is held up until it has been read; after that time passes. */
export function restOf(bot: BotSummary, unread: boolean, now: number): Rest {
  if (unread) return "answer";
  const age = now - Date.parse(answerTime(bot));
  // Somebody who has never been asked is waiting for it.
  if (Number.isNaN(age) || age < DAY) return "rest";
  return age < 30 * DAY ? "sleep" : "away";
}

function usedPercent(usage: ChatMessageContextUsage | undefined) {
  const percent = usage?.contextUsedPercent ?? (usage?.contextLeftPercent === undefined ? undefined : 100 - usage.contextLeftPercent);
  return percent === undefined ? undefined : Math.round(Math.min(100, Math.max(0, percent)));
}

/** The report and the chat on screen number the sentences of an agent differently, so a sentence goes by its words. */
export const stepName = (step: WorkStep) => step.kind === "say" ? `say ${step.label.slice(0, 60)}` : step.id;

const IDLE: Deed = { doing: "think", step: "", age: 0, running: false, failed: false, subject: "", path: "", lines: null, headline: "" };

const STATUSES: Record<string, HelperStatus> = { queued: "queued", running: "working", completed: "done", cancelled: "cancelled" };

type Sighting = { turn: string; step: string; at: number; ran: boolean; until: number };

/** Remembers when every step was first seen, so that short ones are seen at all. */
export class Observer {
  private readonly sightings = new Map<string, Sighting>();
  private readonly remarks = new Map<string, { id: string; until: number }>();
  private readonly shares = new Map<string, number>();
  private readonly answers = new Map<string, { busy: boolean; at: string }>();

  /** What somebody does now. `offset` leads from the host's clock to the one of this browser. */
  watch(key: string, turn: string, steps: readonly WorkStep[], now: number, offset = 0): Deed {
    const step = steps.slice(-FORGOTTEN_AFTER).filter((item) => item.running).at(-1) ?? steps.at(-1);
    const id = step ? stepName(step) : "";
    let sighting = this.sightings.get(key);
    if (!sighting || sighting.turn !== turn || sighting.step !== id) {
      // What was over before anybody looked is not acted out again.
      const began = step?.running ? Date.parse(step.call.createdAt ?? "") + offset : -Infinity;
      sighting = { turn, step: id, at: sighting ? now : Number.isNaN(began) ? now : Math.min(now, began), ran: false, until: 0 };
      this.sightings.set(key, sighting);
    }
    if (step?.running) sighting.ran = true;
    else if (sighting.ran) {
      sighting.ran = false;
      sighting.until = now + OUTCOME_MS;
    }
    if (!step || (!step.running && now >= Math.max(sighting.until, sighting.at + (step.kind === "say" ? SPOKEN_MS : ACTED_MS)))) {
      return { ...IDLE, step: `after ${id}` };
    }
    const { running, failed, lines, target, label, command } = step;
    const doing = kindOf(step);
    const headline = doing === "team" ? TEAM_DEEDS[(step.call.toolName ?? "").split("__").at(-1)!] ?? step.headline : withoutFolder(step.headline);
    return {
      doing, step: id, age: (now - sighting.at) / 1000, running, failed, lines, headline,
      // The end of a path tells more than its beginning; with a command it is the other way round.
      subject: doing === "run" || doing === "team" ? headline : namesNoFile(step) ? command ?? headline : label,
      path: (doing === "read" || doing === "edit") && !namesNoFile(step) ? target : "",
    };
  }

  private listen(key: string, turn: string, steps: readonly WorkStep[], now: number) {
    const remark = steps.filter(({ kind }) => kind === "say").at(-1);
    const id = remark ? `${turn} ${stepName(remark)}` : "";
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
        girl: girlOf(task.cliType),
        place: numberOf(task.name || task.taskId),
      };
    });
  }

  /** How the work has ended that was going on before; empty until there is a new answer. */
  private outcome(bot: BotSummary, busy: boolean): Ended {
    const at = answerTime(bot);
    let last = this.answers.get(bot.alias);
    if (!last || (busy && !last.busy)) last = { busy, at };
    this.answers.set(bot.alias, { ...last, busy });
    if (last.at === at) return "";
    return bot.lastAnswerTerminalAt && bot.lastAnswerTerminalAt !== bot.lastAnswerCompletedAt ? "bad" : "ok";
  }

  /** Everything that goes on in the pane of one agent. */
  room(bot: BotSummary, report: Report, { now, unread, attention = "", live }: {
    now: number;
    unread: boolean;
    attention?: Attention;
    live?: LiveChat;
  }): RoomLife {
    const { alias } = bot;
    const { data } = report;
    const offset = data ? report.at - Date.parse(data.now) || 0 : 0;
    const item = data?.items.find((other) => other.alias === alias);
    const since = (time: string) => Date.parse(time) + offset || 0;
    const vague = !data && !live?.turn && isBotBusy(bot);

    const chats: ChatLife[] = [];
    const measure = (usage: ChatMessageContextUsage | undefined) => {
      const used = usedPercent(usage);
      if (used !== undefined) this.shares.set(alias, used);
    };
    /** What waits for an answer is the call that has not returned, if the host has reported it; it is told in full. */
    const plead = <T extends Deed>(deed: T): T => {
      const headline = deed.running ? deed.headline : "";
      return { ...deed, doing: "plea", step: "plea", subject: headline, headline };
    };
    for (const chat of item?.chats ?? []) {
      if (chat.id === live?.chatId && (live.turn || (live.answered && chat.answerId === live.answered))) continue;
      // The chat on screen knows a turn by its answer. It is the same turn, whoever tells of it first.
      const deed = this.follow(`${alias} ${chat.id}`, chat.answerId || chat.turnId, readSteps(chat.trace), now, offset);
      chats.push({
        ...(chat.waitingApproval ? plead(deed) : deed), id: chat.id, title: chat.title, asked: "", since: since(chat.startedAt), girl: girlOf(chat.cliType || bot.cliType),
      });
      measure(chat.contextUsage);
    }
    if (!data && isBotBusy(bot)) {
      const busy = getBusyActivity(bot).chats;
      for (const { id, name } of busy.length > 0 ? busy : [{ id: "main", name: "" }]) {
        if (id !== live?.chatId || !live.turn) chats.push({ ...IDLE, id, title: name, remark: "", asked: "", since: 0, girl: girlOf(bot.cliType) });
      }
    }
    if (live?.turn) {
      const { turn, chatId } = live;
      const reported = item?.chats.find((chat) => chat.id === chatId);
      const deed = this.follow(`${alias} ${chatId}`, turn.id, turn.steps, now, offset);
      // The chat on screen is the one the agent itself works on.
      chats.unshift({
        ...(reported?.waitingApproval ? plead(deed) : deed), id: chatId, title: reported?.title ?? "", asked: turn.asked, since: Date.parse(turn.startedAt) || 0,
        girl: girlOf(reported?.cliType || bot.cliType),
      });
      measure(turn.usage);
    }

    const helpers = this.helpersOf(item?.tasks ?? [], now, offset);
    const context = this.shares.get(alias);
    return {
      chats,
      helpers,
      vague,
      ...(context === undefined || chats.length === 0 ? {} : { context }),
      state: {
        girl: girlOf(bot.cliType),
        workers: chats.map(({ id, title, girl, asked, since: began, doing, step, age, running, failed, subject, path, lines }) => (
          { key: id, title: title || "主 Agent", girl, asked, fresh: began > 0 && now - began < FRESH_MS, doing, step, age, running, failed, subject, path, lines }
        )),
        helpers: helpers.map(({ key, name, tier, girl, place, status, doing, step, age, running, failed, subject, path, lines }) => (
          { key, name, tier, girl, place, status, doing, step, age, running, failed, subject, path, lines }
        )),
        rest: restOf(bot, unread, now),
        ended: this.outcome(bot, chats.length > 0),
        attention,
      },
    };
  }
}

/** The same reading as before stays the same object: a pane is only touched when something happens in it. */
export function keepSame(last: RoomLife | undefined, next: RoomLife): RoomLife {
  const plain = (life: RoomLife) => JSON.stringify(life, (key, value) => key === "age" || key === "fresh" ? undefined : key === "since" ? value > 0 : value);
  return last && plain(last) === plain(next) ? last : next;
}
