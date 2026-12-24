import { memo, useCallback, useEffect, useRef, useState, type FocusEvent, type KeyboardEvent } from "react";
import { STEP_NAMES, type LineCount, type StepKind, type WorkStep } from "../chat/workSteps";
import type { TraceEventDetailLoader } from "../components/TraceEventDetail";
import { kindOf, withoutFolder } from "./activity";
import { StepDetail } from "./StepDetail";

const ORDER: readonly StepKind[] = ["read", "run", "edit", "web", "team"];

export type StepCounts = Partial<Record<StepKind, number>>;

export function countSteps(steps: readonly WorkStep[]): StepCounts {
  const counts: StepCounts = {};
  for (const kind of steps.map(kindOf)) counts[kind] = (counts[kind] ?? 0) + 1;
  return counts;
}

/** Remarks are written down too, but they are not steps. */
export function totalSteps(counts: StepCounts) {
  return ORDER.reduce((sum, kind) => sum + (counts[kind] ?? 0), 0);
}

/** "查看 21  运行 13  修改 9", each beside the mark that its steps carry. */
export function StepLegend({ counts }: { counts: StepCounts }) {
  return (
    <ul className="house-legend">
      {ORDER.filter((kind) => counts[kind]).map((kind) => (
        <li key={kind} data-kind={kind}><i className="house-kind" />{STEP_NAMES[kind]}<b>{counts[kind]}</b></li>
      ))}
    </ul>
  );
}

function stepText(step: WorkStep, lines: LineCount | null) {
  const change = lines && (lines.added || lines.removed) ? `，增加 ${lines.added} 行，删除 ${lines.removed} 行` : "";
  return `${STEP_NAMES[kindOf(step)]} ${withoutFolder(step.headline).slice(0, 160)}${change}${step.failed ? "，失败" : ""}`;
}

const Step = memo(function Step({ step, index, lines, open, shown, tabbable, load, onToggle }: {
  step: WorkStep;
  index: number;
  lines: LineCount | null;
  open: boolean;
  /** The step that is being acted on the stage. */
  shown: boolean;
  tabbable: boolean;
  load: TraceEventDetailLoader;
  onToggle: (index: number) => void;
}) {
  const kind = kindOf(step);
  return (
    <li data-kind={kind} data-shown={shown || undefined}>
      <button
        type="button"
        className="house-step"
        data-step={index}
        tabIndex={tabbable ? 0 : -1}
        aria-label={stepText(step, lines)}
        aria-expanded={open}
        onClick={() => onToggle(index)}
      >
        <i className="house-kind" aria-hidden="true" />
        {kind === "say" ? null : <b>{STEP_NAMES[kind]}</b>}
        <span>{kind === "say" ? step.label : withoutFolder(step.headline)}</span>
        {step.failed ? <em>失败</em> : lines && (lines.added || lines.removed) ? (
          <small>
            {lines.added ? <ins>+{lines.added}</ins> : null}
            {lines.removed ? <del>−{lines.removed}</del> : null}
          </small>
        ) : null}
      </button>
      {open ? <div className="house-step-detail utility-controls"><StepDetail step={step} load={load} /></div> : null}
    </li>
  );
});

/** The steps of a turn, one line for each, as a terminal prints them. */
export function StepList({ turnId, steps, linesOf, running, shown, load, onOpen }: {
  turnId: string;
  steps: readonly WorkStep[];
  linesOf: (step: WorkStep) => LineCount | null;
  running: boolean;
  /** Index of the step on the stage, or -1. */
  shown: number;
  load: TraceEventDetailLoader;
  onOpen: (open: boolean) => void;
}) {
  const list = useRef<HTMLOListElement>(null);
  const [openIndex, setOpenIndex] = useState(-1);
  const [focused, setFocused] = useState(-1);
  /** While the agent works the list follows it, unless somebody is reading further up. */
  const following = useRef(true);

  useEffect(() => {
    setOpenIndex(-1);
    setFocused(-1);
    following.current = running;
    if (list.current) list.current.scrollTop = running ? list.current.scrollHeight : 0;
    // A turn that ends stays where it is.
  }, [turnId]);
  useEffect(() => onOpen(openIndex >= 0), [onOpen, openIndex]);
  useEffect(() => {
    const element = list.current;
    if (element && running && following.current && openIndex < 0) element.scrollTop = element.scrollHeight;
  }, [openIndex, running, steps.length]);
  // What opens under a step may lie below the end of the list, and it grows when its text has arrived.
  useEffect(() => {
    const row = openIndex >= 0 ? list.current?.children[openIndex] : undefined;
    if (!row) return;
    const grown = new ResizeObserver(() => row.scrollIntoView({ block: "nearest" }));
    grown.observe(row);
    return () => grown.disconnect();
  }, [openIndex, turnId]);

  const toggle = useCallback((index: number) => setOpenIndex((last) => last === index ? -1 : index), []);
  const focus = (index: number) => {
    const rows = list.current?.querySelectorAll<HTMLButtonElement>(".house-step");
    rows?.[Math.max(0, Math.min(rows.length - 1, index))]?.focus();
  };
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape" && openIndex >= 0) {
      event.preventDefault();
      event.stopPropagation();
      setOpenIndex(-1);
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
    if (at !== undefined) setFocused(Number(at));
  };
  const firstTab = focused >= 0 && focused < steps.length ? focused : steps.length - 1;
  return (
    <ol
      ref={list}
      className="house-steps"
      aria-label="这一轮的步骤"
      onKeyDown={onKeyDown}
      onFocus={onFocus}
      onScroll={(event) => {
        const element = event.currentTarget;
        following.current = element.scrollHeight - element.scrollTop - element.clientHeight < 60;
      }}
    >
      {steps.map((step, index) => (
        <Step
          key={`${index}:${step.id}`}
          step={step}
          index={index}
          lines={linesOf(step)}
          open={openIndex === index}
          shown={shown === index}
          tabbable={index === firstTab}
          load={load}
          onToggle={toggle}
        />
      ))}
    </ol>
  );
}
