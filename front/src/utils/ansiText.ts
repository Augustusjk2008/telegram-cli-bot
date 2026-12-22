/** A stretch of terminal output in one style; `color` is a CSS value from the theme's terminal palette. */
export type AnsiSegment = { text: string; color?: string; bold?: boolean; dim?: boolean };

const COLORS = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"];

// CSI and OSC sequences, two-character escapes, and control characters that draw nothing.
const ESCAPES = /\x1b\[([0-9;:]*)([ -/]*[@-~])|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[ -/]*[0-~]|[\x00-\x08\x0b-\x1f\x7f]/g;

function paletteColor(index: number) {
  return index < 8 ? `var(--terminal-${COLORS[index]})` : `var(--terminal-bright-${COLORS[index - 8]})`;
}

function applyStyle(style: Omit<AnsiSegment, "text">, parameters: string) {
  let next = { ...style };
  const codes = parameters.split(/[;:]/).map((code) => Number(code) || 0);
  for (let index = 0; index < codes.length; index += 1) {
    const code = codes[index];
    if (code === 0) next = {};
    else if (code === 1) next.bold = true;
    else if (code === 2) next.dim = true;
    else if (code === 22) { delete next.bold; delete next.dim; }
    else if (code === 39) delete next.color;
    else if (code >= 30 && code <= 37) next.color = paletteColor(code - 30);
    else if (code >= 90 && code <= 97) next.color = paletteColor(code - 82);
    else if (code === 38 || code === 48) {
      // Only the 16 theme colours are drawn; other indexed and RGB colours keep the text colour.
      const indexed = codes[index + 1] === 5;
      if (code === 38 && indexed && codes[index + 2] < 16) next.color = paletteColor(codes[index + 2]);
      index += indexed ? 2 : 4;
    }
  }
  return next;
}

/** Output as a terminal would leave it: a line redrawn with carriage returns keeps its last state. */
function settleLines(text: string) {
  const unix = text.replace(/\r+\n/g, "\n");
  return unix.includes("\r")
    ? unix.split("\n").map((line) => line.split("\r").reduce((shown, part) => part || shown, "")).join("\n")
    : unix;
}

export function ansiSegments(output: string): AnsiSegment[] {
  const text = settleLines(output);
  const segments: AnsiSegment[] = [];
  let style: Omit<AnsiSegment, "text"> = {};
  let start = 0;
  const push = (end: number) => {
    if (end <= start) return;
    const part = text.slice(start, end);
    const last = segments[segments.length - 1];
    if (last && last.color === style.color && last.bold === style.bold && last.dim === style.dim) last.text += part;
    else segments.push({ text: part, ...style });
  };
  for (const match of text.matchAll(ESCAPES)) {
    push(match.index);
    if (match[2] === "m") style = applyStyle(style, match[1]);
    start = match.index + match[0].length;
  }
  push(text.length);
  return segments;
}
