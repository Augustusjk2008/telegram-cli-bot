import { useEffect, useState } from "react";
import { readSteps, STEP_NAMES, type WorkStep } from "../../chat/workSteps";
import { pollActivity, type ActivitySource } from "../../utils/pollActivity";

export type AgentStep = Pick<WorkStep, "id" | "kind" | "label" | "headline" | "command">;

/** The latest step of every child agent at work, by its task. */
export function useAgentSteps(client: ActivitySource | undefined, wanted: boolean) {
  const [steps, setSteps] = useState<ReadonlyMap<string, AgentStep>>(() => new Map());
  useEffect(() => {
    if (!client || !wanted) return;
    return pollActivity(client, (data) => {
      const tasks = data?.items.flatMap((item) => item.tasks) ?? [];
      setSteps((known) => new Map(tasks.flatMap(({ taskId, trace }) => {
        // The host leaves out what it could not read this time.
        const step = readSteps(trace).at(-1) ?? known.get(taskId);
        return step ? [[taskId, step] as const] : [];
      })));
    });
  }, [client, wanted]);
  return steps;
}

/** What an agent says speaks for itself. */
const introduce = ({ kind }: AgentStep, text: string) => (kind === "say" ? text : `${STEP_NAMES[kind]} ${text}`);

/** A step in a few words. */
export function wordStep(step: AgentStep) {
  const { kind, label, headline, command } = step;
  if ((kind !== "run" && kind !== "read") || label === "script") return introduce(step, label);
  // A program, a tool or a dot alone says little.
  if (!/\w/.test(label)) return introduce(step, headline);
  return introduce(step, command ?? (headline.includes(label) ? label : headline));
}

/** All of it, for whoever points at it. */
export function tellStep(step: AgentStep) {
  return introduce(step, step.headline).slice(0, 200);
}
