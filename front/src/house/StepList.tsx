import { memo, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type ComponentProps, type CSSProperties, type FocusEvent, type KeyboardEvent, type Ref } from "react";
import { STEP_NAMES, type LineCount, type WorkStep } from "../chat/workSteps";
import type { TraceEventDetailLoader } from "../components/TraceEventDetail";
import { headlineOf, kindOf, stepName, unsure } from "./activity";
import { lasted } from "./clock";
import { courseOf, KINDS, UNKNOWN, type Bounds, type StepCounts } from "./Course";
import { CLOCKED } from "./plan";
import { StepDetail } from "./StepDetail";
import { clockTime, fromHost, onHost, useSecond } from "./time";

export function countSteps(steps: readonly WorkStep[]): StepCounts {
  const counts: StepCounts = {};
  for (const kind of steps.map(kindOf)) counts[kind] = (counts[kind] ?? 0) + 1;
  return counts;
}

/** Remarks are written down too, but they are not steps. */
export function totalSteps(counts: StepCounts) {
  return KINDS.reduce((sum, kind) => sum + (counts[kind] ?? 0), 0);
}

/** "查看 21  运行 13  修改 9", each beside the mark that its steps carry. */
export function StepLegend({ counts }: { counts: StepCounts }) {
  return (
    <ul className="house-legend">
      {KINDS.filter((kind) => counts[kind]).map((kind) => (
        <li key={kind} data-kind={kind}><i className="house-kind" /><span>{STEP_NAMES[kind]}</span><b>{counts[kind]}</b></li>
      ))}
    </ul>
  );
}

function stepText(step: WorkStep, lines: LineCount | null, took: number) {
  const change = lines && (lines.added || lines.removed) ? `，增加 ${lines.added} 行，删除 ${lines.removed} 行` : "";
  return `${STEP_NAMES[kindOf(step)]} ${headlineOf(step).slice(0, 160)}${change}${step.failed ? "，失败" : ""}${took < 0 ? "，进行中" : took > 0 ? `，用时 ${lasted(took)}` : ""}`;
}

/** Width of the pane below which there is no room for how long a step took. */
const BARE = 340;
/** Width of a letter in the lines, and of everything else in one: the edges and the gaps, the verb, and with it the time or the clock as well. */
const LETTER = 7.23;
const BESIDE = { bare: 100, usual: 173, clocked: 323 };
/** The strip with the course of the turn is drawn in so many steps, halves of its pixels. Nobody sees less, and no line is written again for it. */
const FINE = 152;
const fine = (share: number) => Math.round(share * FINE) / FINE;

/** Of a long path the end says more than the beginning. Its last part is never cut here. */
export function tailOf(text: string, letters: number) {
  const last = text.lastIndexOf("/", text.length - 2);
  if (text.length <= letters || last <= 0 || /\s/.test(text)) return text;
  const from = text.indexOf("/", Math.max(1, text.length + 1 - letters));
  return `…${text.slice(from < 0 ? last : Math.min(from, last))}`;
}
/** So many letters stand behind it: "✗ 失败", "+12 −3". */
const noteOf = ({ failed }: WorkStep, lines: LineCount | null) => [lines?.added, lines?.removed].reduce<number>((sum, count) => count ? sum + String(count).length + 2 : sum, failed ? 6 : 0);

