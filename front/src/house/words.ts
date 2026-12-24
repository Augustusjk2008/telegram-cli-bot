import type { LineCount } from "../chat/workSteps";
import type { BotSummary } from "../services/types";
import { answerTime, verbOf, type Deed, type HelperLife, type RoomLife } from "./activity";
import { timeAgo } from "./environment";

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
export type Line = { tone: "work" | "plea" | "new" | "rest"; verb: string; subject: string; lines?: LineCount };

export function deedLine({ doing, subject, lines }: Pick<Deed, "doing" | "subject" | "lines">): Line {
  return {
    tone: doing === "plea" ? "plea" : "work", verb: verbOf(doing), subject,
    ...(doing === "edit" && lines && lines.added + lines.removed > 0 ? { lines } : {}),
  };
}

export function atWork(helpers: readonly HelperLife[]) {
  return helpers.filter(({ status }) => status === "working" || status === "queued");
}

export function roomLine({ bot, busy, unread, life }: Pick<Resident, "bot" | "busy" | "unread" | "life">): Line {
  const [chat] = life.chats;
  // Somebody has to answer before the work goes on: that comes before everything else.
  const plea = life.chats.find(({ doing }) => doing === "plea");
  if (plea) return deedLine(plea);
  if (chat && !life.vague) return deedLine(chat);
  if (atWork(life.helpers).length > 0) return { tone: "work", verb: "帮手在忙", subject: "" };
  if (busy) return { tone: "work", verb: "工作中", subject: "" };
  if (unread) return { tone: "new", verb: "新回复", subject: "" };
  const at = answerTime(bot);
  return { tone: "rest", verb: at ? timeAgo(at) : "还没有对话", subject: "" };
}

/** What all of them are doing: only what there is, in the order of how much it matters. */
export function summary(residents: readonly Resident[]) {
  const tones = residents.map((resident) => roomLine(resident).tone);
  const count = (tone: Line["tone"]) => tones.filter((item) => item === tone).length;
  return ([["plea", "个等你确认"], ["work", "个正在工作"], ["new", "条新回复"]] as const)
    .map(([tone, text]) => ({ tone, count: count(tone), text }))
    .filter((item) => item.count > 0);
}

export function lineText({ verb, subject }: Line) {
  return subject ? `${verb} ${subject}` : verb;
}

const HELPER_STATES: Partial<Record<HelperLife["status"], string>> = { queued: "排队中", done: "已完成", failed: "失败", cancelled: "已取消" };

/** What a child agent is doing, or how its task ended. */
export function helperLine(helper: HelperLife): Line {
  const state = HELPER_STATES[helper.status];
  return state ? { tone: "rest", verb: state, subject: "" } : deedLine(helper);
}
