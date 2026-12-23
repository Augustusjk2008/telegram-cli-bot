import type { LineRange } from "../../utils/shellCommand";
import type { FileChange } from "../../utils/toolCallView";

/** Where a file changed, in the lines it has now. */
export type ChangedLines = {
  /** New and rewritten lines. */
  added: LineRange[];
  /** Lines in front of which others were only taken out. */
  cuts: number[];
  /** How many lines are gone, where that is known. */
  removed?: number;
};

/** Above this many changed lines the whole stretch between the first and the last one counts as changed. */
const MOST_COMPARED = 600;
/** Shorter strings of a script stand in many places. */
const SHORTEST_TEXT = 12;

function linesOf(text: string) {
  return text.split(/\r\n?|\n/);
}

/** Adds one changed stretch: `count` new lines from line `from`, or none where lines were taken out. */
function note(changed: ChangedLines, from: number, count: number) {
  if (count > 0) changed.added.push({ from, to: from + count - 1 });
  else changed.cuts.push(from);
}

/**
 * Myers' shortest edit script, over whole lines. Returns the matching stretches as
 * `[line in before, line in after, length]`, or `null` above `MOST_COMPARED` changes.
 */
function matchLines(before: string[], after: string[]): [number, number, number][] | null {
  const most = Math.min(MOST_COMPARED, before.length + after.length);
  const offset = most + 1;
  const reach = new Int32Array(2 * most + 3);
  const history: Int32Array[] = [];
  for (let changes = 0; changes <= most; changes += 1) {
    history.push(reach.slice(offset - changes - 1, offset + changes + 2));
    for (let diagonal = -changes; diagonal <= changes; diagonal += 2) {
      const down = diagonal === -changes || (diagonal !== changes && reach[offset + diagonal - 1] < reach[offset + diagonal + 1]);
      let x = down ? reach[offset + diagonal + 1] : reach[offset + diagonal - 1] + 1;
      let y = x - diagonal;
      while (x < before.length && y < after.length && before[x] === after[y]) {
        x += 1;
        y += 1;
      }
      reach[offset + diagonal] = x;
      if (x < before.length || y < after.length) continue;

      const matches: [number, number, number][] = [];
      for (let left = changes; left >= 0; left -= 1) {
        const last = history[left];
        const at = (k: number) => last[k + left + 1];
        const k = x - y;
        const fromAbove = k === -left || (k !== left && at(k - 1) < at(k + 1));
        const startX = left === 0 ? 0 : fromAbove ? at(k + 1) : at(k - 1) + 1;
        if (x > startX) matches.push([startX, startX - k, x - startX]);
        if (left === 0) break;
        x = fromAbove ? startX : startX - 1;
        y = fromAbove ? startX - k - 1 : startX - k;
      }
      return matches.reverse();
    }
  }
  return null;
}

/** What is different in `after`; `null` when nothing is. */
export function compareTexts(before: string, after: string): ChangedLines | null {
  if (before === after) return null;
  const old = linesOf(before);
  const now = linesOf(after);
  let head = 0;
  while (head < old.length && head < now.length && old[head] === now[head]) head += 1;
  let tail = 0;
  while (tail < old.length - head && tail < now.length - head && old[old.length - 1 - tail] === now[now.length - 1 - tail]) tail += 1;
  const middle = now.slice(head, now.length - tail);
  const gone = old.slice(head, old.length - tail);
  const changed: ChangedLines = { added: [], cuts: [] };
  let removed = 0;
  let x = 0;
  let y = 0;
  for (const [nextX, nextY, length] of [...matchLines(gone, middle) ?? [], [gone.length, middle.length, 0]]) {
    if (nextX > x || nextY > y) note(changed, head + y + 1, nextY - y);
    removed += nextX - x;
    x = nextX + length;
    y = nextY + length;
  }
  return changed.added.length > 0 || changed.cuts.length > 0 ? { ...changed, removed } : null;
}

function lineAt(text: string, offset: number) {
  let line = 1;
  for (let at = text.indexOf("\n"); at >= 0 && at < offset; at = text.indexOf("\n", at + 1)) line += 1;
  return line;
}

function offsetOfLine(text: string, line: number) {
  let at = 0;
  for (let left = line; left > 1; left -= 1) {
    const next = text.indexOf("\n", at);
    if (next < 0) return text.length;
    at = next + 1;
  }
  return at;
}

