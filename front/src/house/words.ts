import type { BotSummary } from "../services/types";
import { answerTime, verbOf, type Deed, type HelperLife, type RoomLife } from "./activity";
import { timeAgo } from "./environment";
import type { Household } from "./stage/plan";

/** An agent with everything the page knows about it. */
export type Resident = {
  bot: BotSummary;
  name: string;
  home: Household;
  busy: boolean;
  unread: boolean;
  life: RoomLife;
};

/** What stands on the plate under a room: a verb, and what it is about. */
export type Line = { tone: "work" | "plea" | "new" | "rest"; verb: string; subject: string };

export function deedLine({ doing, subject }: Pick<Deed, "doing" | "subject">): Line {
  return { tone: doing === "plea" ? "plea" : "work", verb: verbOf(doing), subject: doing === "plea" ? "" : subject };
}

export function atWork(helpers: readonly HelperLife[]) {
  return helpers.filter(({ status }) => status === "working" || status === "queued");
}

export function roomLine({ bot, busy, unread, life }: Pick<Resident, "bot" | "busy" | "unread" | "life">): Line {
  const [chat] = life.chats;
  // Somebody has to answer before the work goes on: that comes before everything else.
  if (life.chats.some(({ doing }) => doing === "plea")) return deedLine({ doing: "plea", subject: "" });
  if (chat && !life.vague) return deedLine(chat);
  if (atWork(life.helpers).length > 0) return { tone: "work", verb: "帮手在忙", subject: "" };
  if (busy) return { tone: "work", verb: "工作中", subject: "" };
  if (unread) return { tone: "new", verb: "有新回复", subject: "" };
  const at = answerTime(bot);
  return { tone: "rest", verb: at ? timeAgo(at) : "还没有对话", subject: "" };
}

const DIGITS = "零一二三四五六七八九";

/** Numbers as they are written with a brush: 两间, 十二间, 二十一间. */
function roomsInWords(count: number) {
  if (count === 2) return "两";
  if (count < 10) return DIGITS[count];
  const [tens, ones] = [Math.floor(count / 10), count % 10];
  return count < 100 ? `${tens > 1 ? DIGITS[tens] : ""}十${ones ? DIGITS[ones] : ""}` : String(count);
}

export function houseTitle(lit: number) {
  return lit > 0 ? `${roomsInWords(lit)}间亮着灯` : "都歇下了";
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
