import type { LineCount } from "../../chat/workSteps";

/** What somebody is doing. Everything here comes from a real step of the agent. */
export type Doing = "think" | "read" | "run" | "edit" | "web" | "team" | "say" | "plea";

export type Act = {
  doing: Doing;
  /** Changes with every step, so that two readings in a row are two readings. */
  step: string;
  /** Seconds the step has been going on. */
  age: number;
  /** The tool has not answered yet. */
  running: boolean;
  failed: boolean;
  /** The file, the command, the address or the sentence, in short. */
  subject: string;
  /** A file with the folders it lies in. */
  path: string;
  /** What an edit changed; `null` while nobody knows. */
  lines: LineCount | null;
};
