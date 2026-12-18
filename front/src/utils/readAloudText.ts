export type ReadAloudTextExtractor = (markdown: string) => string;

let extractor: ReadAloudTextExtractor | null = null;
let loading: Promise<ReadAloudTextExtractor> | null = null;

/** The Markdown-to-speech extractor once loaded, so callers can stay synchronous afterwards. */
export function loadedReadAloudText(): ReadAloudTextExtractor | null {
  return extractor;
}

/** Loads the Markdown parser used for read-aloud text; repeated calls share one import. */
export function loadReadAloudText(): Promise<ReadAloudTextExtractor> {
  if (extractor) return Promise.resolve(extractor);
  loading ??= import("../services/readAloudMarkdown").then((module) => {
    extractor = module.readAloudText;
    return extractor;
  }).catch((error: unknown) => {
    loading = null;
    throw error;
  });
  return loading;
}

/** Short utterances avoid browser limits on long answers; preserve sentence/word boundaries. */
export function splitReadAloudText(text: string, limit = 200): string[] {
  const chunks: string[] = [];
  let remaining = text.trim();
  while (remaining) {
    if (remaining.length <= limit) {
      chunks.push(remaining);
      break;
    }
    const prefix = remaining.slice(0, limit);
    const boundaries = [...prefix.matchAll(/[。！？.!?；;\n]\s*|\s+/g)];
    const last = boundaries.at(-1);
    let end = last && last.index! > limit / 3 ? last.index! + last[0].length : limit;
    // Never split a UTF-16 surrogate pair.
    if (/[\uD800-\uDBFF]/.test(remaining[end - 1])) end -= 1;
    const chunk = remaining.slice(0, end).trim();
    if (chunk) chunks.push(chunk);
    remaining = remaining.slice(end).trimStart();
  }
  return chunks;
}
