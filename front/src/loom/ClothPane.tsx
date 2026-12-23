import {
  memo, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState, useSyncExternalStore,
  type CSSProperties, type FocusEvent, type KeyboardEvent, type ReactNode,
} from "react";
import type { ChatTranscript } from "../chat/chatHost";
import { readTraceEvent } from "../chat/readTraceEvent";
import { useTurnTrace } from "../chat/useTurnTrace";
import { readSteps, STEP_NAMES, type LineCount, type WorkStep } from "../chat/workSteps";
import type { TraceEventDetailLoader } from "../components/TraceEventDetail";
import type { Feed } from "../utils/feed";
import { clothColors } from "./dyes";
import { prefersReducedMotion, SchemeContext, useDevicePixelRatio } from "./environment";
import { useLineCounts } from "./lineCounts";
import { StepDetail } from "./StepDetail";
import { Shuttle } from "./Shuttle";
import { countSteps, StepLegend, totalSteps } from "./Swatch";
import { formatSeconds, listTurns, turnSeconds, type Turn } from "./turns";
import { weaveHeading, weaveTurn, type StepBand } from "./weave/compose";
import { devicePitch, renderCloth } from "./weave/renderer";

const SELVEDGE = 11;
const WARP_GROUPS = 7;
const FRINGE = 26;
/** An opened slit never takes more of the pane than this. */
const SLIT_SHARE = 0.62;

type Cut = { pitch: number; threads: number; rows: number; label: number };
const CUTS = {
  /** Beside the conversation. */
  pane: { pitch: 4, threads: 34, rows: 8, label: 124 },
  /** On a phone, folded above the conversation: the name, or the work while it is being done. */
  strip: { pitch: 3, threads: 17, rows: 8, label: 48 },
  /** On a phone, opened over the conversation. */
  page: { pitch: 3, threads: 30, rows: 11, label: 124 },
} satisfies Record<string, Cut>;
export type ClothCut = keyof typeof CUTS;

function bandText(step: WorkStep, lines: LineCount | null) {
  const change = lines && (lines.added || lines.removed) ? `，增加 ${lines.added} 行，删除 ${lines.removed} 行` : "";
  return `${STEP_NAMES[step.kind]} ${step.headline.slice(0, 160)}${change}${step.failed ? "，失败" : ""}`;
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
  return <span>{running ? "正在织" : seconds > 0 ? "用时" : ""}{seconds > 0 ? ` ${formatSeconds(seconds)}` : ""}</span>;
}

/** Notes on the selvedge, where mills print them: lines changed, failures and every tenth step. */
function SelvedgeNote({ step, lines, number }: { step: WorkStep; lines: LineCount | null; number: number }) {
  if (step.failed) return <span className="loom-note" data-failed>断纬</span>;
  if (lines && (lines.added || lines.removed)) {
    return (
      <span className="loom-note" data-change>
        {lines.added ? <i>+{lines.added}</i> : null}
        {lines.removed ? <i>−{lines.removed}</i> : null}
      </span>
    );
  }
  return number > 0 && number % 10 === 0 ? <span className="loom-note" data-long={number > 999 || undefined}>{number}</span> : null;
}

const Bands = memo(function Bands({ bands, from, to, numbers, linesOf, top, pitch, openId, onOpen }: {
  bands: StepBand[];
  from: number;
  to: number;
  numbers: number[];
  linesOf: (step: WorkStep) => LineCount | null;
  top: number;
  pitch: number;
  openId: string;
  onOpen: (id: string) => void;
}) {
  return bands.slice(from, to).map((band, offset) => {
    const { step } = band;
    const index = from + offset;
    const lines = linesOf(step);
    return (
      <button
        key={`${index}:${step.id}`}
        type="button"
        className="loom-band"
        data-kind={step.kind}
        data-step={index}
        tabIndex={index === bands.length - 1 ? 0 : -1}
        aria-label={bandText(step, lines)}
        aria-expanded={openId === step.id}
        style={{ top: top + band.top * pitch, height: band.rows * pitch }}
        onClick={() => onOpen(step.id)}
      >
        <span className="loom-band-text" aria-hidden="true">
          <b>{STEP_NAMES[step.kind]}</b>
          <span>{step.kind === "say" ? step.label : step.headline}</span>
        </span>
        <SelvedgeNote step={step} lines={lines} number={numbers[index]} />
      </button>
    );
  });
});

