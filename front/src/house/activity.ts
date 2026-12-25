import { getBusyActivity, isBotBusy } from "../app/botActivity";
import { readSteps, STEP_NAMES, type StepKind, type WorkStep } from "../chat/workSteps";
import type { ActivitySnapshot, BotSummary, ChatMessageContextUsage, TeamTaskActivity } from "../services/types";
import { CLUSTER_TIER_LABELS } from "../utils/clusterTeam";
import { toolCallView, toolOutcome } from "../utils/toolCallView";
import type { GirlId } from "./girls/girl";
import { girlOf, numberOf } from "./people";
import type { Ended, Rest } from "./sheet/orders";
import type { Act, Doing, Earlier } from "./stage/act";
import { excerptOf, lineOf, NOTHING, SEARCHES, type Excerpt } from "./stage/text";
import { here } from "./time";

/*
 * From what the host reports to what the girls do. Whoever works does exactly what the agent did
 * last; only those without work are free to do as they like.
 */

/** A step is acted out for this long, although the agent may have needed only a moment. */
const ACTED_MS = 4_400;
const SPOKEN_MS = 2_600;
/** What was seen running stays for this long after its end, for its outcome. */
const OUTCOME_MS = 2_600;
const FRESH_MS = 9_000;
/** A call that never got an answer no longer runs once so many steps after it are over. */
const FORGOTTEN_AFTER = 3;

/** The steps of a turn as the page tells them everywhere. */
export function stepsOf(trace: Parameters<typeof readSteps>[0]): WorkStep[] {
  let over = 0;
  return readSteps(trace).reverse().map((step) => {
    if (!step.running) over += 1;
    return step.running && over >= FORGOTTEN_AFTER ? { ...step, running: false } : step;
  }).reverse();
}

const MINUTE = 60_000;
const DAY = 24 * 60 * MINUTE;

/** Somebody at work: what is seen, and the same in words. */
export type Deed = Act & {
  headline: string;
  /** While she thinks or speaks: the step that is still in her window. */
  before: Act | null;
  /** What is in the window. */
  text: Excerpt;
};

/** A step in the list of the last ones. Times are those of the host, so that the same step stays the same. */
export type Past = { kind: StepKind; subject: string; failed: boolean; running: boolean; at: number; took: number };

/** How full the context of a chat is, in per cent, and what else its CLI says about it. */
type Usage = { percent: number; used: string; window: string; model: string };

export type ChatLife = Deed & {
  id: string;
  /** Empty for the default chat: it is the agent itself. */
  title: string;
  girl: GirlId;
  /** The CLI it runs, in the host's words. */
  cli: string;
  /** What the agent has said last; it stays until it says something else or the turn ends. */
  said: string;
  /** The last steps, oldest first. */
  steps: readonly Past[];
  /** Those before the one in her window, with the first or the last lines of what came of them. */
  earlier: readonly Earlier[];
  usage?: Usage;
  /** What the turn was asked for, if the page knows. */
  asked: string;
  /** When the turn began, on the clock of this browser; 0 if the host has not said. */
  since: number;
  /** Another one means that she has been asked something new. */
  turn: string;
};

type HelperStatus = "queued" | "working" | "done" | "failed" | "cancelled";
export type HelperLife = Deed & {
  key: string;
  name: string;
  tier: string;
  cli: string;
  status: HelperStatus;
  girl: GirlId;
  place: number;
  /** When she was sent for, like that of a chat. */
  since: number;
};

export type RoomLife = {
  /** The girl of the agent's own CLI. */
  girl: GirlId;
  chats: readonly ChatLife[];
  helpers: readonly HelperLife[];
  /** The page only knows that somebody works, not on what: the host cannot say it, or this account may not see it. */
  vague: boolean;
  rest: Rest;
  ended: Ended;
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
/** From the clock of the host to the one of this browser. */
export const offsetOf = ({ data, at }: Report) => data ? at - Date.parse(data.now) || 0 : 0;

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
  new_agent_session: "给帮手开新会话",
  get_agent_tiers: "查看档位",
  update_agent_tier: "调整档位",
};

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
/** The same on the clock of this browser; NaN for somebody who has never been asked. */
export const answeredAt = (bot: BotSummary) => here(answerTime(bot));
/** Whether the last turn has failed. The host counts it among those that came to an end, but not among the answers; one that somebody has stopped is in neither. */
export const wentWrong = ({ lastAnswerTerminalAt: end, lastAnswerCompletedAt: answer }: BotSummary) => Boolean(end) && end !== answer;

