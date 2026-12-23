import type { WorkStep } from "../../chat/workSteps";
import type { ChatTraceEvent } from "../../services/types";
import type { FollowMark } from "../../utils/fileEditorFollow";
import { WeightedLruCache } from "../../utils/lruCache";
import { joinPath, type LineRange } from "../../utils/shellCommand";
import { toolCallView } from "../../utils/toolCallView";
import { compareTexts, findChange, findTexts, hasTexts, type ChangedLines } from "./changedLines";
import { FollowQueue, placesOf, type FollowMove } from "./followMoves";

export type FollowedFile = { path: string; text: string; lastModifiedNs?: string; encoding?: string };

export type FollowedPlace = {
  file: FollowedFile;
  mark: FollowMark;
  /** What the agent does there, for people. */
  note: string;
};

export type FollowPlayerOptions = {
  /** The path the editor uses for a file the agent named, or `null` when it cannot be opened here. */
  resolve: (path: string, folder: string) => string | null;
  /** `checked`: the file was read before, so its size and type are known to be fine. */
  read: (path: string, checked: boolean) => Promise<FollowedFile | null>;
  /** The full text of a call that arrived shortened. */
  readCall: (call: ChatTraceEvent) => Promise<ChatTraceEvent | null>;
  show: (place: FollowedPlace) => void;
};

/** How long a place stays before the next one is shown. */
const READ_MS = 700;
const EDIT_MS = 1_500;
const NEXT_CHANGE_MS = 900;
/** A file read this recently is not read again just to look at another part of it. */
const FRESH_MS = 5_000;
/** Changes closer together than this are seen in one look. */
const SAME_LOOK_LINES = 30;
const MOST_LOOKS = 4;
const MOST_SHOWN_LINES = 80;
/** A turn that is picked up midway starts with one of its last steps. */
const LATEST_STEPS = 6;
/** After this time a shortened call has to do. */
const FULL_CALL_WAIT_MS = 3_000;

function clampRange({ from, to }: LineRange, total: number): LineRange {
  const start = from < 0 ? total + from + 1 : from;
  const first = Math.min(Math.max(1, start), total);
  return { from: first, to: Math.max(first, Math.min(to, total)) };
}

/** Lines of the file that stand in an output: numbered as by `grep -n`, or just as they are. */
export function shownLines(content: string, output: string): LineRange[] {
  const lines = content.split(/\r\n?|\n/);
  const found = new Set<number>();
  for (const row of output.split("\n")) {
    if (found.size >= MOST_SHOWN_LINES) break;
    const numbered = /^\s*(\d+)[:\t-](.*)$/.exec(row);
    const line = numbered ? lines[Number(numbered[1]) - 1] : undefined;
    // The number alone proves nothing; the text behind it has to stand on that line.
    if (numbered && line !== undefined && (line === numbered[2] || (numbered[2].length > 60 && line.startsWith(numbered[2])))) {
      found.add(Number(numbered[1]));
    }
  }
  if (found.size === 0) {
    const places = new Map<string, number>();
    lines.forEach((line, index) => { if (line.trim().length >= 8) places.set(line, places.has(line) ? 0 : index + 1); });
    for (const row of output.split("\n")) {
      const line = places.get(row);
      if (line) found.add(line);
      if (found.size >= MOST_SHOWN_LINES) break;
    }
  }
  const ranges: LineRange[] = [];
  for (const line of [...found].sort((a, b) => a - b)) {
    const last = ranges[ranges.length - 1];
    if (last && line <= last.to + 1) last.to = line;
    else ranges.push({ from: line, to: line });
  }
  return ranges;
}

/** Line numbers at which the changes begin, one for each look it takes to see them all. */
function looksAt({ added, cuts }: ChangedLines) {
  const looks: number[] = [];
  for (const line of [...added.map((range) => range.from), ...cuts].sort((a, b) => a - b)) {
    if (looks.length === 0 || line - looks[looks.length - 1] > SAME_LOOK_LINES) looks.push(line);
  }
  return looks.slice(0, MOST_LOOKS);
}

function changeNote({ added, removed }: ChangedLines, { change }: FollowMove) {
  const plus = added.reduce((sum, { from, to }) => sum + to - from + 1, 0);
  const minus = removed ?? change?.removed ?? 0;
  return ["修改", plus ? `+${plus}` : "", minus ? `−${minus}` : ""].filter(Boolean).join(" ");
}

function readNote(lines: LineRange[], whole: boolean) {
  const [first] = lines;
  if (whole || !first) return "查看";
  if (lines.length > 1) return `查看 ${lines.length} 处`;
  return first.from === first.to ? `查看第 ${first.from} 行` : `查看 ${first.from}–${first.to} 行`;
}

