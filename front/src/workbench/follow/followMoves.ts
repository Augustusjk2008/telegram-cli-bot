import { readToolFile, type WorkStep } from "../../chat/workSteps";
import type { ChatTraceEvent } from "../../services/types";
import { joinPath, readCommandFiles, type LineRange } from "../../utils/shellCommand";
import { editNotice, toolCallView, toolOutcome, type FileChange } from "../../utils/toolCallView";

/** One place in a file that the agent looked at or changed. */
export type FollowMove = {
  /** The step, and the place among those of the step. */
  id: string;
  kind: "read" | "edit";
  path: string;
  /** Where a relative path may start, the likeliest first; empty for the folder of the agent. */
  folders: string[];
  lines?: LineRange;
  /** What the command printed, for a read that only its output places. */
  output?: string;
  change?: FileChange;
  /** Strings of the script that made the change. */
  texts?: string[];
  /** Its result is known: only then has an edit reached the file. */
  done: boolean;
  failed: boolean;
};

/** Where a step went, and the folder its command left behind for the next one. */
export type StepPlaces = { moves: FollowMove[]; folder: string };

const NOWHERE: StepPlaces = { moves: [], folder: "" };

/** `call` is the step's own call, or its full text when the host sent it shortened. */
export function placesOf(step: WorkStep, call: ChatTraceEvent = step.call): StepPlaces {
  if (step.kind === "say" || step.kind === "team" || step.kind === "web") return NOWHERE;
  const done = Boolean(step.result) && !step.running;
  const move = (index: number, place: Pick<FollowMove, "kind" | "path"> & Partial<FollowMove>): FollowMove => (
    { id: `${step.id}:${index}`, folders: [""], done, failed: step.failed, ...place }
  );
  const view = toolCallView(call);
  if (view?.kind === "edit") {
    const failed = step.result ? Boolean(editNotice(toolOutcome(step.result))?.failed) : false;
    return {
      folder: "",
      moves: view.files.flatMap((change, index) => (
        change.action === "delete" ? [] : [move(index, { kind: "edit", path: change.movedTo || change.path, change, failed })]
      )),
    };
  }
  if (view?.kind === "command") {
    if (view.script) return NOWHERE;
    const { files, folder } = readCommandFiles(view.commands.join("\n"));
    return {
      folder,
      moves: files.flatMap(({ kind, path, folder: at, lines, texts }, index) => {
        // Only its output tells where such a read looked.
        if (kind === "read" && !lines && !done) return [];
        return [move(index, {
          kind,
          path,
          folders: [joinPath(view.cwd, at)],
          ...(lines ? { lines } : kind === "read" ? { output: toolOutcome(step.result!).text } : {}),
          ...(texts ? { texts } : {}),
        })];
      }),
    };
  }
  const file = readToolFile(call);
  if (!file || (done && step.failed) || (!file.lines && !done)) return NOWHERE;
  return {
    folder: "",
    moves: [move(0, { kind: "read", path: file.path, ...(file.lines ? { lines: file.lines } : { output: toolOutcome(step.result!).text }) })],
  };
}

/** More edits than these wait for their turn only when the agent is much faster than the eye. */
const MOST_WAITING_EDITS = 4;

/**
 * Decides where to go next. Every edit gets its turn, in order; of the reads only the newest counts,
 * because an agent reads far faster than anyone can watch.
 */
export class FollowQueue {
  private readonly seen = new Map<string, boolean>();
  private waiting: FollowMove[] = [];

  /** Takes in all moves of a turn so far. When a turn is picked up midway, only its last place counts. */
  add(moves: readonly FollowMove[], midway = false) {
    const fresh = moves.filter((move) => {
      const known = this.seen.get(move.id);
      return known === undefined || (move.done && !known && move.kind === "edit");
    });
    for (const move of moves) this.seen.set(move.id, move.done);
    if (midway) {
      this.waiting = fresh.slice(-1);
      return;
    }
    for (const move of fresh) {
      const same = this.waiting.findIndex((item) => item.id === move.id);
      if (same >= 0) this.waiting[same] = move;
      else this.waiting.push(move);
    }
  }

  get size() {
    return this.waiting.length;
  }

  next(): FollowMove | null {
    const edits = this.waiting.filter((move) => move.kind === "edit").slice(-MOST_WAITING_EDITS);
    const chosen = edits[0] ?? this.waiting[this.waiting.length - 1] ?? null;
    this.waiting = chosen ? this.waiting.slice(this.waiting.indexOf(chosen) + 1) : [];
    return chosen;
  }
}