const Step = memo(function Step({ step, name, index, lines, open, shown, tabbable, load, onToggle, axis, clocked, time, letters, from, wide, took }: {
  step: WorkStep;
  name: string;
  index: number;
  lines: LineCount | null;
  open: boolean;
  /** The step that is being acted on the stage. */
  shown: boolean;
  tabbable: boolean;
  load: TraceEventDetailLoader;
  onToggle: (name: string) => void;
  /** The steps of this turn have times. */
  axis: boolean;
  /** The time stands in front of it, and its part of the turn. */
  clocked: boolean;
  /** When it began, by the clock of this computer like all times of the page. */
  time: string;
  /** So many of them fit into its line. */
  letters: number;
  /** Its part of the time of the turn, from 0 to 1; negative if nobody knows it, or if it is not drawn. */
  from: number;
  wide: number;
  /** Seconds; 0 if nobody knows them, negative while it runs. The bar goes as far as it is known. */
  took: number;
}) {
  const kind = kindOf(step);
  const say = kind === "say";
  const headline = tailOf(headlineOf(step), letters - noteOf(step, lines));
  return (
    <li data-kind={kind} data-failed={step.failed || undefined} data-shown={shown || undefined}>
      <button
        type="button"
        className="house-step"
        data-step={index}
        data-say={say || undefined}
        tabIndex={tabbable ? 0 : -1}
        aria-label={stepText(step, lines, took)}
        aria-expanded={open}
        onClick={() => onToggle(name)}
      >
        {clocked ? <time>{time}</time> : null}
        {clocked ? <i className="house-step-bar" style={from < 0 || say ? undefined : { "--from": from.toFixed(4), "--wide": wide.toFixed(4) } as CSSProperties} /> : null}
        <b><i className="house-kind" />{say ? null : STEP_NAMES[kind]}</b>
        {say ? <span>{step.label}</span> : (
          <>
            <span>{headline}</span>
            <small>
              {step.failed ? <em>✗<span> 失败</span></em> : null}
              {lines?.added ? <ins>+{lines.added}</ins> : null}
              {lines?.removed ? <del>−{lines.removed}</del> : null}
            </small>
            {axis ? <small className="house-step-took">{took < 0 ? "…" : took > 0 ? lasted(took) : ""}</small> : null}
          </>
        )}
      </button>
      {open ? <div className="house-step-detail utility-controls"><StepDetail step={step} load={load} /></div> : null}
    </li>
  );
});

/** What the lines go by. The host may send a turn again, with more steps in front and other numbers for the remarks: the same line stays the same. */
function namesOf(steps: readonly WorkStep[]) {
  const times = new Map<string, number>();
  return steps.map((step) => {
    const name = stepName(step);
    const nth = (times.get(name) ?? 0) + 1;
    times.set(name, nth);
    return `${nth} ${name}`;
  });
}

/** The steps of a turn, one line for each, as a terminal prints them. With another turn the list begins anew. */
export function StepList({ turnId, ...list }: ComponentProps<typeof Steps> & { turnId: string }) {
  return <Steps key={turnId} {...list} />;
}

