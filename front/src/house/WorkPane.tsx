import {
  useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState, useSyncExternalStore, type CSSProperties, type ReactNode,
} from "react";
import { isBotBusy } from "../app/botActivity";
import type { ChatTranscript } from "../chat/chatHost";
import { readTraceEvent } from "../chat/readTraceEvent";
import { useTurnTrace } from "../chat/useTurnTrace";
import { readSteps } from "../chat/workSteps";
import type { TraceEventDetailLoader } from "../components/TraceEventDetail";
import type { BotSummary } from "../services/types";
import type { Feed } from "../utils/feed";
import { keepSame, Observer, type LiveChat, type Report, type RoomLife } from "./activity";
import { Carvings } from "./art/press";
import type { HouseScheme } from "./art/schemes";
import { Bust } from "./Bust";
import { LineText, useRemark } from "./Captions";
import { useDevicePixelRatio } from "./environment";
import { useLineCounts } from "./lineCounts";
import { countSteps, Slips, StepLegend, totalSteps } from "./Slips";
import { FLOOR, LEAST_WIDTH, ROOM_HEIGHT, type Household } from "./stage/plan";
import { frameSize, RoomCanvas, type Frame } from "./stage/RoomCanvas";
import type { Theatre } from "./stage/theatre";
import { formatSeconds, listTurns, turnSeconds, type Turn } from "./turns";
import { deedLine, helperLine, roomLine } from "./words";

/** Beside the conversation; on a phone a strip above it; and on a phone opened over it. */
export type PaneShape = "pane" | "strip" | "page";

const WHOLE = ROOM_HEIGHT + FLOOR;
/** A room wider than this has too much floor for one person. */
const MOST_FLOOR = 460;
/** On a phone the strip shows people from head to foot, and nothing above them. */
const STRIP = { height: 124, units: 122 };
const WRITING_MS = 12_000;

export function stageFrame({ width, height }: { width: number; height: number }, shape: PaneShape, dpr: number): Frame {
  let unit: number;
  let crop = 0;
  if (shape === "strip") {
    unit = Math.min(STRIP.height / STRIP.units, width / LEAST_WIDTH);
    crop = WHOLE - STRIP.height / unit;
  } else {
    const high = (shape === "page" ? Math.min(250, height * 0.36) : Math.min(430, Math.max(170, height * 0.43))) / WHOLE;
    unit = Math.min(width / LEAST_WIDTH, Math.max(high, Math.min(high * 1.25, width / MOST_FLOOR)));
  }
  const pixel = unit * dpr;
  return { unit, dpr, crop: Math.max(0, Math.round(crop * pixel)) / pixel, width: Math.floor(Math.min(MOST_FLOOR, width / unit) * pixel) / pixel };
}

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

/** How long the turn took; counts on while it runs. */
function Elapsed({ turn, running }: { turn: Turn; running: boolean }) {
  const [, tick] = useReducer((count: number) => count + 1, 0);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [running]);
  const seconds = turnSeconds(turn, running ? Date.now() : undefined);
  return seconds > 0 ? <span className="house-elapsed">{running ? "" : "用时 "}{formatSeconds(seconds)}</span> : null;
}

function Stage({ alias, home, life, silent, frame, scheme, theatre, still, active }: {
  alias: string;
  home: Household;
  life: RoomLife;
  /** There is no space over the heads for what they say. */
  silent: boolean;
  frame: Frame;
  scheme: HouseScheme;
  theatre: Theatre;
  still: boolean;
  active: boolean;
}) {
  const { unit, dpr } = frame;
  const carvings = useMemo(() => new Carvings(unit * dpr), [dpr, scheme, unit]);
  const speaker = silent ? undefined : life.chats.find(({ remark }) => remark);
  const { follow, bubble } = useRemark({ remark: speaker?.remark ?? "", speaker: speaker?.id ?? "", frame, most: 300, lines: 3 });
  const { across, down } = frameSize(frame);

  return (
    <div className="house-stage" style={{ width: across / dpr, height: down / dpr }}>
      <RoomCanvas
        name={alias}
        home={home}
        state={life.state}
        frame={frame}
        scheme={scheme}
        carvings={carvings}
        theatre={theatre}
        still={still}
        style={active ? { viewTransitionName: "house-stage" } as CSSProperties : undefined}
        onDraw={follow}
      />
      {bubble}
    </div>
  );
}