/** What an agent works with, as far as the list knows it: a chat may have another CLI than its agent. */
export const cliOf = (bot: BotSummary) => getBusyActivity(bot).chats[0]?.cliType || bot.cliType;

/** The answer is held up until it has been read; after that time passes. */
function restOf(bot: BotSummary, unread: boolean, now: number): Rest {
  if (unread) return "answer";
  const age = now - answeredAt(bot);
  // Somebody who has never been asked is waiting for it.
  if (Number.isNaN(age) || age < DAY) return "rest";
  return age < 30 * DAY ? "sleep" : "away";
}

function usageOf(usage: ChatMessageContextUsage | undefined): Usage | undefined {
  const percent = usage?.contextUsedPercent ?? (usage?.contextLeftPercent === undefined ? undefined : 100 - usage.contextLeftPercent);
  if (!usage || percent === undefined) return undefined;
  return { percent: Math.round(Math.min(100, Math.max(0, percent))), used: usage.usedDisplay ?? "", window: usage.windowDisplay ?? "", model: usage.model ?? "" };
}

/** The report and the chat on screen number the sentences of an agent differently, so a sentence goes by its words. */
export const stepName = (step: WorkStep) => step.kind === "say" ? `say ${step.label.slice(0, 60)}` : step.id;

const IDLE: Deed = { doing: "think", step: "", began: 0, took: 0, running: false, failed: false, subject: "", path: "", lines: null, headline: "", before: null, text: NOTHING };

/** Whether nobody has told the end of a step: it has no answer, or one that says that it goes on. Those that are forgotten are among them; see `stepsOf`. */
export const unsure = ({ kind, result }: WorkStep) => kind !== "say" && (!result || Boolean(toolOutcome(result).stillRunning));

/** Seconds between the call and its answer; 0 if nobody knows. Some hosts write both down at the same moment. */
function tookOf(step: WorkStep) {
  if (unsure(step)) return 0;
  const { call, result } = step;
  const seconds = (Date.parse(result?.createdAt ?? "") - Date.parse(call.createdAt ?? "")) / 1000;
  return seconds > 0 ? seconds : 0;
}

/** Few commands begin with something that only prepares them. */
const PREPARES = /^(?:(?:cd|export|set|umask|source|\.)\s|[A-Za-z_]\w*=)/;

/** The command of a step in one line. What prepares it may end with its line, and a headline knows no lines any more. */
function commandOf({ headline, call }: WorkStep) {
  const view = PREPARES.test(headline) ? toolCallView(call) : null;
  return view?.kind === "command" && view.commands.length ? lineOf(view.commands.join(";\n")) : headline;
}

/** What a tool was called with; CLIs put that one level deeper, under names of their own. */
function givenTo({ payload }: WorkStep["call"]) {
  const all = (payload ?? {}) as Record<string, unknown>;
  return ([all.arguments, all.input, all.parameters].find((value) => value && typeof value === "object") ?? all) as Record<string, unknown>;
}

/** What is looked for and where, as one would type it; empty for a step that is no search. */
function searchOf(step: WorkStep) {
  const { kind, command, call, target, label, headline } = step;
  if (kind !== "read") return "";
  if (command !== undefined) return SEARCHES.test(commandOf(step)) && !SEARCHES.test(target) ? commandOf(step) : "";
  const { pattern, query } = givenTo(call);
  const words = [pattern, query].find((value) => typeof value === "string" && value);
  return words ? `"${words}"${target === headline ? ` ${label}` : ""}` : "";
}

/** What a step is about, in a line of its own. */
export function headlineOf(step: WorkStep) {
  if (kindOf(step) !== "team") return searchOf(step) || commandOf(step);
  // The CLI's own helpers come with a few words on what they are for.
  const { description } = givenTo(step.call);
  return TEAM_DEEDS[(step.call.toolName ?? "").split("__").at(-1)!] ?? (typeof description === "string" && description.trim() ? description.trim() : step.headline);
}

