import { RangeSetBuilder, StateEffect, StateField, type Extension, type Text } from "@codemirror/state";
import { Decoration, EditorView, layer, ViewPlugin, type DecorationSet, type LayerMarker } from "@codemirror/view";
import type { LineRange } from "./shellCommand";

/** A place in a file where an agent looks or changed something. Lines count from 1. */
export type FollowMark = {
  /** Every visit has its own, so that the same lines light up again. */
  id: number;
  kind: "read" | "edit";
  lines: LineRange[];
  /** Lines in front of which others were taken out. */
  cuts: number[];
  /** Where the cursor stands, or 0 to leave it where it is. A read moves it on to `to`. */
  from: number;
  to: number;
};

/** The cursor crosses the lines of a read once it has arrived at the first one. */
const SWEEP_DELAY_MS = 350;
/** Lines keep a quiet tint after they lit up. */
const SETTLE_MS = 1_800;
const MOST_STAGGERED = 12;
const NAME_MAX_WIDTH = 140;

type Shown = {
  mark: FollowMark;
  cursor: number;
  sweeping: boolean;
  lines: DecorationSet;
};

const showMark = StateEffect.define<{ mark: FollowMark; fresh: boolean }>();
const moveCursor = StateEffect.define<number>();
const settleLines = StateEffect.define<number>();

function endOfLine(doc: Text, line: number) {
  return doc.line(Math.min(Math.max(1, line), doc.lines)).to;
}

function decorate(doc: Text, mark: FollowMark, fresh: boolean): DecorationSet {
  const classes = new Map<number, string>();
  for (const { from, to } of mark.lines) {
    for (let line = Math.max(1, from); line <= Math.min(to, doc.lines); line += 1) {
      classes.set(line, mark.kind === "edit" ? "cm-follow-added" : "cm-follow-read");
    }
  }
  for (const cut of mark.cuts) {
    const line = Math.min(cut, doc.lines);
    // What was taken out at the end of the file leaves its mark below the last line.
    const name = cut > doc.lines ? "cm-follow-cut-below" : "cm-follow-cut";
    classes.set(line, classes.has(line) ? `${classes.get(line)} ${name}` : name);
  }
  const lines = new RangeSetBuilder<Decoration>();
  let row = 0;
  for (const [line, name] of [...classes].sort((a, b) => a[0] - b[0])) {
    const { from } = doc.line(line);
    lines.add(from, from, Decoration.line(fresh
      ? { class: `${name} cm-follow-fresh`, attributes: { style: `--follow-row: ${Math.min(row, MOST_STAGGERED)}` } }
      : { class: name }));
    row += 1;
  }
  return lines.finish();
}

const followField = StateField.define<Shown | null>({
  create: () => null,
  update(shown, transaction) {
    let next = shown;
    if (next && transaction.docChanged) {
      next = {
        ...next,
        cursor: transaction.changes.mapPos(next.cursor),
        lines: next.lines.map(transaction.changes),
      };
    }
    const { doc } = transaction.state;
    for (const effect of transaction.effects) {
      if (effect.is(showMark)) {
        const { mark, fresh } = effect.value;
        next = {
          mark,
          cursor: mark.from > 0 ? endOfLine(doc, mark.from) : next?.cursor ?? endOfLine(doc, 1),
          sweeping: false,
          lines: fresh || !next ? decorate(doc, mark, fresh) : next.lines,
        };
      } else if (next && effect.is(moveCursor)) {
        next = { ...next, cursor: endOfLine(doc, effect.value), sweeping: true };
      } else if (next && effect.is(settleLines) && next.mark.id === effect.value) {
        next = { ...next, lines: decorate(doc, next.mark, false) };
      }
    }
    return next;
  },
  provide: (field) => EditorView.decorations.from(field, (shown) => shown?.lines ?? Decoration.none),
});

/** The agent's cursor, with its name behind the end of the line so that it covers no code. */
class NameTag implements LayerMarker {
  constructor(
    private readonly name: string,
    private readonly left: number,
    private readonly top: number,
    private readonly height: number,
    private readonly sweeping: boolean,
  ) {}

  eq(other: NameTag) {
    return other.name === this.name && other.left === this.left && other.top === this.top
      && other.height === this.height && other.sweeping === this.sweeping;
  }

  draw() {
    const tag = document.createElement("div");
    tag.className = "cm-follow-cursor";
    const name = document.createElement("span");
    name.className = "cm-follow-name";
    name.style.maxWidth = `${NAME_MAX_WIDTH}px`;
    name.textContent = this.name;
    tag.append(name);
    this.place(tag);
    return tag;
  }

