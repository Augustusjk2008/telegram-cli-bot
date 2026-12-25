import type { Piece } from "../sheet/runs";
import type { Palette } from "./palette";

/*
 * Colours for a line of code whose language nobody has told us: comments, texts, numbers, the words
 * that most languages share, and what is called. Enough to see at a glance that it is code.
 */

const WORDS = "abstract|and|as|async|await|break|case|catch|class|const|continue|def|default|del|delete|do|elif|else|enum|except|export|extends|False|false|finally|fn|for|from|func|function|if|impl|implements|import|in|instanceof|interface|is|lambda|let|match|mut|namespace|new|nil|None|not|null|of|or|pass|private|protected|pub|public|raise|readonly|return|self|static|struct|super|switch|this|throw|True|true|try|type|typeof|undefined|use|var|void|while|with|yield";
const TOKEN = new RegExp(`(//.*$|/\\*.*$|#(?=\\s|!).*$|<!--.*$)|("(?:[^"\\\\]|\\\\.)*"?|'(?:[^'\\\\]|\\\\.)*'?|\`[^\`]*\`?)|\\b(\\d[\\w.]*)\\b|\\b(${WORDS})\\b(?!\\s*:)|\\b([A-Za-z_$][\\w$]*)(?=\\()`, "g");

export function colored(text: string, { fg, muted, green, yellow, blue, magenta }: Palette): Piece[] {
  const pieces: Piece[] = [];
  let at = 0;
  for (const match of text.matchAll(TOKEN)) {
    const [word, comment, quote, number, key] = match;
    const before = text[match.index - 1] ?? " ";
    // An apostrophe in a sentence does not begin a text, nor a hash in a word a comment.
    if ((quote?.startsWith("'") && /\w/.test(before)) || (comment?.startsWith("#") && before !== " ")) continue;
    if (match.index > at) pieces.push({ text: text.slice(at, match.index), color: fg });
    pieces.push({ text: word, color: comment ? muted : quote ? green : number ? yellow : key ? blue : magenta });
    at = match.index + word.length;
  }
  if (at < text.length) pieces.push({ text: text.slice(at), color: fg });
  return pieces;
}