export function ClothPane({ alias, name, dye, feed, reading, allowTrace, cut: cutName, visible, children }: {
  alias: string;
  name: string;
  dye: string;
  feed: Feed<ChatTranscript | null>;
  /** The earlier turn someone is reading in the conversation, if any. */
  reading: Feed<string>;
  allowTrace: boolean;
  cut: ClothCut;
  visible: boolean;
  children?: ReactNode;
}) {
  const transcript = useSyncExternalStore(feed.subscribe, feed.read);
  const messages = transcript?.messages;
  const turns = useMemo(() => listTurns(messages ?? []), [messages]);
  const [picked, setPicked] = useState("");
  const readingId = useSyncExternalStore(reading.subscribe, reading.read);
  const pickedIndex = picked ? turns.findIndex((item) => item.id === picked) : -1;
  const turnIndex = pickedIndex >= 0 ? pickedIndex : turns.length - 1;
  const turn = turns[turnIndex];
  const running = Boolean(turn && transcript?.streaming && turnIndex === turns.length - 1);
  const { trace, loading, failed, retry } = useTurnTrace(alias, transcript, turn?.answer, allowTrace);
  const steps = useMemo(() => readSteps(trace), [trace]);

  const pane = useRef<HTMLElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const lower = useRef<HTMLDivElement>(null);
  const slitBox = useRef<HTMLDivElement>(null);
  const slitContent = useRef<HTMLDivElement>(null);
  const fell = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [openId, setOpenId] = useState("");
  const [slitHeight, setSlitHeight] = useState(0);
  const [labelHeight, setLabelHeight] = useState(0);
  /** The cloth leaves room for its label, however narrow the pane is. */
  const measureLabel = useCallback((element: HTMLElement | null) => {
    if (!element) return;
    const observer = new ResizeObserver(() => setLabelHeight(element.offsetHeight));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const dpr = useDevicePixelRatio();
  const scheme = useContext(SchemeContext);
  const cut = CUTS[cutName];
  const folded = cutName === "strip";
  const pitch = devicePitch(cut.pitch, dpr) / dpr;
  const warps = Math.ceil(size.width / pitch);
  const footRows = Math.ceil(Math.max(cut.label, folded ? 0 : labelHeight + 14) / pitch);
  const heading = useMemo(
    () => weaveHeading(name, { warps: Math.max(48, warps), selvedge: SELVEDGE, threads: cut.threads, footRows }),
    [cut, footRows, name, warps],
  );
  const woven = useMemo(
    () => weaveTurn(steps, {
      warps: Math.max(48, warps), left: 5, right: SELVEDGE + 4, columns: WARP_GROUPS, rows: cut.rows, selvedge: SELVEDGE,
    }),
    [cut, steps, warps],
  );
  const numbers = useMemo(() => {
    let count = 0;
    return steps.map((step) => step.kind === "say" ? 0 : (count += 1));
  }, [steps]);
  const bodyTop = heading.draft.picks * pitch;
  const openIndex = openId ? woven.bands.findIndex((band) => band.step.id === openId) : -1;
  const openBand = woven.bands[openIndex];
  const cutAt = openBand ? bodyTop + (openBand.top + openBand.rows) * pitch : 0;
  const tail = running ? Math.max(FRINGE, size.height * 0.4) : FRINGE;
  const clothHeight = bodyTop + woven.draft.picks * pitch;

  // Everything that moves lives here, so weaving and scrolling never render the bands again.
  const motion = useRef({ woven: 0, gap: 0, cut: 0, frame: 0, last: 0 });
  const target = { woven: woven.draft.picks, gap: openBand ? slitHeight : 0 };
  const scene = useRef({ size, dpr, pitch, cut, heading, woven, bodyTop, running, dye, scheme, target, openId });
  scene.current = { size, dpr, pitch, cut, heading, woven, bodyTop, running, dye, scheme, target, openId };

  const draw = useCallback(() => {
    const now = scene.current;
    const { gap, cut: slitAt, woven: rows } = motion.current;
    const scroll = scroller.current?.scrollTop ?? 0;
    const { width, height } = now.size;
    if (!canvas.current || width === 0) return;
    renderCloth(canvas.current, {
      width, height, dpr: now.dpr, pitch: now.cut.pitch,
      pieces: [
        { draft: now.heading.draft, top: -scroll },
        { draft: now.woven.draft, top: now.bodyTop - scroll, woven: rows },
      ],
      ...clothColors(now.dye, now.scheme),
      drape: 0.16, foldWidth: 190, phase: 0.8, seed: 5,
      // On the loom the warps are stretched to the bottom; a finished cloth ends in a fringe.
      warpTail: now.running || rows < now.target.woven ? Math.max(FRINGE, height) : FRINGE,
      slit: gap > 0 ? { at: slitAt - scroll, gap } : undefined,
    });
    if (lower.current) lower.current.style.transform = `translateY(${gap}px)`;
    if (slitBox.current) slitBox.current.style.height = `${gap}px`;
    if (fell.current) {
      const edge = now.bodyTop + rows * now.pitch;
      fell.current.style.top = `${edge + (slitAt < edge ? gap : 0)}px`;
    }
  }, []);

  const settle = useCallback(() => {
    const state = motion.current;
    if (state.frame) return;
    const still = prefersReducedMotion();
    state.last = performance.now();
    const tick = (time: number) => {
      const { target: goal, size: view, bodyTop: top, pitch: thread } = scene.current;
      const elapsed = Math.min(60, Math.max(1, time - state.last));
      state.last = time;
      const scroll = scroller.current?.scrollTop ?? 0;
      const inView = Math.min(goal.woven, Math.max(0, (scroll + view.height - top) / thread));
      if (still || state.woven >= inView - 0.5) state.woven = goal.woven;
      else state.woven += Math.max(0.6, (inView - state.woven) * (1 - Math.exp(-elapsed / 150)));
      state.gap += (goal.gap - state.gap) * (still ? 1 : 1 - Math.exp(-elapsed / 55));
      if (Math.abs(goal.gap - state.gap) < 0.6) state.gap = goal.gap;
      draw();
      state.frame = state.woven !== goal.woven || state.gap !== goal.gap ? window.requestAnimationFrame(tick) : 0;
    };
    state.frame = window.requestAnimationFrame(tick);
  }, [draw]);

  useEffect(() => () => {
    window.cancelAnimationFrame(motion.current.frame);
    motion.current.frame = 0;
  }, []);

  useLayoutEffect(() => {
    const element = pane.current;
    if (!element) return;
    const measure = () => {
      const { clientWidth: width, clientHeight: height } = element;
      if (width > 0 && height > 0) setSize((last) => last.width === width && last.height === height ? last : { width, height });
      // Where a scrollbar takes room, the steps reach under it and stay on their picks.
      const bar = scroller.current ? scroller.current.offsetWidth - scroller.current.clientWidth : 0;
      element.style.setProperty("--loom-scrollbar", `${bar}px`);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [cutName]);

  // Another turn is another cloth: it is woven from the top.
  const turnId = turn?.id ?? "";
  const lastTurn = useRef("");
  useLayoutEffect(() => {
    if (lastTurn.current === turnId) return;
    const first = lastTurn.current === "";
    lastTurn.current = turnId;
    motion.current.woven = 0;
    motion.current.gap = 0;
    setOpenId("");
    if (!first && scroller.current) scroller.current.scrollTop = 0;
  }, [turnId]);

  useLayoutEffect(() => { if (folded) setOpenId(""); }, [folded]);

  // The cloth keeps to the turn that is being read, except while someone looks into one of its steps.
  useEffect(() => { if (!scene.current.openId) setPicked(readingId); }, [readingId]);

  useLayoutEffect(() => {
    if (openBand) motion.current.cut = cutAt;
    motion.current.woven = Math.min(motion.current.woven, woven.draft.picks);
    draw();
    settle();
  }, [cutAt, draw, dpr, dye, heading, openBand, running, scheme, settle, size, slitHeight, visible, woven]);

  // While the agent works the cloth is taken up, unless someone is looking at an earlier step.
  const following = useRef(true);
  useEffect(() => {
    const element = scroller.current;
    if (!running || !following.current || openId || !element) return;
    element.scrollTo({ top: element.scrollHeight, behavior: prefersReducedMotion() ? "auto" : "smooth" });
  }, [clothHeight, openId, running, size.height]);

  useLayoutEffect(() => {
    const content = slitContent.current;
    if (!content || !openId) {
      setSlitHeight(0);
      return;
    }
    const measure = () => setSlitHeight(Math.min(content.scrollHeight, Math.round(scene.current.size.height * SLIT_SHARE)));
    measure();
    const observer = new ResizeObserver(measure);
    for (const child of content.children) observer.observe(child);
    return () => observer.disconnect();
  }, [openId]);

  const open = useCallback((id: string) => {
    const element = scroller.current;
    const { woven: cloth, bodyTop: top, pitch: thread, size: view, openId: current } = scene.current;
    const next = cloth.bands.find((band) => band.step.id === id);
    if (current === id || !next || !element) {
      setOpenId("");
      return;
    }
    // Closing a slit above the new one would pull the step away from the pointer.
    const last = cloth.bands.find((band) => band.step.id === current);
    if (last && last.top < next.top) element.scrollTop -= motion.current.gap;
    motion.current.gap = 0;
    setOpenId(id);
    const edge = top + (next.top + next.rows) * thread;
    if (edge + view.height * 0.4 > element.scrollTop + view.height) {
      window.requestAnimationFrame(() => element.scrollTo({
        top: edge - view.height * 0.3, behavior: prefersReducedMotion() ? "auto" : "smooth",
      }));
    }
  }, []);

  const focusBand = (index: number) => {
    const bands = scroller.current?.querySelectorAll<HTMLButtonElement>(".loom-band");
    bands?.[Math.max(0, Math.min(bands.length - 1, index))]?.focus();
  };
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape" && openId) {
      event.preventDefault();
      event.stopPropagation();
      const index = openIndex;
      setOpenId("");
      focusBand(index);
      return;
    }
    const step = (event.target as HTMLElement).closest<HTMLElement>(".loom-band")?.dataset.step;
    const move = { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10, Home: -Infinity, End: Infinity }[event.key];
    if (step === undefined || !move) return;
    event.preventDefault();
    focusBand(Number(step) + move);
  };
  // One tab stop for the whole cloth, at the step that had the focus last.
  const onFocus = (event: FocusEvent<HTMLElement>) => {
    if (!event.target.matches(".loom-band")) return;
    for (const band of event.currentTarget.querySelectorAll<HTMLButtonElement>(".loom-band[tabindex='0']")) band.tabIndex = -1;
    event.target.tabIndex = 0;
  };

  const client = transcript?.client;
  const agentId = transcript?.agentId;
  const loadEvent = useCallback<TraceEventDetailLoader>(
    async (event) => client ? readTraceEvent(client, alias, turnId, event, agentId) : null,
    [agentId, alias, client, turnId],
  );

  const linesOf = useLineCounts(turnId, steps, loadEvent, visible && !folded);
  const counts = useMemo(() => countSteps(steps), [steps]);
  const changed = useMemo(() => {
    const sum = { added: 0, removed: 0, partial: false };
    for (const lines of steps.map(linesOf)) {
      sum.added += lines?.added ?? 0;
      sum.removed += lines?.removed ?? 0;
      if (!lines) sum.partial = true;
    }
    return sum;
  }, [linesOf, steps]);
  const total = totalSteps(counts);
  const status = !transcript || transcript.loading ? "正在取布…"
    : !turn ? "还没有对话。它做的每一步都会织在这里。"
      : !allowTrace ? "你的账号看不到执行过程。"
        : loading ? "正在取出这一轮的步骤…"
          : failed ? ""
            : total === 0 && !running ? "这一轮没有用到工具，直接回答了。" : "";
  /** What the agent is doing at this moment; between two steps it is thinking. */
  const active = running ? steps.filter((step) => step.running).at(-1) : undefined;

  // While the strip follows the work its name has scrolled away, so the label stays and carries it.
  const pinned = folded && running;
  const label = pinned ? (
    <div className="loom-label" data-strip data-pinned><b>{name}</b><Elapsed turn={turn} running /></div>
  ) : folded ? (
    <div className="loom-label" data-strip style={{ top: heading.labelRow * pitch, left: 6 * pitch }}>
      {total > 0 ? <StepLegend counts={counts} dye={dye} short /> : <span>{failed ? "步骤没有取到" : status}</span>}
    </div>
  ) : (
    <div ref={measureLabel} className="loom-label" style={{ top: heading.labelRow * pitch, left: 6 * pitch, right: (SELVEDGE + 4) * pitch }}>
      {turn?.question ? <p className="loom-label-question" title={turn.question.slice(0, 600)}>{turn.question}</p> : null}
      {status ? <p className="loom-label-status" role="status">{status}</p> : null}
      {failed ? <p className="loom-label-status">步骤没有取到。<button type="button" onClick={retry}>重试</button></p> : null}
      {total > 0 ? (
        <div className="loom-label-work">
          <StepLegend counts={counts} dye={dye} />
          {changed.added || changed.removed ? <span>{changed.partial ? "至少 " : ""}+{changed.added} −{changed.removed}</span> : null}
        </div>
      ) : null}
      {turn ? (
        <div className="loom-label-turns">
          <button type="button" aria-label="上一轮" disabled={turnIndex <= 0} onClick={() => setPicked(turns[turnIndex - 1].id)}>‹</button>
          <span>第 {turnIndex + 1} 轮，共 {turns.length} 轮</span>
          <button
            type="button"
            aria-label="下一轮"
            disabled={turnIndex >= turns.length - 1}
            onClick={() => setPicked(turnIndex + 1 >= turns.length - 1 ? "" : turns[turnIndex + 1].id)}
          >›</button>
          <Elapsed turn={turn} running={running} />
        </div>
      ) : null}
    </div>
  );

  const bandProps = { bands: woven.bands, numbers, linesOf, top: bodyTop, pitch, openId, onOpen: open };
  const split = openIndex >= 0 ? openIndex + 1 : woven.bands.length;
  return (
    <section
      ref={pane}
      className="loom-cloth"
      aria-label={`${name} 的布面`}
      data-running={running || undefined}
      onKeyDown={onKeyDown}
      onFocus={onFocus}
    >
      <canvas ref={canvas} className="loom-cloth-canvas" aria-hidden="true" />
      <div
        ref={scroller}
        className="loom-cloth-scroll"
        inert={folded}
        onScroll={(event) => {
          const element = event.currentTarget;
          following.current = element.scrollHeight - element.scrollTop - element.clientHeight < size.height * 0.45;
          if (!motion.current.frame) draw();
        }}
      >
        <div className="loom-cloth-space" style={{ height: clothHeight + tail + target.gap, "--loom-pitch": `${pitch}px`, "--loom-selvedge": `${SELVEDGE * pitch}px` } as CSSProperties}>
          {pinned ? null : label}
          <div role="group" aria-label="这一轮的步骤">
            <Bands {...bandProps} from={0} to={split} />
            {openBand ? (
              <div ref={slitBox} className="loom-slit" style={{ top: cutAt }}>
                <div ref={slitContent} className="loom-slit-content" style={{ maxHeight: size.height * SLIT_SHARE }}>
                  <div className="loom-slit-step utility-controls">
                    <button type="button" className="loom-slit-close" aria-label="合上布面" onClick={() => { setOpenId(""); focusBand(openIndex); }}>合上</button>
                    <StepDetail key={openId} step={openBand.step} load={loadEvent} />
                  </div>
                </div>
              </div>
            ) : null}
            <div ref={lower}>
              <Bands {...bandProps} from={split} to={woven.bands.length} />
            </div>
          </div>
          {running ? (
            <div ref={fell} className="loom-fell">
              <Shuttle kind={active?.kind} />
              <p className="loom-now" data-kind={active?.kind}>
                <b>{active ? `正在${STEP_NAMES[active.kind]}` : total > 0 ? "正在想下一步" : "刚上机，还没有动手"}</b>
                {active ? <span>{active.headline}</span> : null}
              </p>
            </div>
          ) : null}
        </div>
      </div>
      {pinned ? label : null}
      {children}
    </section>
  );
}
