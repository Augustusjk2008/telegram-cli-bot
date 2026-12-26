import type { LineCount } from "../chat/workSteps";
import type { BotSummary } from "../services/types";
import { cliTypeLabel } from "../utils/cliType";
import { answerTime, cliOf, verbOf, wentWrong, type ChatLife, type Deed, type HelperLife, type RoomLife } from "./activity";
import { timeAgo } from "./environment";
import type { Ended, Tone } from "./sheet/orders";

export { verbOf };

/** An agent with everything the page knows about it. */
export type Resident = {
  bot: BotSummary;
  name: string;
  /** Number of its place on the wall; its clothes go by it, too. */
  place: number;
  busy: boolean;
  unread: boolean;
  life: RoomLife;
};

/** What stands under a pane: a verb, what it is about, and the lines an edit has changed. */
export type Line = { tone: "work" | "plea" | "new" | "failed" | "rest"; verb: string; subject: string; lines?: LineCount };

const BUSY: Line = { tone: "work", verb: "工作中", subject: "" };

/** What is being done, or that it has not worked. */
export const deedVerb = ({ doing, failed }: Pick<Deed, "doing" | "failed">) => failed && doing !== "plea" ? `${verbOf(doing)}失败` : verbOf(doing);

/** `vague` if the page only knows that something is being done. */
export function deedLine({ doing, failed, subject, lines }: Pick<Deed, "doing" | "failed" | "subject" | "lines">, vague = false): Line {
  if (vague && doing !== "plea") return BUSY;
  return {
    tone: doing === "plea" ? "plea" : "work", verb: deedVerb({ doing, failed }), subject,
    ...(doing === "edit" && !failed && lines && lines.added + lines.removed > 0 ? { lines } : {}),
  };
}

export function atWork(helpers: readonly HelperLife[]) {
  return helpers.filter(({ status }) => status === "working" || status === "queued");
}

/** The chat that an agent is told by. Where somebody has to answer before the work goes on, that comes before everything else. */
export const foremost = ({ chats }: Pick<RoomLife, "chats">): ChatLife | undefined => chats.find(({ doing }) => doing === "plea") ?? chats[0];

export function roomLine({ bot, busy, unread, life }: Pick<Resident, "bot" | "busy" | "unread" | "life">): Line {
  const chat = foremost(life);
  if (chat) return deedLine(chat, life.vague);
  if (atWork(life.helpers).length > 0) return { tone: "work", verb: "帮手在忙", subject: "" };
  if (busy) return BUSY;
  if (unread) return wentWrong(bot) ? { tone: "failed", verb: STATES.failed, subject: "" } : { tone: "new", verb: STATES.answer, subject: "" };
  const at = answerTime(bot);
  return { tone: "rest", verb: at ? timeAgo(at) : NEVER, subject: "" };
}

/** The clock of a chat: how long its turn has been going on, or how long somebody has been waited for. Without the call that waits nobody knows that. */
export const clockOf = ({ doing, running, began, since }: Pick<ChatLife, "doing" | "running" | "began" | "since">) => doing !== "plea" ? since : running ? began : 0;

/** How an agent is, in one word. The same names stand on its plate, in the head of the page, and in the list. */
export const NEVER = "还没有对话";
export const STATES: Record<Tone, string> = { plea: "等你确认", work: "工作中", failed: "没有完成", answer: "新回复", rest: "休息", sleep: "睡着", away: "离开" };
/** The same for a turn that has just come to an end; the host may have said nothing about how. */
export const ENDS: Record<Ended, { tone: Tone; word: string }> = { ok: { tone: "answer", word: "完成" }, bad: { tone: "failed", word: STATES.failed }, "": { tone: "rest", word: "结束" } };

/** What nobody has read yet: an answer, or that there is none because the turn has failed. */
export const newsOf = ({ bot, unread }: Pick<Resident, "bot" | "unread">) => unread ? wentWrong(bot) ? "failed" : "answer" : "";

export function stateOf({ bot, busy, unread, life }: Pick<Resident, "bot" | "busy" | "unread" | "life">): Tone {
  if (foremost(life)?.doing === "plea") return "plea";
  return busy ? "work" : newsOf({ bot, unread }) || life.rest;
}