/**
 * Walks through the places an agent works at, at a pace people can follow. It gets the steps of the
 * running turn as they come and shows one place at a time.
 */
export class FollowPlayer {
  private queue = new FollowQueue();
  private readonly files = new WeightedLruCache<string, { file: FollowedFile; at: number }>({
    maxEntries: 40, maxWeight: 8_000_000, weigh: ({ file }) => file.text.length,
  });
  private readonly calls = new Map<string, ChatTraceEvent>();
  private readonly asked = new Set<string>();
  private steps: readonly WorkStep[] = [];
  private turn = "";
  /** The turn that was seen running. An older one is never played again. */
  private live = "";
  /** The steps of the turn that need no second look, each with the folder it left behind. */
  private readonly settled = new Map<string, string>();
  /** Edits that were seen in the file while their command was still running. */
  private readonly early = new Set<string>();
  private started = false;
  private looks: (() => void)[] = [];
  private timer: ReturnType<typeof setTimeout> | undefined;
  private busy = false;
  private freeAt = 0;
  private marks = 0;
  private stopped = false;

  constructor(private readonly options: FollowPlayerOptions) {}

  /** Takes the steps of the latest turn so far. */
  update(turn: string, steps: readonly WorkStep[], running: boolean) {
    if (turn !== this.turn) {
      // Calls are only numbered within their turn, so nothing of the last one may stay.
      this.turn = turn;
      this.queue = new FollowQueue();
      this.calls.clear();
      this.asked.clear();
      this.settled.clear();
      this.early.clear();
    }
    this.steps = steps;
    if (running) this.live = turn;
    if (turn === this.live) this.collect();
  }

  /** Stays where it is for a while: someone looks around in the file. */
  hold(ms: number) {
    this.freeAt = Math.max(this.freeAt, Date.now() + ms);
    if (this.timer !== undefined) {
      clearTimeout(this.timer);
      this.timer = undefined;
      this.schedule();
    }
  }

  stop() {
    this.stopped = true;
    if (this.timer !== undefined) clearTimeout(this.timer);
  }

  private collect() {
    if (this.stopped || this.steps.length === 0) return;
    const midway = !this.started;
    let folder = "";
    const moves: FollowMove[] = [];
    const settled: [string, string][] = [];
    // A CLI that is started again within the turn uses the same ids once more.
    const rounds = new Map<string, number>();
    for (const [index, step] of this.steps.entries()) {
      if (step.kind === "say") continue;
      const round = rounds.get(step.id) ?? 0;
      rounds.set(step.id, round + 1);
      const key = `${round}:${step.id}`;
      let left = this.settled.get(key);
      if (left === undefined) {
        const old = midway && index < this.steps.length - LATEST_STEPS;
        const call = old ? step.call : this.callOf(step, key);
        // Later steps wait, so that everything stays in order.
        if (!call) {
          if (midway) return;
          break;
        }
        const places = placesOf(step, call);
        // Some CLIs keep the folder a command changed to, others start every command afresh.
        for (const move of places.moves) {
          moves.push({ ...move, id: `${round}:${move.id}`, folders: [...new Set(move.folders.flatMap((at) => [joinPath(folder, at), at]))] });
        }
        left = places.folder;
        // One that never gets its answer must not hold up the others.
        if (old || (step.result && !step.running)) settled.push([key, left]);
      }
      if (left) folder = joinPath(folder, left);
    }
    for (const [key, left] of settled) {
      this.settled.set(key, left);
      this.calls.delete(key);
      this.asked.delete(key);
    }
    this.queue.add(moves, midway);
    this.started = true;
    this.schedule();
  }

  /** The call with its full text; `null` while that is being read. */
  private callOf(step: WorkStep, key: string) {
    if (step.call.payloadChars === undefined) return step.call;
    const view = toolCallView(step.call);
    // A whole file that was written is read from the host anyway, and other tools name no lines.
    if (!view || (view.kind === "edit" && view.files.length === 1 && view.files[0].action === "write")) return step.call;
    const full = this.calls.get(key);
    if (full) return full;
    if (!this.asked.has(key)) {
      this.asked.add(key);
      const { turn } = this;
      const use = (call: ChatTraceEvent) => {
        if (this.turn !== turn || this.calls.has(key) || !this.asked.has(key)) return;
        this.calls.set(key, call);
        this.collect();
      };
      const late = setTimeout(() => use(step.call), FULL_CALL_WAIT_MS);
      this.options.readCall(step.call).then((call) => use(call ?? step.call), () => use(step.call)).finally(() => clearTimeout(late));
    }
    return null;
  }

