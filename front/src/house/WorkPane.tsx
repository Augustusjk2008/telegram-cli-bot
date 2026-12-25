import {
  memo, useCallback, useEffect, useMemo, useReducer, useRef, useState, useSyncExternalStore,
} from "react";
import { isBotBusy } from "../app/botActivity";
import type { ChatTranscript } from "../chat/chatHost";
import { readTraceEvent } from "../chat/readTraceEvent";
import { useTurnTrace } from "../chat/useTurnTrace";
import type { LineCount, WorkStep } from "../chat/workSteps";
import type { TraceEventDetailLoader } from "../components/TraceEventDetail";
import type { BotSummary } from "../services/types";
import { parseUserMessageDisplay } from "../utils/chatUserMessage";
import type { Feed } from "../utils/feed";
import { answerTime, keepSame, Observer, stepName, stepsOf, type LiveChat, type Report, type RoomLife } from "./activity";
import { at, BayWords, LineText } from "./Bay";
import { plateTone, type Guest } from "./casting";
import { lasted } from "./clock";
import { Course, type Bounds, type StepCounts } from "./Course";
import { useLineCounts } from "./lineCounts";
import { COURSE, LINE, type Bay, type RoomPlan } from "./plan";
import type { Attention, Box } from "./sheet/orders";
import { countSteps, StepLegend, StepList, totalSteps } from "./StepList";
import { Elapsed } from "./time";
import { endOf, listTurns, turnSeconds, type Turn } from "./turns";
import { atWork, clockOf, deedLine, deedVerb, ENDS, foremost, NEVER, plainText, roomLine, stateOf, STATES, UNTITLED, type Line } from "./words";

const WRITING_MS = 12_000;
/** So many messages of a conversation the host sends, the last ones. */
const LAST_MESSAGES = 50;

/** Somebody is writing to the agent; after a while without a new letter they are not. */
function useWriting(draft: Feed<string>) {
  const [writing, setWriting] = useState(false);
  useEffect(() => {
    let timer = 0;
    const end = draft.subscribe(() => {
      window.clearTimeout(timer);
      const text = draft.read().trim();
      setWriting(Boolean(text));
      if (text) timer = window.setTimeout(() => setWriting(false), WRITING_MS);
    });
    return () => {
      end();
      window.clearTimeout(timer);
    };
  }, [draft]);
  return writing;
}

/**
 * The execution details of a turn. At its end the conversation keeps only their number, and the host
 * needs a moment to send them again, or does not answer: until then they stay what they were.
 */
function useLastTrace(...of: Parameters<typeof useTurnTrace>): ReturnType<typeof useTurnTrace> {
  const now = useTurnTrace(...of);
  const id = of[2]?.id ?? "";
  const last = useRef({ id, trace: now.trace });
  if (last.current.id === id && (now.loading || now.failed) && now.trace.length < last.current.trace.length) return { ...now, trace: last.current.trace, loading: false, failed: false };
  last.current = { id, trace: now.trace };
  return now;
}

/** Everything the pane of an opened agent knows about its turn and its work. */
type RoomWork = {
  life: RoomLife;
  attention: Attention;
  busy: boolean;
  line: Line;
  /** The work on the stage belongs to another chat than the one that is open beside it. */
  elsewhere: boolean;
  turn: Turn | undefined;
  turnIndex: number;
  turns: readonly Turn[];
  /** The conversation is known from its first turn on, so that they can be counted. */
  whole: boolean;
  onPick: (id: string) => void;
  running: boolean;
  turnId: string;
  bounds: Bounds;
  steps: readonly WorkStep[];
  linesOf: (step: WorkStep) => LineCount | null;
  load: TraceEventDetailLoader;
  shown: number;
  counts: StepCounts;
  total: number;
  changed: { added: number; removed: number; partial: boolean };
  status: string;
  /** How the turn that is being read has ended; empty while it runs. */
  ended: ReturnType<typeof endOf>;
  failed: boolean;
  /** This account may know what was done in it. */
  traced: boolean;
  retry: () => void;
  setLooking: (open: boolean) => void;
};

