import type { ChangeSet } from "@codemirror/state";

/** Editors use one UTF-16 unit per line break. Keep the original bytes' newline convention on save. */
export class FileEditorText {
  value = "";
  private separator = "\n";
  private originalMixed?: { text: string; normalized: string };

  constructor(value: string) {
    this.load(value);
  }

  load(value: string) {
    if (value === this.value) return;
    this.value = value;
    this.separator = value.match(/\r\n?|\n/)?.[0] ?? "\n";
    const mixed = value.includes("\r") && /[\r\n]/.test(value.split(this.separator).join(""));
    this.originalMixed = mixed ? { text: value, normalized: value.replace(/\r\n?/g, "\n") } : undefined;
  }

  edit(text: string, changes?: ChangeSet): string {
    const original = this.value;
    if (this.originalMixed?.normalized === text) {
      this.value = this.originalMixed.text;
      return this.value;
    }
    if (!original.includes("\r") && this.separator === "\n") {
      this.value = text;
      return text;
    }

    // Each CRLF adds one unit to offsets in the file. Copy untouched spans
    // verbatim, including mixed line endings, and format only inserted breaks.
    const pairs = original.matchAll(/\r\n/g);
    let pair = pairs.next();
    let extra = 0;
    function fileOffset(offset: number) {
      while (!pair.done && pair.value.index! < offset + extra) {
        extra++;
        pair = pairs.next();
      }
      return offset + extra;
    }
    const pieces: string[] = [];
    let copied = 0;
    const replace = (from: number, to: number, insert: string) => {
      pieces.push(original.slice(copied, fileOffset(from)), insert.replace(/\n/g, this.separator));
      copied = fileOffset(to);
    };
    if (changes) {
      changes.iterChanges((from, to, _fromB, _toB, insert) => replace(from, to, insert.toString()));
    } else {
      // A textarea supplies only its new value. Locate the edited range.
      const before = original.replace(/\r\n?/g, "\n");
      let from = 0;
      let oldEnd = before.length;
      let newEnd = text.length;
      while (from < oldEnd && from < newEnd && before[from] === text[from]) from++;
      while (oldEnd > from && newEnd > from && before[oldEnd - 1] === text[newEnd - 1]) {
        oldEnd--;
        newEnd--;
      }
      replace(from, oldEnd, text.slice(from, newEnd));
    }
    pieces.push(original.slice(copied));
    this.value = pieces.join("");
    return this.value;
  }
}