  private schedule() {
    if (this.stopped || this.busy || this.timer !== undefined || (this.queue.size === 0 && this.looks.length === 0)) return;
    this.timer = setTimeout(() => {
      this.timer = undefined;
      void this.play();
    }, Math.max(0, this.freeAt - Date.now()));
  }

  private async play() {
    // The other changes of an edit are shown while nothing new waits.
    const look = this.looks.shift();
    if (look && this.queue.size === 0) {
      look();
      this.freeAt = Date.now() + NEXT_CHANGE_MS;
      this.schedule();
      return;
    }
    this.looks = [];
    const move = this.queue.next();
    if (!move) return;
    this.busy = true;
    let rest = 0;
    try {
      rest = await this.visit(move);
    } catch {
      // A file that cannot be read is passed over.
    }
    this.busy = false;
    this.freeAt = Math.max(this.freeAt, Date.now() + rest);
    this.schedule();
  }

  /** Shows one place and tells how long it should stay. */
  private async visit(move: FollowMove): Promise<number> {
    for (const path of new Set(move.folders.map((folder) => this.options.resolve(move.path, folder)))) {
      if (!path) continue;
      const known = this.files.get(path);
      const recent = known !== undefined && Date.now() - known.at < FRESH_MS;
      const file = recent && move.kind === "read" ? known.file : await this.options.read(path, known !== undefined);
      if (!file) continue;
      if (file !== known?.file) this.files.set(path, { file, at: Date.now() });
      // Someone may have started to look around while the file was read.
      for (let wait = this.freeAt - Date.now(); wait > 0; wait = this.freeAt - Date.now()) {
        await new Promise((resolve) => setTimeout(resolve, wait));
      }
      if (this.stopped) return 0;
      return move.kind === "read" ? this.showRead(move, file) : this.showEdit(move, file, known?.file.text);
    }
    return 0;
  }

  private showRead(move: FollowMove, file: FollowedFile) {
    const total = file.text.split(/\r\n?|\n/).length;
    const lines = move.lines ? [clampRange(move.lines, total)] : shownLines(file.text, move.output ?? "");
    // It searched for something that is not there.
    if (lines.length === 0) return 0;
    const whole = lines.length === 1 && lines[0].from === 1 && lines[0].to >= total;
    this.show(file, {
      kind: "read", lines: whole ? [] : lines, cuts: [], from: lines[0].from, to: lines.length === 1 ? lines[0].to : lines[0].from,
    }, readNote(lines, whole));
    return READ_MS;
  }

  private showEdit(move: FollowMove, file: FollowedFile, before: string | undefined) {
    // A command often writes a file first and then runs for a long time.
    const written = before === undefined ? move.texts !== undefined && hasTexts(file.text, move.texts) : before !== file.text;
    if (!move.done && !written) {
      const place = move.change && move.change.action === "update"
        ? findChange(file.text, move.change, "before") ?? findChange(file.text, move.change) : null;
      const [from = 0] = place ? looksAt(place) : [];
      this.show(file, { kind: "edit", lines: [], cuts: [], from, to: from }, "正在修改");
      return 0;
    }
    if (move.failed || (this.early.has(move.id) && before === file.text)) return 0;
    if (!move.done) this.early.add(move.id);
    const place = move.change ? findChange(file.text, move.change) : null;
    const changed = (move.change?.action === "update" ? place : null)
      ?? (before === undefined ? null : compareTexts(before, file.text))
      ?? place
      // The text known before may already have had the change in it.
      ?? (move.texts ? findTexts(file.text, move.texts) : null);
    if (!changed) {
      this.show(file, { kind: "edit", lines: [], cuts: [], from: 0, to: 0 }, "修改");
      return READ_MS;
    }
    const note = changeNote(changed, move);
    const [first, ...others] = looksAt(changed);
    const look = (from: number, lit: boolean) => this.show(file, {
      kind: "edit", lines: changed.added, cuts: changed.cuts, from, to: from,
    }, note, lit);
    look(first, true);
    this.looks = others.map((from) => () => look(from, false));
    return this.looks.length > 0 ? NEXT_CHANGE_MS : EDIT_MS;
  }

  /** `lit`: the lines light up anew. */
  private show(file: FollowedFile, mark: Omit<FollowMark, "id">, note: string, lit = true) {
    if (lit) this.marks += 1;
    this.options.show({ file, mark: { id: this.marks, ...mark }, note });
  }
}