/** The end of a path tells more than its beginning; with a command it is the other way round. */
function subjectOf(step: WorkStep) {
  const doing = kindOf(step);
  return doing === "run" || doing === "team" || searchOf(step) ? headlineOf(step) : namesNoFile(step) ? step.command ?? headlineOf(step) : step.label;
}

/** A step as it is acted out. */
function actOf(step: WorkStep, began = 0): Act {
  const doing = kindOf(step);
  const { running, failed, lines, target, label } = step;
  // A patch of several files is not told as a change of the first one.
  const file = (doing === "read" || doing === "edit") && !namesNoFile(step) && !searchOf(step) && target.replace(/[\\/]+$/, "").endsWith(label);
  return { doing, step: stepName(step), began, took: tookOf(step), running, unsure: unsure(step), failed, lines, subject: subjectOf(step), path: file ? target : "" };
}

/** So many of the last steps are listed beside somebody at work. */
const LISTED = 16;
const pastOf = (steps: readonly WorkStep[]): Past[] => steps.filter(({ kind }) => kind !== "say").slice(-LISTED).map((step) => ({
  kind: kindOf(step), subject: subjectOf(step), failed: step.failed, running: step.running, at: Date.parse(step.call.createdAt ?? "") || 0, took: tookOf(step),
}));

/** So many steps are kept above the one in her window, and so many rows of each. */
const EARLIER = 6;
const LEFT = 3;
/**
 * `shown` is the step in the window, and `text` what stands there: whoever reads a file and then
 * changes it would see the same rows twice. The end of an output tells more than its beginning, if it is known.
 */
function earlierOf(steps: readonly WorkStep[], shown: string, text: Excerpt): Earlier[] {
  const own = steps.filter(({ kind }) => kind !== "say");
  const at = own.findIndex((step) => stepName(step) === shown);
  const here = new Set(text.lines.map((line) => line.text.trim()));
  return own.slice(Math.max(0, at - EARLIER), Math.max(0, at)).map((step) => {
    const { doing, step: name, subject, path, lines, unsure: open, failed, took } = actOf(step);
    const { lines: rows, more } = excerptOf(step);
    const told = rows.filter(({ kind, text: row }) => kind !== "command" && kind !== "gap" && kind !== "file" && row.trim() && !here.has(row.trim()) && (doing !== "edit" || kind !== "text"));
    return { doing, step: name, subject, path, lines, unsure: open, failed, took, text: doing === "run" && !more ? told.slice(-LEFT) : told.slice(0, LEFT) };
  });
}

const STATUSES: Record<string, HelperStatus> = { queued: "queued", running: "working", completed: "done", cancelled: "cancelled" };

type Sighting = { turn: string; step: string; at: number; ran: boolean; until: number };

/** Remembers when every step was first seen, so that short ones are seen at all. */
export class Observer {
  private readonly sightings = new Map<string, Sighting>();
  private readonly remarks = new Map<string, { turn: string; said: string }>();
  private readonly usages = new Map<string, { turn: string; usage: Usage }>();
  private readonly answers = new Map<string, { turns: readonly string[]; at: string; left: number }>();

  /** What somebody does now. `offset` leads from the host's clock to the one of this browser. */
  watch(key: string, turn: string, steps: readonly WorkStep[], now: number, offset = 0): Deed {
    const step = steps.filter((item) => item.running).at(-1) ?? steps.at(-1);
    const id = step ? stepName(step) : "";
    let sighting = this.sightings.get(key);
    if (!sighting || sighting.turn !== turn || sighting.step !== id) {
      // What was over before anybody looked is not acted out again.
      sighting = { turn, step: id, at: sighting ? now : -Infinity, ran: false, until: 0 };
      this.sightings.set(key, sighting);
    }
    if (step?.running) {
      // As old as the host says, for the page may have looked away.
      const began = Date.parse(step.call.createdAt ?? "") + offset;
      if (!sighting.ran) sighting.at = Math.min(now, Number.isNaN(began) ? sighting.at === -Infinity ? now : sighting.at : began);
      sighting.ran = true;
    } else if (sighting.ran) {
      sighting.ran = false;
      sighting.until = now + OUTCOME_MS;
    }
    // Whatever she says or thinks, the last step that left something to see is still there.
    const last = step?.kind === "say" ? steps.filter(({ kind }) => kind !== "say").at(-1) : step;
    const text = last ? excerptOf(last) : NOTHING;
    if (!step || (!step.running && now >= Math.max(sighting.until, sighting.at + (step.kind === "say" ? SPOKEN_MS : ACTED_MS)))) {
      return { ...IDLE, step: `after ${id}`, before: last ? actOf(last) : null, text };
    }
    return { ...actOf(step, sighting.at), headline: headlineOf(step), before: last && last !== step ? actOf(last) : null, text };
  }