/** How many of them are how: only what there is, in the order of how much it matters. Whoever is at work with an unread answer counts for both. */
export function summary(residents: readonly Resident[]) {
  const states = residents.map((resident) => [stateOf(resident), newsOf(resident)]);
  return (Object.keys(STATES) as Tone[])
    .map((state) => ({ state, count: states.filter((item) => item.includes(state)).length }))
    .filter(({ count }) => count > 0);
}

/** The default chat, where it stands among others. */
export const UNTITLED = "主 Agent";

const SHORT: Record<string, string> = { claude: "Claude", codex: "Codex", codex_server: "Codex Server", deepseek: "DeepSeek", antigravity: "Antigravity" };
/** The name of a CLI where there is only room for one word. */
export const cliName = (cliType: string) => SHORT[cliType] ?? cliTypeLabel(cliType);
/** The same in full. */
export const cliTitle = (cliType: string) => cliType === "deepseek" || cliType === "antigravity" ? cliTypeLabel(cliType) : cliName(cliType);

/** A remark in one line, without the marks of its formatting. */
export const plainText = (text: string) => text.replace(/```[\s\S]*?(?:```|$)/g, " … ").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/(\*\*|__|`)/g, "").replace(/^\s*(?:#{1,6}|[-*+]|>)\s+/gm, "").replace(/\s+/g, " ").trim();

/** The beginning of an answer that nobody has read yet. A turn that has failed has none. */
export const answerPreview = ({ bot, unread }: Pick<Resident, "bot" | "unread">) =>
  newsOf({ bot, unread }) === "answer" ? plainText((bot.lastAnswerPreview ?? "").replace(/<\/?(?:PLAN_DRAFT|proposed_plan)>/gi, "")) : "";

export function lineText({ verb, subject }: Line) {
  return subject ? `${verb} ${subject}` : verb;
}

const HELPER_STATES: Partial<Record<HelperLife["status"], string>> = { queued: "排队", done: "完成", failed: "失败", cancelled: "取消" };

/** What a child agent is doing, or how its task ended. */
export function helperLine(helper: HelperLife, vague = false): Line {
  const state = HELPER_STATES[helper.status];
  return state ? { tone: helper.status === "failed" ? "failed" : "rest", verb: state, subject: "" } : deedLine(helper, vague);
}

/** For somebody who is at work again. */
export const LAST_FAILED = "上一轮没有完成";

/** So much of a remark is read out. */
const REMARK = 160;

/**
 * What a bay shows, for those who cannot see it. `since` is how long the turn has been going on, in
 * minutes: the seconds would make another text of it again and again.
 */
export function bayStory({ bot, unread, life: { chats, helpers, vague } }: Resident, since: string) {
  const news = newsOf({ bot, unread });
  const [chat, ...others] = chats;
  const work = (line: Line) => {
    const { added = 0, removed = 0 } = line.lines ?? {};
    return [lineText(line), added ? `增加 ${added} 行` : "", removed ? `删除 ${removed} 行` : ""];
  };
  const context = ({ usage }: ChatLife) => usage ? `上下文已用 ${usage.percent}%` : "";
  const said = chat ? plainText(chat.said) : "";
  return [
    [cliTitle(chat?.cli ?? cliOf(bot)), chat?.usage?.model ?? "", chat?.title ? `会话 ${chat.title}` : "", since],
    chat ? [...work(deedLine(chat, vague)), context(chat)] : [],
    [said ? `刚才说：${said.length > REMARK ? `${said.slice(0, REMARK)}…` : said}` : ""],
    ...others.map((other) => [`会话 ${other.title || UNTITLED}`, ...work(deedLine(other, vague)), context(other)]),
    ...helpers.map((helper) => [`帮手 ${helper.name}`, helper.tier, cliTitle(helper.cli), ...work(helperLine(helper, vague))]),
    [news === "answer" ? "另有一条没读过的回复" : news ? LAST_FAILED : ""],
  ].map((parts) => parts.filter(Boolean).join("，")).filter(Boolean).join("。");
}
