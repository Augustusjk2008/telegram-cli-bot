import type { LineCount } from "../../chat/workSteps";
import type { Excerpt, Line } from "./text";

/** Nothing is known of what a step is about. */
export const NOTHING: Excerpt = { path: "", lines: [], more: false };

/** What somebody is doing. Everything here comes from a real step of the agent. */
export type Doing = "think" | "read" | "run" | "edit" | "web" | "team" | "say" | "plea";

export type Act = {
  doing: Doing;
  /** Changes with every step, so that two readings in a row are two readings. */
  step: string;
  /** The moment it began, in milliseconds on the clock of this computer; 0 if nobody knows. */
  began: number;
  /** Seconds it has taken, by the host's clock; 0 if nobody knows. */
  took: number;
  /** The tool has not answered yet. */
  running: boolean;
  /** It only counts as over because others came after it: nobody knows how it went. */
  unsure?: boolean;
  failed: boolean;
  /** The file, the command, the address or the sentence, in short. */
  subject: string;
  /** A file with the folders it lies in. */
  path: string;
  /** What an edit changed; `null` while nobody knows. */
  lines: LineCount | null;
};

/** How a step went that is over. */
export type End = Pick<Act, "step" | "failed" | "took">;

/** A step with others after it: what is left of it once it has moved up in the window. It may still be running, and then its end is `unsure`. */
export type Earlier = Pick<Act, "doing" | "step" | "subject" | "path" | "lines" | "unsure" | "failed" | "took"> & { text: readonly Line[] };