function Steps({ steps, linesOf, running, bounds = UNKNOWN, shown, load, onOpen, opener, hidden, style, width }: {
  steps: readonly WorkStep[];
  linesOf: (step: WorkStep) => LineCount | null;
  running: boolean;
  /** Unknown while it runs: then its first step begins it. */
  bounds?: Bounds;
  /** Index of the step on the stage, or -1. */
  shown: number;
  load: TraceEventDetailLoader;
  onOpen: (open: boolean) => void;
  /** Opens a step from outside. */
  opener?: Ref<(index: number) => void>;
  /** Folded away on a phone: it keeps its place. */
  hidden?: boolean;
  style?: CSSProperties;
  /** Width of the pane. */
  width: number;
}) {
  const list = useRef<HTMLOListElement>(null);
  const names = useMemo(() => namesOf(steps), [steps]);
  const [opened, setOpened] = useState("");
  const [focused, setFocused] = useState("");
  const openIndex = opened ? names.indexOf(opened) : -1;
  const open = openIndex >= 0;
  /** While the agent works the list follows it, unless somebody is reading further up. */
  const following = useRef(true);
  /** Where it was at the end of the turn, it stays. One that was over before is read from its beginning. */
  const ran = useRef(running);
  /** Where somebody has scrolled it to. */
  const place = useRef(0);

  // The axis of a running turn reaches to the present, and like all its times that is one of the host.
  const now = onHost(useSecond(running && steps.some((step) => step.running)));
  const { spans, axis, from, span } = courseOf(steps, bounds, running ? now : NaN);
  const clocked = axis && width >= CLOCKED;
  const letters = Math.floor((width - BESIDE[clocked ? "clocked" : width < BARE ? "bare" : "usual"]) / LETTER);

  useEffect(() => {
    onOpen(open);
    return () => onOpen(false);
  }, [onOpen, open]);
  useEffect(() => {
    if (running) ran.current = true;
    const element = list.current!;
    if (ran.current && following.current && !open) element.scrollTop = element.scrollHeight;
  }, [open, running, steps.length]);
  // Nor does a lower window leave the latest ones behind. Firefox forgets the place of a list that was not to be seen.
  useEffect(() => {
    const element = list.current!;
    let gone = !element.clientHeight;
    const sizes = new ResizeObserver(() => {
      const back = gone;
      gone = !element.clientHeight;
      if (gone) return;
      if (ran.current && following.current && !open) element.scrollTop = element.scrollHeight;
      else if (back) element.scrollTop = place.current;
    });
    sizes.observe(element);
    return () => sizes.disconnect();
  }, [open]);
  // What opens under a step may lie below the end of the list, and it grows when its text has arrived.
  useEffect(() => {
    if (!open) return;
    const element = list.current!;
    const row = element.children[openIndex];
    const stands = () => [element.scrollTop, row.getBoundingClientRect().top - element.getBoundingClientRect().top];
    let last = stands();
    const grown = new ResizeObserver(() => {
      // Whoever has scrolled on is not called back. That moves both; lines above that become higher move only one.
      if (stands().every((at, i) => Math.abs(at - last[i]) > 1)) return grown.disconnect();
      row.scrollIntoView({ block: "nearest" });
      last = stands();
    });
    grown.observe(row);
    return () => grown.disconnect();
  }, [open, opened]);

  const toggle = useCallback((name: string) => setOpened((last) => last === name ? "" : name), []);
  const focus = (index: number) => {
    const rows = list.current?.querySelectorAll<HTMLButtonElement>(".house-step");
    rows?.[Math.max(0, Math.min(rows.length - 1, index))]?.focus();
  };
  useImperativeHandle(opener, () => (index: number) => {
    setOpened(names[index]);
    focus(index);
  }, [names]);
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape" && open) {
      event.preventDefault();
      event.stopPropagation();
      setOpened("");
      focus(openIndex);
      return;
    }
    const at = (event.target as HTMLElement).closest<HTMLElement>(".house-step")?.dataset.step;
    const move = { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10, Home: -Infinity, End: Infinity }[event.key];
    if (at === undefined || !move) return;
    event.preventDefault();
    focus(Number(at) + move);
  };
  // One tab stop for the whole list, at the step that had the focus last.
  const onFocus = (event: FocusEvent<HTMLElement>) => {
    const at = event.target.closest<HTMLElement>(".house-step")?.dataset.step;
    if (at !== undefined) setFocused(names[Number(at)]);
  };
  const firstTab = names.includes(focused) ? focused : names.at(-1);
  return (
    <ol
      ref={list}
      className="house-steps"
      aria-label="这一轮的步骤"
      hidden={hidden}
      data-axis={axis || undefined}
      data-clocked={clocked || undefined}
      data-bare={width < BARE || undefined}
      style={style}
      onKeyDown={onKeyDown}
      onFocus={onFocus}
      onScroll={(event) => {
        const element = event.currentTarget;
        if (!element.clientHeight) return;
        place.current = element.scrollTop;
        following.current = element.scrollHeight - element.scrollTop - element.clientHeight < 60;
      }}
    >
      {steps.map((step, index) => {
        const { start, end, runs } = spans[index];
        const drawn = axis && Number.isFinite(start) && Number.isFinite(end);
        return (
          <Step
            key={names[index]}
            step={step}
            name={names[index]}
            index={index}
            lines={linesOf(step)}
            open={openIndex === index}
            shown={shown === index}
            tabbable={names[index] === firstTab}
            load={load}
            onToggle={toggle}
            axis={axis}
            clocked={clocked}
            time={clocked && Number.isFinite(start) ? clockTime(fromHost(start)) : ""}
            letters={letters}
            from={drawn && clocked ? fine((start - from) / span) : -1}
            wide={drawn && clocked ? fine(Math.max(0, end - start) / span) : 0}
            took={runs ? -1 : drawn && !unsure(step) ? Math.max(0, end - start) / 1000 : 0}
          />
        );
      })}
    </ol>
  );
}