/** The place of `part` closest to `near`. */
function placeOf(text: string, part: string, near: number) {
  const next = text.indexOf(part, near);
  const last = text.lastIndexOf(part, near);
  if (next < 0 || last < 0) return Math.max(next, last);
  return next - near < near - last ? next : last;
}

/** The lines of an edit in the file it was made to; `side` is the text before or after it. */
export function findChange(content: string, change: FileChange, side: "before" | "after" = "after"): ChangedLines | null {
  const text = content.replace(/\r\n?/g, "\n");
  if (change.action === "write" || change.action === "add") {
    return side === "after" && text ? { added: [{ from: 1, to: linesOf(text.replace(/\n$/, "")).length }], cuts: [] } : null;
  }
  const changed: ChangedLines = { added: [], cuts: [] };
  const [mine, other] = side === "after" ? ["add", "delete"] : ["delete", "add"];
  let near = 0;
  let hunk: FileChange["runs"] = [];
  const finish = () => {
    const part = hunk.filter((run) => run.kind !== other)
      .map((run) => run.text.split("\n").map((line) => line.slice(1)).join("\n")).join("\n");
    const at = part.trim() ? placeOf(text, part, near) : -1;
    if (at >= 0) {
      let line = lineAt(text, at);
      hunk.forEach((run, index) => {
        const count = run.text.split("\n").length;
        if (run.kind === mine) note(changed, line, count);
        // Rewritten lines are shown by the new ones; only a plain removal leaves a cut.
        else if (run.kind === other && hunk[index - 1]?.kind !== mine && hunk[index + 1]?.kind !== mine) note(changed, line, 0);
        if (run.kind !== other) line += count;
      });
      near = at + part.length;
    }
    hunk = [];
  };
  for (const run of change.runs) {
    if (run.kind !== "note") {
      hunk.push(run);
      continue;
    }
    finish();
    // Several notes may follow each other; the last one stands in front of the next lines.
    const place = /^@@ -(\d+)(?:,\d+)? \+(\d+)/m.exec(run.text);
    if (place) near = offsetOfLine(text, Number(place[side === "after" ? 2 : 1]));
  }
  finish();
  return changed.added.length > 0 || changed.cuts.length > 0 ? changed : null;
}

/** Whether the strings of a script are in the file already, and what they replaced is gone. */
export function hasTexts(content: string, texts: readonly string[]) {
  const text = content.replace(/\r\n?/g, "\n");
  if (texts.length === 1) return text.endsWith(texts[0]);
  return texts.some((part, index) => {
    const old = texts[index - 1] ?? "";
    return part.trim().length >= SHORTEST_TEXT && old.trim().length >= SHORTEST_TEXT && text.includes(part)
      && (part.includes(old) || !text.includes(old));
  });
}

/**
 * Lines that a script put into a file it changed, found by the strings of the script. Of a pair such
 * as `replace(old, new)` only the lines that differ count.
 */
export function findTexts(content: string, texts: readonly string[]): ChangedLines | null {
  const text = content.replace(/\r\n?/g, "\n");
  const changed: ChangedLines = { added: [], cuts: [] };
  texts.forEach((part, index) => {
    if (part.trim().length < SHORTEST_TEXT) return;
    const at = text.indexOf(part);
    if (at < 0) return;
    const old = texts[index - 1] ?? "";
    // What still stands there and has no counterpart was only looked for.
    if (!part.includes("\n") && (old.trim().length < SHORTEST_TEXT || (text.includes(old) && !part.includes(old)))) return;
    // The old text of the next pair is found as well when the new one contains it.
    if (texts[index + 1]?.includes(part) && text.includes(texts[index + 1])) return;
    const first = lineAt(text, at);
    const body = part.replace(/\n$/, "");
    const difference = old.trim() ? compareTexts(old.replace(/\n$/, ""), body) : null;
    if (difference) {
      changed.added.push(...difference.added.map(({ from, to }) => ({ from: first + from - 1, to: first + to - 1 })));
      changed.cuts.push(...difference.cuts.map((line) => first + line - 1));
    } else {
      note(changed, first, linesOf(body).length);
    }
  });
  changed.added.sort((a, b) => a.from - b.from);
  changed.cuts.sort((a, b) => a - b);
  return changed.added.length > 0 || changed.cuts.length > 0 ? changed : null;
}