export function WorkPane({ bot, name, home, reports, feed, reading, draft, allowTrace, shape, active, scheme, theatre, still, children }: {
  bot: BotSummary;
  name: string;
  home: Household;
  reports: Feed<Report>;
  feed: Feed<ChatTranscript | null>;
  /** The earlier turn someone is reading in the conversation, if any. */
  reading: Feed<string>;
  /** The text that is being written to the agent. */
  draft: Feed<string>;
  allowTrace: boolean;
  shape: PaneShape;
  active: boolean;
  scheme: HouseScheme;
  theatre: Theatre;
  still: boolean;
  children?: ReactNode;
}) {
  const { alias } = bot;
  const report = useSyncExternalStore(reports.subscribe, reports.read);
  const transcript = useSyncExternalStore(feed.subscribe, feed.read);
  const messages = transcript?.messages;
  const turns = useMemo(() => listTurns(messages ?? []), [messages]);
  const [picked, setPicked] = useState("");
  const [looking, setLooking] = useState(false);
  const readingId = useSyncExternalStore(reading.subscribe, reading.read);
  // The steps keep to the turn that is being read, except while someone looks into one of them.
  useEffect(() => { if (!looking) setPicked(readingId); }, [readingId]);
  const pickedIndex = picked ? turns.findIndex((item) => item.id === picked) : -1;
  const turnIndex = pickedIndex >= 0 ? pickedIndex : turns.length - 1;
  const turn = turns[turnIndex];
  const { trace, loading, failed, retry } = useTurnTrace(alias, transcript, turn?.answer, allowTrace);
  const steps = useMemo(() => readSteps(trace), [trace]);

  // On the stage is always the turn that runs, whichever one is being read below it.
  const lastMessage = messages?.at(-1);
  const runningTurn = transcript?.streaming && lastMessage?.role === "assistant" ? turns.at(-1) : undefined;
  const running = Boolean(runningTurn) && runningTurn === turn;
  const elsewhere = useTurnTrace(alias, transcript, running ? undefined : runningTurn?.answer, allowTrace);
  const liveSteps = useMemo(() => running ? steps : readSteps(elsewhere.trace), [elsewhere.trace, running, steps]);

  const [, tick] = useReducer((count: number) => count + 1, 0);
  const busy = Boolean(transcript?.streaming) || isBotBusy(bot);
  useEffect(() => {
    if (!busy || !active) return;
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [active, busy]);

  const writing = useWriting(draft);
  const [observer] = useState(() => new Observer());
  // In the read-only view of a child agent the conversation is not the one of the person who lives here.
  const chatId = transcript && !transcript.loading && transcript.agentId === "main" ? transcript.sessionId || "main" : "";
  const live: LiveChat | undefined = chatId ? {
    chatId,
    turn: runningTurn ? { id: runningTurn.id, startedAt: runningTurn.answer.createdAt, steps: liveSteps, usage: runningTurn.answer.meta?.contextUsage }
      // The message is on its way, and there is no answer yet that anything could be written into.
      : transcript?.streaming ? { id: "", startedAt: lastMessage?.createdAt ?? "", steps: [] }
        : null,
    answered: transcript?.streaming ? "" : turns.at(-1)?.id ?? "",
  } : undefined;
  const lastLife = useRef<RoomLife | undefined>(undefined);
  const life = keepSame(lastLife.current, observer.room(bot, report, { now: Date.now(), unread: false, attention: writing, live }));
  lastLife.current = life;

  const pane = useRef<HTMLElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const element = pane.current;
    if (!element) return;
    const measure = () => {
      const { clientWidth: width, clientHeight: height } = element;
      if (width > 0 && height > 0) setSize((last) => last.width === width && last.height === height ? last : { width, height });
    };
    measure();
    const observed = new ResizeObserver(measure);
    observed.observe(element);
    return () => observed.disconnect();
  }, [shape]);
  const dpr = useDevicePixelRatio();
  const frame = useMemo(() => size.width > 0 ? stageFrame(size, shape, dpr) : null, [dpr, shape, size]);

  const client = transcript?.client;
  const agentId = transcript?.agentId;
  const turnId = turn?.id ?? "";
  const loadEvent = useCallback<TraceEventDetailLoader>(
    async (event) => client ? readTraceEvent(client, alias, turnId, event, agentId) : null,
    [agentId, alias, client, turnId],
  );
  const folded = shape === "strip";
  const linesOf = useLineCounts(turnId, steps, loadEvent, active && !folded);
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
  const status = !transcript || transcript.loading ? "正在读取…"
    : !turn ? "还没有对话"
      : !allowTrace ? "你的账号看不到执行过程"
        : loading ? "正在取出这一轮的步骤…"
          : !failed && total === 0 && !running ? "这一轮没有用到工具，直接回答了" : "";

  const [chat] = life.chats;
  const line = chat && !life.vague ? { ...deedLine(chat), ...(chat.headline ? { subject: chat.headline } : {}) } : roomLine({ bot, busy, unread: false, life });
  return (
    <section ref={pane} className="house-work" data-shape={shape} aria-label={`${name} 的房间`}>
      {frame ? (
        <Stage
          alias={alias}
          home={home}
          life={life}
          silent={folded}
          frame={frame}
          scheme={scheme}
          theatre={theatre}
          still={still}
          active={active}
        />
      ) : null}
      <div className="house-plate" data-now data-lit={busy || undefined}>
        {folded ? <strong>{name}</strong> : null}
        <LineText line={line} />
        {folded && life.chats.length > 1 ? <span className="house-notes">{life.chats.length} 个会话</span> : null}
        {runningTurn ? <Elapsed turn={runningTurn} running /> : null}
      </div>
      {folded || life.vague ? null : life.chats.slice(1).map((other) => (
        <div key={other.id} className="house-plate" data-now data-lit>
          <em>{other.title || "主 Agent"}</em>
          <LineText line={deedLine(other)} />
          {other.since > 0 ? <span className="house-elapsed">{formatSeconds((Date.now() - other.since) / 1000)}</span> : null}
        </div>
      ))}
      {!folded && life.helpers.length > 0 ? (
        <ul className="house-team" aria-label="帮手" data-many={life.helpers.length > 4 || undefined}>
          {life.helpers.map((helper) => (
            <li key={helper.key} data-status={helper.status}>
              <Bust look={helper.look} lit={helper.status === "working"} height={26} scheme={scheme} />
              <strong>{helper.name}</strong>
              <span>{helper.tier}</span>
              <LineText line={helperLine(helper)} />
            </li>
          ))}
        </ul>
      ) : null}
      {folded ? null : (
        <>
          <header className="house-turn">
            {turn?.question ? <p className="house-question" title={turn.question.slice(0, 600)}>{turn.question}</p> : null}
            {status ? <p className="house-turn-status" role="status">{status}</p> : null}
            {failed ? <p className="house-turn-status">步骤没有取到。<button type="button" onClick={retry}>重试</button></p> : null}
            {total > 0 ? (
              <div className="house-turn-work">
                <StepLegend counts={counts} />
                {changed.added || changed.removed ? <span>{changed.partial ? "至少 " : ""}<ins>+{changed.added}</ins> <del>−{changed.removed}</del></span> : null}
              </div>
            ) : null}
            {turn ? (
              <div className="house-turn-pages">
                <button type="button" aria-label="上一轮" disabled={turnIndex <= 0} onClick={() => setPicked(turns[turnIndex - 1].id)}>‹</button>
                <span>第 {turnIndex + 1} 轮，共 {turns.length} 轮</span>
                <button
                  type="button"
                  aria-label="下一轮"
                  disabled={turnIndex >= turns.length - 1}
                  onClick={() => setPicked(turnIndex + 1 >= turns.length - 1 ? "" : turns[turnIndex + 1].id)}
                >›</button>
                {running ? null : <Elapsed turn={turn} running={false} />}
              </div>
            ) : null}
          </header>
          <Slips
            turnId={turnId}
            steps={steps}
            linesOf={linesOf}
            running={running}
            shown={running && chat ? steps.findIndex(({ id }) => id === chat.step) : -1}
            load={loadEvent}
            onOpen={setLooking}
          />
        </>
      )}
      {children}
    </section>
  );
}