  update(tag: HTMLElement, last: NameTag) {
    if (last.name !== this.name) return false;
    this.place(tag);
    return true;
  }

  private place(tag: HTMLElement) {
    tag.dataset.sweeping = String(this.sweeping);
    tag.style.height = `${this.height}px`;
    tag.style.transform = `translate(${this.left}px, ${this.top}px)`;
  }
}

function nameWidth(name: string) {
  return Math.min(NAME_MAX_WIDTH, [...name].reduce((width, char) => width + (char > "\u2e80" ? 11 : 7), 20));
}

function followCursor(name: string) {
  const width = nameWidth(name);
  return layer({
    above: true,
    class: "cm-follow-layer",
    update: (update) => update.docChanged || update.viewportChanged
      || update.startState.field(followField, false) !== update.state.field(followField, false),
    markers(view) {
      const shown = view.state.field(followField, false);
      const place = shown ? view.coordsAtPos(shown.cursor, -1) : null;
      if (!shown || !place) return [];
      const scroller = view.scrollDOM;
      const box = scroller.getBoundingClientRect();
      const left = Math.min(place.left - box.left + 3, scroller.clientWidth - width) + scroller.scrollLeft;
      return [new NameTag(name, Math.round(left), Math.round(place.top - box.top + scroller.scrollTop), Math.round(place.bottom - place.top), shown.sweeping)];
    },
  });
}

function prefersReducedMotion() {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

/** Brings a mark into view, and returns the last of its lines that can be seen. */
function revealMark(view: EditorView, mark: FollowMark, jump: boolean) {
  const { doc } = view.state;
  const scroller = view.scrollDOM;
  const height = scroller.clientHeight;
  if (height === 0) return mark.from;
  const blockOf = (line: number) => view.lineBlockAt(endOfLine(doc, line));
  const first = blockOf(mark.from);
  const last = blockOf(mark.to);
  // Lines close to an edge are hard to find, and the enclosing scopes stick to the top.
  const margin = Math.min(first.height * 4, height / 4);
  const room = height - 2 * margin;
  const tall = last.bottom - first.top;
  const end = first.top + Math.min(tall, room);
  if (first.top < scroller.scrollTop + margin || end > scroller.scrollTop + height - margin) {
    const top = Math.max(0, first.top - (tall < room ? margin + (room - tall) / 3 : margin));
    const way = top - scroller.scrollTop;
    if (jump || typeof scroller.scrollTo !== "function") {
      scroller.scrollTop = top;
    } else if (Math.abs(way) >= 1) {
      // Only the last stretch of a long way is worth watching.
      if (Math.abs(way) > height * 1.5) scroller.scrollTop = top - Math.sign(way) * height * 0.8;
      scroller.scrollTo({ top, behavior: "smooth" });
    }
  }
  return Math.min(mark.to, doc.lineAt(view.lineBlockAtHeight(end - first.height / 2).from).number);
}

const followMotion = ViewPlugin.fromClass(class {
  private sweep = 0;
  private settle = 0;
  private last = 0;

  constructor(private readonly view: EditorView) {}

  show(mark: FollowMark) {
    window.clearTimeout(this.sweep);
    const fresh = mark.id !== this.last;
    // A file that was just opened starts at the place.
    const jump = this.last === 0 || prefersReducedMotion();
    this.last = mark.id;
    this.view.dispatch({ effects: showMark.of({ mark, fresh }) });
    if (fresh) {
      window.clearTimeout(this.settle);
      this.settle = window.setTimeout(() => this.view.dispatch({ effects: settleLines.of(mark.id) }), SETTLE_MS);
    }
    if (mark.from === 0) return;
    const end = revealMark(this.view, mark, jump);
    if (end > mark.from && !prefersReducedMotion()) {
      this.sweep = window.setTimeout(() => this.view.dispatch({ effects: moveCursor.of(end) }), SWEEP_DELAY_MS);
    }
  }

  destroy() {
    window.clearTimeout(this.sweep);
    window.clearTimeout(this.settle);
  }
});

/** Lets an editor show where an agent works. `showFollowMark` moves it. */
export function createFileEditorFollow(name: string): Extension {
  return [followField, followMotion, followCursor(name)];
}

export function showFollowMark(view: EditorView, mark: FollowMark) {
  view.plugin(followMotion)?.show(mark);
}