  /** What was said last. The report only holds the latest events, so it is remembered for as long as the turn lasts. */
  private listen(key: string, turn: string, steps: readonly WorkStep[]) {
    const said = steps.filter(({ kind }) => kind === "say").at(-1)?.headline ?? "";
    const last = this.remarks.get(key);
    if (last?.turn === turn && !said) return last.said;
    this.remarks.set(key, { turn, said });
    return said;
  }

  private follow(key: string, turn: string, steps: readonly WorkStep[], now: number, offset = 0) {
    const deed = this.watch(key, turn, steps, now, offset);
    return { ...deed, said: this.listen(key, turn, steps), steps: pastOf(steps), earlier: earlierOf(steps, (deed.before ?? deed).step, deed.text) };
  }

  private helpersOf(tasks: readonly TeamTaskActivity[], now: number, offset: number): HelperLife[] {
    return tasks.map((task) => {
      const status = STATUSES[task.status] ?? "failed";
      const deed = this.watch(`task ${task.taskId}`, task.taskId, stepsOf(task.trace), now, offset);
      return {
        ...deed,
        key: task.taskId,
        name: task.name,
        tier: CLUSTER_TIER_LABELS[task.modelTier as keyof typeof CLUSTER_TIER_LABELS] ?? task.modelTier,
        cli: task.cliType,
        status,
        girl: girlOf(task.cliType),
        place: numberOf(task.name || task.taskId),
        since: Date.parse(task.startedAt) + offset || 0,
      };
    });
  }

  /**
   * How the work has ended that was going on before; empty until there is a new answer. The host only
   * tells of the last one, whichever chat it was in. `seen` is the time of the host when these chats
   * were all there were: an answer that is older belongs to another one.
   */
  private outcome(bot: BotSummary, chats: readonly ChatLife[], seen: number, reported: boolean): Ended {
    const at = answerTime(bot);
    const turns = chats.map(({ id, turn }) => `${id} ${turn}`);
    let last = this.answers.get(bot.alias);
    const gone = last?.turns.filter((turn) => !turns.includes(turn)).length ?? 0;
    // The list may be ahead of the first report about a turn, and already hold how it has ended. Without a report nobody knows the clock of the host.
    const ahead = reported && turns.length > 0 && Date.parse(at) > seen;
    if (!last) last = { turns, at: ahead ? "" : at, left: 0 };
    else if (turns.length > 0 && !last.turns.length) last = { turns, at: ahead ? last.at : at, left: seen };
    else if (turns.length > 0 && gone > 0) last = { ...last, left: seen };
    // Several at once, and nobody knows whose answer it is.
    else if (gone > 1) last = { ...last, left: Infinity };
    this.answers.set(bot.alias, { ...last, turns });
    if (last.at === at || Date.parse(at) <= last.left) return "";
    return wentWrong(bot) ? "bad" : "ok";
  }

