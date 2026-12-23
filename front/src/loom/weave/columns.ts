import type { WorkStep } from "../../chat/workSteps";

/** The part of a step that its figure shows. */
export type FigureStep = Pick<WorkStep, "kind" | "target" | "weight" | "failed">;

export type StepColumns = {
  /** Targets in the order they were first touched. */
  targets: string[];
  columnOf: (step: FigureStep) => number;
};

/**
 * Every target keeps its warp group. The groups go round, so a new target never moves the figures
 * already woven, and touching one file after another draws a diagonal.
 */
export function assignColumns(steps: readonly FigureStep[], groups: number): StepColumns {
  const order = new Map<string, number>();
  for (const step of steps) {
    if (step.kind !== "say" && !order.has(step.target)) order.set(step.target, order.size);
  }
  return { targets: [...order.keys()], columnOf: (step) => (order.get(step.target) ?? 0) % groups };
}
