import type { Mark, MarkKind } from "./results";

const WIDTH = 0.74;
const GAP = 0.9;

/** Where the bars of each block start, in bars. A gap parts the blocks. */
export function barPlaces(sizes: number[]) {
  let at = 0;
  const starts = sizes.map((size) => {
    const start = at;
    at += size + GAP;
    return start;
  });
  return { starts, total: Math.max(1, at - GAP - (1 - WIDTH)) };
}

function height({ kind, credit }: Pick<Mark, "kind" | "credit">) {
  if (kind === "partial") return Math.min(0.85, Math.max(0.2, credit));
  return kind === "passed" || kind === "running" || kind === "waiting" ? 1 : kind === "error" ? 0.16 : 0;
}

type Props = {
  /** The same places for every target, so that lanes above each other can be compared. */
  blocks: { key: string; rows: { key: string }[] }[];
  markAt: (row: string) => (Pick<Mark, "kind" | "credit"> & { label: string }) | undefined;
  onOpen: (row: string) => void;
};

/** All answers of a target in one line: a full bar is a solved question. The sheet has the same for the keyboard. */
export function Barcode({ blocks, markAt, onOpen }: Props) {
  const { starts, total } = barPlaces(blocks.map((block) => block.rows.length));
  return (
    <svg className="bench-barcode" viewBox={`0 0 ${total} 1`} preserveAspectRatio="none" aria-hidden="true">
      {blocks.map((block, index) => block.rows.map((row, place) => {
        const mark = markAt(row.key);
        if (!mark) return null;
        const x = starts[index] + place;
        return (
          <g key={row.key} className="bench-bar" data-kind={mark.kind} data-row={row.key} onClick={() => onOpen(row.key)}>
            <title>{mark.label}</title>
            <rect className="bench-bar-paper" x={x} width={WIDTH} height={1} />
            <rect className="bench-bar-ink" x={x} width={WIDTH} height={1} style={{ transform: `scaleY(${height(mark)})` }} />
          </g>
        );
      }))}
    </svg>
  );
}

/** The same as a small picture of a whole run. */
export function BarcodeThumb({ kinds }: { kinds: MarkKind[] }) {
  const path = (shown: (kind: MarkKind) => number) => kinds.map((kind, index) => {
    const tall = shown(kind);
    return tall ? `M${index} 1v${-tall}h${WIDTH}v${tall}z` : "";
  }).join("");
  return (
    <svg className="bench-thumb" viewBox={`0 0 ${kinds.length - 1 + WIDTH} 1`} preserveAspectRatio="none" aria-hidden="true">
      <path className="bench-bar-paper" d={path((kind) => (kind === "skipped" ? 0 : 1))} />
      <path className="bench-bar-ink" d={path((kind) => (kind === "passed" ? 1 : kind === "partial" ? 0.5 : 0))} />
      <path className="bench-bar-wait" d={path((kind) => (kind === "waiting" ? 1 : 0))} />
    </svg>
  );
}