/** What the transcript on screen adds to what the host reports, and the turn that is being read. */
export function useRoomWork({ bot, reports, feed, reading, draft, allowTrace, active, portrait, folded }: {
  bot: BotSummary;
  reports: Feed<Report>;
  feed: Feed<ChatTranscript | null>;
  /** The earlier turn someone is reading in the conversation, if any. */
  reading: Feed<string>;
  /** The text that is being written to the agent. */
  draft: Feed<string>;
  allowTrace: boolean;
  active: boolean;
  /** A phone: only one chat at a time is told in full. */
  portrait: boolean;
  /** On a phone the pane is only a strip: its turn and steps are not in sight. */
  folded: boolean;
}): RoomWork {
  const { alias } = bot;
  const report = useSyncExternalStore(reports.subscribe, reports.read);
  const transcript = useSyncExternalStore(feed.subscribe, feed.read);
  const messages = transcript?.messages;
  const turns = useMemo(() => listTurns(messages ?? []), [messages]);
  const [picked, setPicked] = useState("");
  const [open, setLooking] = useState(false);
  const looking = open && !folded;
  const readingId = useSyncExternalStore(reading.subscribe, reading.read);
  /** Where the conversation stood when the steps last followed it, or were told to show another turn. */
  const followed = useRef(readingId);
  const onPick = useCallback((id: string) => {
    followed.current = reading.read();
    setPicked(id);
  }, [reading]);
  // The steps keep to the turn that is being read. While someone looks into one of them they wait with that.
  useEffect(() => { if (!looking && readingId !== followed.current) onPick(readingId); }, [looking, onPick, readingId]);
  const pickedIndex = picked ? turns.findIndex((item) => item.id === picked) : -1;
  const turnIndex = pickedIndex >= 0 ? pickedIndex : turns.length - 1;
  const turn = turns[turnIndex];
  const { trace, loading, failed, retry } = useLastTrace(alias, transcript, turn?.answer, allowTrace);
  const steps = useMemo(() => stepsOf(trace), [trace]);

  // On the stage is always the turn that runs, whichever one is being read below it.
  const lastMessage = messages?.at(-1);
  const runningTurn = transcript?.streaming && lastMessage?.role === "assistant" ? turns.at(-1) : undefined;
  const running = Boolean(runningTurn) && runningTurn === turn;
  // Whoever is at the end of the conversation sees the new turn begin there, and here.
  const runningId = runningTurn?.id ?? "";
  useEffect(() => { if (runningId && !reading.read()) onPick(""); }, [onPick, reading, runningId]);
  const other = useTurnTrace(alias, transcript, running ? undefined : runningTurn?.answer, allowTrace);
  const liveSteps = useMemo(() => running ? steps : stepsOf(other.trace), [other.trace, running, steps]);

  const [, tick] = useReducer((count: number) => count + 1, 0);
  const busy = Boolean(transcript?.streaming) || isBotBusy(bot);
  useEffect(() => {
    if (!busy || !active) return;
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [active, busy]);

  const writing = useWriting(draft);
  const attention: Attention = writing ? "spoken" : "";
  const [observer] = useState(() => new Observer());
  // The read-only view of a child agent does not show a conversation of this agent.
  const chatId = transcript && !transcript.loading && transcript.agentId === "main" ? transcript.sessionId || "main" : "";
  const live: LiveChat | undefined = chatId ? {
    chatId,
    turn: runningTurn ? { id: runningTurn.id, startedAt: runningTurn.answer.createdAt, asked: runningTurn.question, steps: liveSteps, usage: runningTurn.answer.meta?.contextUsage }
      // The message is on its way, and there is no answer yet that anything could be written into.
      : transcript?.streaming ? { id: "", startedAt: lastMessage?.createdAt ?? "", asked: lastMessage?.role === "user" ? parseUserMessageDisplay(lastMessage.text).visibleText : "", steps: [] }
        : null,
    answered: transcript?.streaming ? "" : turns.at(-1)?.id ?? "",
  } : undefined;
  const lastLife = useRef<RoomLife | undefined>(undefined);
  const seen = observer.room(bot, report, { now: Date.now(), unread: false, live, blind: !allowTrace });
  const first = foremost(seen);
  // There the picture, the window and the line under them belong to the chat that waits for an answer, if there is one.
  const life = keepSame(lastLife.current, portrait && first !== seen.chats[0] ? { ...seen, chats: [first!, ...seen.chats.filter((chat) => chat !== first)] } : seen);
  lastLife.current = life;

  const client = transcript?.client;
  const agentId = transcript?.agentId;
  const turnId = turn?.id ?? "";
  const load = useCallback<TraceEventDetailLoader>(
    async (event) => client ? readTraceEvent(client, alias, turnId, event, agentId) : null,
    [agentId, alias, client, turnId],
  );
  const linesOf = useLineCounts(turnId, steps, load, active && !folded);
  const counts = useMemo(() => countSteps(steps), [steps]);
  const total = totalSteps(counts);
  const changed = useMemo(() => {
    const sum = { added: 0, removed: 0, partial: false };
    for (const lines of steps.map(linesOf)) {
      sum.added += lines?.added ?? 0;
      sum.removed += lines?.removed ?? 0;
      if (!lines) sum.partial = true;
    }
    return sum;
  }, [linesOf, steps]);
  const ended = turn && !running ? endOf(turn) : "";
  // While it runs its answer may still carry the time of this computer.
  const began = turn && !running ? Date.parse(turn.answer.createdAt) : NaN;
  const bounds: Bounds = { began, ended: turn ? began + turnSeconds(turn) * 1000 : NaN };
  const status = !transcript || transcript.loading ? "正在读取…"
    // The conversation may also be empty because it did not arrive.
    : !turn ? answerTime(bot) ? "" : NEVER
      : !allowTrace ? "你的账号看不到执行过程"
        : loading ? "正在取出这一轮的步骤…"
          : ended === "ok" && !failed && total === 0 ? "这一轮没有用到工具，直接回答了" : "";
  /** The first message of a conversation that was no longer than what the host sends. */
  const beginning = useRef<string>(undefined);
  if (messages && messages.length < LAST_MESSAGES) beginning.current = messages[0]?.id;

  const [chat] = life.chats;
  const line = chat && !life.vague ? { ...deedLine(chat), ...(chat.headline ? { subject: chat.headline } : {}) } : roomLine({ bot, busy, unread: false, life });
  const elsewhere = Boolean(chat && transcript && !transcript.loading) && chat.id !== chatId;
  // The steps of another chat may go by the same numbers.
  const shown = running && chat && !elsewhere ? steps.map(stepName).lastIndexOf(chat.step) : -1;
  return {
    life, attention, busy, line, elsewhere, turn, turnIndex, turns, whole: messages?.[0]?.id === beginning.current, onPick, running, turnId, bounds, steps, linesOf, load,
    shown, counts, total, changed, status, ended, failed, traced: allowTrace, retry, setLooking,
  };
}

const ARROWS = { back: "M6 1 1.5 6 6 11", on: "M2 1 6.5 6 2 11" };

function PageButton({ label, way, to, onPick }: { label: string; way: keyof typeof ARROWS; to: string | undefined; onPick: (id: string) => void }) {
  return (
    // Where the way ends the button stays what the keys have reached.
    <button type="button" aria-label={label} aria-disabled={to === undefined || undefined} onClick={() => { if (to !== undefined) onPick(to); }}>
      <svg viewBox="0 0 8 12" width="8" height="12" aria-hidden="true"><path d={ARROWS[way]} /></svg>
    </button>
  );
}

/** The way to the turns before and after the one that is being read. */
function Pages({ work: { turns, turnIndex, whole, onPick } }: { work: RoomWork }) {
  if (turnIndex < 0) return null;
  const back = turns.length - turnIndex;
  return (
    <div className="house-turn-pages">
      <PageButton label="上一轮" way="back" to={turns[turnIndex - 1]?.id} onPick={onPick} />
      <span>{whole ? `第 ${turnIndex + 1} 轮，共 ${turns.length} 轮` : back > 1 ? `倒数第 ${back} 轮` : "最近一轮"}</span>
      {/* On the latest turn the steps follow the conversation again. */}
      <PageButton label="下一轮" way="on" to={turnIndex + 1 === turns.length - 1 ? "" : turns[turnIndex + 1]?.id} onPick={onPick} />
    </div>
  );
}

/** What was asked in the turn that is being read, and what it took. Where there is room for it, beside whoever rests, its course is written down. */
function TurnHead({ work, box, below, paged, onOpen }: { work: RoomWork; box: Box; below: boolean; paged: boolean; onOpen: (index: number) => void }) {
  const { turn, changed } = work;
  const took = turn && !work.running ? turnSeconds(turn) : 0;
  const recorded = Boolean(turn) && work.traced && !work.failed && box.w >= COURSE.w && box.h >= COURSE.h;
  return (
    <header className="house-turn" data-below={below || undefined} data-recorded={recorded || undefined} data-narrow={box.w < 250 || undefined} data-low={box.h < 50 || undefined} style={at(box)}>
      {turn?.question ? <p className="house-question" title={turn.question.slice(0, 600)}>{turn.question}</p> : null}
      {paged ? <Pages work={work} /> : null}
      <div className="house-turn-work">
        {work.status ? <p className="house-turn-status" role="status">{work.status}</p> : null}
        {work.ended === "bad" ? <b className="house-turn-bad">{ENDS.bad.word}</b> : null}
        {work.ended === "stopped" ? <p>已停止</p> : null}
        {work.failed ? <p className="house-turn-status">步骤没有取到。<button type="button" onClick={work.retry}>重试</button></p> : null}
        {work.total > 0 && !recorded ? <StepLegend counts={work.counts} /> : null}
        {changed.added || changed.removed ? (
          <span>{changed.partial ? "至少 " : ""}{changed.added ? <ins>+{changed.added}</ins> : null} {changed.removed ? <del>−{changed.removed}</del> : null}</span>
        ) : null}
        {took > 0 ? <span>用时 {lasted(took)}</span> : null}
      </div>
      {recorded ? <Course turnId={work.turnId} steps={work.steps} counts={work.counts} bounds={work.bounds} w={box.w} onPick={onOpen} /> : null}
    </header>
  );
}

/** So many of them; where the line is tight, 个 gives way. */
function Several({ count, of }: { count: number; of: string }) {
  return <>{count} <i>个</i>{of}</>;
}

/** On a phone: how she is and what she does, in one line under her, and what she has said last. */
function PhoneLine({ work, guest, bay, unfolded, paged, box, onToggle }: { work: RoomWork; guest: Guest; bay: Bay; unfolded: boolean; paged: boolean; box: Box; onToggle: () => void }) {
  const { resident, over } = guest;
  const { life } = resident;
  const [chat] = over || life.vague ? [] : life.chats;
  const state = stateOf(resident);
  const helpers = atWork(life.helpers).length;
  const lost = life.helpers.filter(({ status }) => status === "failed").length;
  const tone = plateTone(guest);
  const word = over ? ENDS[life.ended].word
    : state === "plea" || !chat ? STATES[state] : deedVerb(chat);
  const since = chat ? clockOf(chat) : 0;
  const { line } = work;
  const words = plainText((over ?? life).chats[0]?.said ?? "");
  const below = box.h > LINE.usual;
  // In a low window there is no second line for them. The window over it has the subject in its title; her words are nowhere else then.
  const said = !below && !bay.say && !over && !work.elsewhere && chat?.doing !== "say" ? words : "";
  // Who else works for this agent, and is not in the picture.
  const told = over || bay.rows.length > 0;
  const chats = told || life.chats.length < 2 ? 0 : life.chats.length;
  const crew = !told && helpers + lost > 0;
  return (
    <div className="house-phone-line" data-many={(chats > 0 && crew) || undefined} style={at(box)}>
      <p className="house-tag" data-tone={tone}><b>{word}</b>{since ? <time><Elapsed since={since} /></time> : null}</p>
      {chat && (chat.title || work.elsewhere) ? <em>{chat.title || UNTITLED}</em> : null}
      {/* The word before it is the verb already, and a remark that is being made stands in full below. */}
      {said ? <q>{said}</q> : <LineText line={chat || line.verb === word ? { ...line, verb: "", ...(below && chat?.doing === "say" ? { subject: "" } : {}) } : line} />}
      {chat?.usage ? <span className="house-notes house-phone-context">上下文 {chat.usage.percent}%</span> : null}
      {chats > 0 ? <span className="house-notes"><Several count={chats} of="会话" /></span> : null}
      {crew ? <span className="house-notes">{helpers > 0 ? <Several count={helpers} of="帮手" /> : "帮手"}{lost > 0 ? <><em aria-hidden="true">✗{lost}</em><span className="sr-only">，{lost} 个失败</span></> : null}</span> : null}
      {paged ? <Pages work={work} /> : null}
      <button type="button" className="house-unfold" aria-expanded={unfolded} onClick={onToggle}>{unfolded ? "收起" : "步骤"}</button>
      {below && words ? <q data-below={box.h > LINE.told ? "2" : "1"}><span>{words}</span></q> : null}
    </div>
  );
}

/** The words, the turn and the steps of one opened agent. Her picture and her window are drawn by the stage. */
export const WorkPane = memo(function WorkPane({ name, plan, work, guest, unfolded, onToggle }: {
  name: string;
  plan: RoomPlan;
  work: RoomWork;
  guest: Guest;
  unfolded: boolean;
  onToggle: () => void;
}) {
  const { resident, over } = guest;
  const life = over ?? resident.life;
  const [chat] = life.chats;
  // The main chat has no title of its own. It is named only while another one is open beside it.
  const title = chat?.title && chat.title !== UNTITLED ? chat.title : work.elsewhere ? UNTITLED : "";
  const named = useMemo<Guest>(() => {
    if (over || !chat || chat.title === title) return guest;
    return { resident: { ...resident, life: { ...life, chats: [{ ...chat, title }, ...life.chats.slice(1)] } }, over };
  }, [chat, guest, life, over, resident, title]);
  // Beside whoever rests on a phone there is no room for the pages: they stand in the line below.
  const beside = Boolean(plan.line && plan.turn && plan.turn.y < plan.line.y);
  /** Once the steps have been opened, on a phone, they are only folded away again. */
  const wanted = useRef(false);
  if (plan.steps) wanted.current = true;
  const opener = useRef<(index: number) => void>(null);
  const openStep = useCallback((index: number) => opener.current?.(index), []);
  return (
    <section className="house-work" aria-label={`${name} 的工作`}>
      <div className="house-pane-bay" data-idle={!chat && atWork(life.helpers).length === 0 || undefined} style={at(plan.bay.box)}>
        <BayWords guest={named} bay={plan.bay} named={false} />
      </div>
      {plan.line ? <PhoneLine work={work} guest={guest} bay={plan.bay} unfolded={unfolded} paged={beside && unfolded} box={plan.line} onToggle={onToggle} /> : null}
      {plan.turn && (work.turn || !beside || unfolded) ? <TurnHead work={work} box={plan.turn} below={plan.turn.y >= plan.bay.box.y + plan.bay.box.h} paged={!beside} onOpen={openStep} /> : null}
      {wanted.current ? (
        <StepList
          turnId={work.turnId}
          steps={work.steps}
          linesOf={work.linesOf}
          running={work.running}
          bounds={work.bounds}
          shown={work.shown}
          load={work.load}
          onOpen={work.setLooking}
          opener={opener}
          hidden={!plan.steps}
          style={plan.steps ? at(plan.steps) : undefined}
          width={plan.pane.w}
        />
      ) : null}
    </section>
  );
});
