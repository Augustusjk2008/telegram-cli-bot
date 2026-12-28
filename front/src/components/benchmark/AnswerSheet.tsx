import type { CSSProperties, ReactNode } from "react";
import { letterOf, type SheetBlock } from "./bank";
import type { MarkKind } from "./results";

export type SheetMark = { kind: MarkKind; credit?: number; label: string };

type BubbleProps = { letter: string; kind: MarkKind; credit?: number; className?: string };

/** The letter of a target, filled in as far as the question was solved. */
export function Bubble({ letter, kind, credit = 0, className = "" }: BubbleProps) {
  return (
    <span
      className={`bench-bubble ${className}`}
      data-kind={kind}
      style={kind === "partial" ? { "--credit": `${Math.round(Math.min(0.85, Math.max(0.2, credit)) * 100)}%` } as CSSProperties : undefined}
      aria-hidden="true"
    >
      {kind === "error" ? "!" : kind === "skipped" ? "·" : letter}
    </span>
  );
}

type Props = {
  label: string;
  blocks: SheetBlock[];
  /** How many targets there are; each has its letter in every row. */
  columns: number;
  markAt: (row: string, column: number) => SheetMark | undefined;
  /** Printed at the edge of the row, like the timing marks of a real sheet. */
  isMarked?: (row: string) => boolean;
  header?: (block: SheetBlock) => ReactNode;
  number?: (block: SheetBlock, row: SheetBlock["rows"][number]) => ReactNode;
  /** One text below each letter. */
  footer?: (block: SheetBlock, column: number) => ReactNode;
  active?: { row: string; column: number } | null;
  onOpen?: (row: string, column: number) => void;
  /** The light goes to and fro over the sheet while its questions are checked. */
  checking?: boolean;
};

/** A question is a row and a target is a letter, so a row shows at a glance who solved it. */
export function AnswerSheet({ label, blocks, columns, markAt, isMarked, header, number, footer, active, onOpen, checking }: Props) {
  const large = columns <= 4 && blocks.every((block) => block.rows.length <= 3);
  const letters = Array.from({ length: columns }, (_, column) => letterOf(column));
  return (
    <div className="bench-sheet" data-large={large || undefined} data-checking={checking || undefined} role="group" aria-label={label} style={{ "--columns": columns } as CSSProperties}>
      {blocks.map((block) => (
        <section key={block.key} className="bench-block" aria-label={block.label}>
          {header ? header(block) : <h3 className="bench-block-name">{block.label}</h3>}
          {block.rows.map((row) => (
            <div key={row.key} className="bench-row" data-row={row.key} data-marked={isMarked?.(row.key) || undefined}>
              <i className="bench-tick" aria-hidden="true" />
              {number ? number(block, row) : <span className="bench-number">{row.number}</span>}
              {letters.map((letter, column) => {
                const mark = markAt(row.key, column);
                if (!mark) return <span key={letter} className="bench-bubble" data-kind="none" />;
                const bubble = <Bubble letter={letter} kind={mark.kind} credit={mark.credit} />;
                if (!onOpen) return <span key={letter} className="bench-hit" title={mark.label || undefined}>{bubble}</span>;
                const name = `${letter} · ${block.label} ${row.number} · ${mark.label}`;
                return (
                  <button
                    key={letter}
                    type="button"
                    className="bench-hit"
                    aria-label={name}
                    title={name}
                    aria-pressed={active?.row === row.key && active.column === column}
                    onClick={() => onOpen(row.key, column)}
                  >
                    {bubble}
                  </button>
                );
              })}
            </div>
          ))}
          {footer ? (
            <div className="bench-row bench-row--sum">
              <i className="bench-tick" aria-hidden="true" />
              <span className="bench-number" />
              {letters.map((letter, column) => <span key={letter} className="bench-hit">{footer(block, column)}</span>)}
            </div>
          ) : null}
        </section>
      ))}
    </div>
  );
}
