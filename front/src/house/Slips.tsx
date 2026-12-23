import { memo, useCallback, useEffect, useRef, useState, type FocusEvent, type KeyboardEvent } from "react";
import { STEP_NAMES, type LineCount, type StepKind, type WorkStep } from "../chat/workSteps";
import type { TraceEventDetailLoader } from "../components/TraceEventDetail";
import { StepDetail } from "./StepDetail";

const ORDER: readonly StepKind[] = ["read", "run", "edit", "web", "team"];

export type StepCounts = Partial<Record<StepKind, number>>;

export function countSteps(steps: readonly { kind: StepKind }[]): StepCounts {
  const counts: StepCounts = {};
  for (const { kind } of steps) counts[kind] = (counts[kind] ?? 0) + 1;
  return counts;
}

/** Remarks are written down too, but they are not steps. */
export function totalSteps(counts: StepCounts) {
  return ORDER.reduce((sum, kind) => sum + (counts[kind] ?? 0), 0);
}

/** "查看 21  运行 13  修改 9", each beside the mark that its slips carry. */
export function StepLegend({ counts }: { counts: StepCounts }) {
  return (
    <ul className="house-legend">
      {ORDER.filter((kind) => counts[kind]).map((kind) => (
        <li key={kind} data-kind={kind}><i className="house-ring" />{STEP_NAMES[kind]}<b>{counts[kind]}</b></li>
      ))}
    </ul>
  );
}

function slipText(step: WorkStep, lines: LineCount | null) {
  const change = lines && (lines.added || lines.removed) ? `，增加 ${lines.added} 行，删除 ${lines.removed} 行` : "";
  return `${STEP_NAMES[step.kind]} ${step.headline.slice(0, 160)}${change}${step.failed ? "，失败" : ""}`;
}

const Slip = memo(function Slip({ step, index, lines, open, shown, tabbable, load, onToggle }: {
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
  return (
    <li data-kind={step.kind} data-shown={shown || undefined}>
      <button
        type="button"
        className="house-slip"
        data-step={index}
        tabIndex={tabbable ? 0 : -1}
        aria-label={slipText(step, lines)}
        aria-expanded={open}
        onClick={() => onToggle(index)}
      >
        <i className="house-ring" aria-hidden="true" />
        {step.kind === "say" ? null : <b>{STEP_NAMES[step.kind]}</b>}
        <span>{step.kind === "say" ? step.label : step.headline}</span>
        {step.failed ? <em>失败</em> : lines && (lines.added || lines.removed) ? (
          <small>
            {lines.added ? <ins>+{lines.added}</ins> : null}
            {lines.removed ? <del>−{lines.removed}</del> : null}
          </small>
        ) : null}
      </button>
      {open ? <div className="house-slip-detail utility-controls"><StepDetail step={step} load={load} /></div> : null}
    </li>
  );
});

/** The steps of a turn as a roll of bamboo slips: one slip for each, tied together in their order. */
export function Slips({ turnId, steps, linesOf, running, shown, load, onOpen }: {
  turnId: string;
  steps: readonly WorkStep[];
  linesOf: (step: WorkStep) => LineCount | null;
  running: boolean;
  /** Index of the step on the stage, or -1. */
  shown: number;
  load: TraceEventDetailLoader;
  onOpen: (open: boolean) => void;
}) {
  const roll = useRef<HTMLOListElement>(null);
  const [openIndex, setOpenIndex] = useState(-1);
  const [focused, setFocused] = useState(-1);
  /** While the agent works the roll follows it, unless somebody is reading further up. */
  const following = useRef(true);

  useEffect(() => {
    setOpenIndex(-1);
    setFocused(-1);
    following.current = running;
    if (roll.current) roll.current.scrollTop = running ? roll.current.scrollHeight : 0;
    // A turn that ends stays where it is.
  }, [turnId]);
  useEffect(() => onOpen(openIndex >= 0), [onOpen, openIndex]);
  useEffect(() => {
    const element = roll.current;
    if (element && running && following.current && openIndex < 0) element.scrollTop = element.scrollHeight;
  }, [openIndex, running, steps.length]);
  // What opens under a slip may lie below the end of the roll, and it grows when its text has arrived.
  useEffect(() => {
    const slip = openIndex >= 0 ? roll.current?.children[openIndex] : undefined;
    if (!slip) return;
    const grown = new ResizeObserver(() => slip.scrollIntoView({ block: "nearest" }));
    grown.observe(slip);
    return () => grown.disconnect();
  }, [openIndex, turnId]);

  const toggle = useCallback((index: number) => setOpenIndex((last) => last === index ? -1 : index), []);
  const focus = (index: number) => {
    const slips = roll.current?.querySelectorAll<HTMLButtonElement>(".house-slip");
    slips?.[Math.max(0, Math.min(slips.length - 1, index))]?.focus();
  };
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape" && openIndex >= 0) {
      event.preventDefault();
      event.stopPropagation();
      setOpenIndex(-1);
      focus(openIndex);
      return;
    }
    const at = (event.target as HTMLElement).closest<HTMLElement>(".house-slip")?.dataset.step;
    const move = { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10, Home: -Infinity, End: Infinity }[event.key];
    if (at === undefined || !move) return;
    event.preventDefault();
    focus(Number(at) + move);
  };
  // One tab stop for the whole roll, at the slip that had the focus last.
  const onFocus = (event: FocusEvent<HTMLElement>) => {
    const at = event.target.closest<HTMLElement>(".house-slip")?.dataset.step;
    if (at !== undefined) setFocused(Number(at));
  };
  const firstTab = focused >= 0 && focused < steps.length ? focused : steps.length - 1;
  return (
    <ol
      ref={roll}
      className="house-roll"
      aria-label="这一轮的步骤"
      onKeyDown={onKeyDown}
      onFocus={onFocus}
      onScroll={(event) => {
        const element = event.currentTarget;
        following.current = element.scrollHeight - element.scrollTop - element.clientHeight < 60;
      }}
    >
      {steps.map((step, index) => (
        <Slip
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