  /** Everything that goes on in the pane of one agent. */
  room(bot: BotSummary, report: Report, { now, unread, live, blind }: {
    now: number;
    unread: boolean;
    live?: LiveChat;
    /** This account may not see what an agent does. */
    blind?: boolean;
  }): RoomLife {
    const { alias } = bot;
    const { data } = report;
    const offset = offsetOf(report);
    const item = data?.items.find((other) => other.alias === alias);
    const since = (time: string) => Date.parse(time) + offset || 0;
    const vague = blind || bot.canOperate === false || (!data && !live?.turn && isBotBusy(bot));

    const chats: ChatLife[] = [];
    /** A report without it does not mean that the context is empty; but another turn may have begun a new one. */
    const measure = (chatId: string, turn: string, given: ChatMessageContextUsage | undefined): { usage?: Usage } => {
      const key = `${alias} ${chatId}`;
      const last = this.usages.get(key);
      const usage = usageOf(given) ?? (last?.turn === turn ? last.usage : undefined);
      if (!usage) return {};
      this.usages.set(key, { turn, usage });
      return { usage };
    };
    const titleOf = (chatId: string, title: string) => chatId === "main" ? "" : title;
    /** What waits for an answer is the call that has not returned, if the host has reported it; it is told in full. */
    const plead = <T extends Deed>(deed: T): T => ({
      ...deed, doing: "plea", step: "plea", before: null,
      ...(deed.running ? { subject: deed.headline } : { subject: "", headline: "", path: "", lines: null, text: NOTHING }),
    });
    for (const chat of item?.chats ?? []) {
      if (chat.id === live?.chatId && (live.turn || (live.answered && chat.answerId === live.answered))) continue;
      // The chat on screen knows a turn by its answer. It is the same turn, whoever tells of it first.
      const turn = chat.answerId || chat.turnId;
      const deed = this.follow(`${alias} ${chat.id}`, turn, stepsOf(chat.trace), now, offset);
      chats.push({
        ...(chat.waitingApproval ? plead(deed) : deed), id: chat.id, title: titleOf(chat.id, chat.title), asked: "", since: since(chat.startedAt), turn,
        girl: girlOf(chat.cliType || bot.cliType), cli: chat.cliType || bot.cliType, ...measure(chat.id, turn, chat.contextUsage),
      });
    }
    if (!data && isBotBusy(bot)) {
      const busy = getBusyActivity(bot).chats;
      for (const { id, name, cliType } of busy.length > 0 ? busy : [{ id: "main", name: "", cliType: "" }]) {
        const cli = cliType || bot.cliType;
        if (id !== live?.chatId || !live.turn) chats.push({ ...IDLE, id, title: titleOf(id, name), said: "", steps: [], earlier: [], asked: "", since: 0, turn: "", girl: girlOf(cli), cli });
      }
    }
    if (live?.turn) {
      const { turn, chatId } = live;
      const reported = item?.chats.find((chat) => chat.id === chatId);
      const deed = this.follow(`${alias} ${chatId}`, turn.id, turn.steps, now, offset);
      // The chat on screen is the one the agent itself works on.
      chats.unshift({
        ...(reported?.waitingApproval ? plead(deed) : deed), id: chatId, title: titleOf(chatId, reported?.title ?? ""), asked: turn.asked, turn: turn.id,
        since: reported && (reported.answerId || reported.turnId) === turn.id && since(reported.startedAt) || Date.parse(turn.startedAt) || 0,
        girl: girlOf(reported?.cliType || bot.cliType), cli: reported?.cliType || bot.cliType, ...measure(chatId, turn.id, turn.usage ?? reported?.contextUsage),
      });
    }

    // Those who are finished stand below the others: where there is little room, they are the ones who are only counted.
    const tasks = this.helpersOf(item?.tasks ?? [], now, offset);
    const over = ({ status }: HelperLife) => status !== "working" && status !== "queued";
    const helpers = [...tasks.filter((helper) => !over(helper)), ...tasks.filter(over)];
    // Beside the first chat those that wait for an answer come first, for the same reason.
    const waits = ({ doing }: ChatLife, i: number) => i === 0 ? 0 : doing === "plea" ? 1 : 2;
    return {
      girl: girlOf(cliOf(bot)), chats: [0, 1, 2].flatMap((place) => chats.filter((chat, i) => waits(chat, i) === place)), helpers, vague,
      rest: restOf(bot, unread, now),
      // The chat on screen is ahead of the report. Without one the list tells of both, the work and the last answer.
      ended: this.outcome(bot, chats, live?.turn ? now - offset : Date.parse(data ? data.now : answerTime(bot)) || 0, Boolean(data)),
    };
  }
}

/** What was sent this recently, a message or a task, is still seen arriving. */
export const isFresh = ({ since }: { since: number }, now = Date.now()) => since > 0 && now - since < FRESH_MS;

/** The same reading as before stays the same object: a pane is only touched when something happens in it. */
export function keepSame(last: RoomLife | undefined, next: RoomLife): RoomLife {
  // Every report puts the clock of the host a little elsewhere.
  const plain = (life: RoomLife) => JSON.stringify(life, (key, value) => key === "since" || key === "began" ? value > 0 : value);
  return last && plain(last) === plain(next) ? last : next;
}
