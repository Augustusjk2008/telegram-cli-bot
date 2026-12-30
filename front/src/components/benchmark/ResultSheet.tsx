import { useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { BenchmarkSuite, BenchmarkTarget } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { formatCostAmount } from "../admin/costStatsModel";
import { AnswerPanel } from "./AnswerPanel";
import { AnswerSheet, Bubble, type SheetMark } from "./AnswerSheet";
import { Barcode, barPlaces } from "./Barcode";
import { cliName, letterOf, type SheetBlock } from "./bank";
import { Elapsed } from "./Elapsed";
import { formatDuration, formatMoment, formatPoints, formatTokens, targetDetails } from "./format";
import { Reach } from "./Reach";
import {
  boardsOf, columnResults, countsByScore, isActive, isSolved, isSplit, lengthsOf, passRate, reachOf, RESULT_NAMES, rowCount, totalsOf, worthOf,
  type Column, type Mark, type MarkKind, type Sheet, type Totals,
} from "./results";
import { useReadingLight } from "./useReadingLight";

type Props = {
  client: WebBotClient;
  suites: BenchmarkSuite[];
  sheet: Sheet;
  /** The same without the questions that some target was not asked. */
  shared?: Sheet;
  /** Says of each target when it was asked. */
  dated?: boolean;
  action?: (target: BenchmarkTarget) => ReactNode;
  /** Opens a page that a model has made. */
  onWork: (workId: string) => void;
};

const LEGEND: [MarkKind, string][] = [
  ["passed", "通过"], ["partial", "部分得分"], ["missed", "未通过"], ["waiting", "待评分"], ["error", "出错"],
  ["running", "作答中"], ["queued", "排队中"], ["stopped", "已停止"], ["skipped", "未发送"],
];

function describe(mark: Mark) {
  if (mark.results.length === 1) return RESULT_NAMES[mark.results[0].status];
  const totals = totalsOf(mark.results);
  if (totals.graded) return `${totals.passed}/${totals.graded} 次通过`;
  return LEGEND.find(([kind]) => kind === mark.kind)![1];
}

/** The question under the pointer is lit on the sheet and in every barcode. */
function lightRow(page: HTMLElement, target: EventTarget | null) {
  const row = target instanceof Element ? target.closest<HTMLElement | SVGElement>("[data-row]")?.dataset.row : undefined;
  for (const item of page.querySelectorAll<HTMLElement | SVGElement>("[data-row]")) {
    if (row !== undefined && item.dataset.row === row) item.dataset.lit = "";
    else delete item.dataset.lit;
  }
}

/** The reader with one lane for each target, and below it the sheet itself. */
export function ResultSheet({ client, suites, sheet: whole, shared, dated, action, onWork }: Props) {
  const [sharedOnly, setSharedOnly] = useState(false);
  const [splitOnly, setSplitOnly] = useState(false);
  const pageRef = useRef<HTMLDivElement>(null);
  const lightRef = useRef<HTMLElement>(null);
  useReadingLight(pageRef, lightRef, whole.columns.every(({ run }) => !isActive(run.status)));
  const sharedRows = shared ? rowCount(shared) : 0;
  const canShare = sharedRows > 0 && sharedRows < rowCount(whole);
  const sheet = shared && canShare && sharedOnly ? shared : whole;
  const [open, setOpen] = useState<{ row: string; column: number } | null>(null);
  const { columns } = sheet;
  const totals = useMemo(() => columns.map((column) => totalsOf(columnResults(sheet, column))), [columns, sheet]);
  const split = useMemo(
    () => new Set(sheet.blocks.flatMap((block) => block.rows).filter((row) => isSplit(columns, row.key)).map((row) => row.key)),
    [columns, sheet],
  );
  const onlySplit = splitOnly && split.size > 0;
  const blocks = onlySplit
    ? sheet.blocks.map((block) => ({ ...block, rows: block.rows.filter((row) => split.has(row.key)) })).filter((block) => block.rows.length)
    : sheet.blocks;
  const kinds = new Set(columns.flatMap((column) => [...column.marks.values()].map((mark) => mark.kind)));

  function markAt(row: string, column: number): SheetMark | undefined {
    const mark = columns[column].marks.get(row);
    return mark && { kind: mark.kind, credit: mark.credit, label: describe(mark) };
  }

  /** Counts questions, so a target with repetitions can be compared to one without. Others count by their score. */
  function solved(block: SheetBlock, column: number) {
    if (countsByScore(block)) {
      const { credit } = totalsOf(columnResults({ ...sheet, blocks: [block] }, columns[column]));
      return credit === null ? "–" : Math.round(credit * 100);
    }
    const rates = block.rows.flatMap((row) => passRate(columns[column].marks.get(row.key)) ?? []);
    const count = rates.reduce((sum, rate) => sum + rate, 0);
    return rates.length ? Number(count.toFixed(1)) : "–";
  }

  const place = open && sheet.blocks.flatMap((block) => block.rows.map((row) => ({ block, row }))).find(({ row }) => row.key === open.row);
  return (
    <>
      <div
        ref={pageRef}
        className="bench-reading"
        onPointerOver={(event) => lightRow(event.currentTarget, event.target)}
        onPointerLeave={(event) => lightRow(event.currentTarget, null)}
      >
        <i ref={lightRef} className="bench-light" aria-hidden="true" />
        <Reader sheet={sheet} suites={suites} totals={totals} dated={dated} action={action} markAt={markAt} onOpen={(row, column) => setOpen({ row, column })} />
        <div className="bench-sheet-head">
          <ul className="bench-legend" aria-label="图例">
            {LEGEND.filter(([kind]) => kinds.has(kind)).map(([kind, name]) => (
              <li key={kind}><Bubble letter="A" kind={kind} credit={0.5} />{name}</li>
            ))}
          </ul>
          <div className="bench-filters">
            {canShare ? (
              <button type="button" className="bench-split" aria-pressed={sharedOnly} onClick={() => setSharedOnly(!sharedOnly)}>
                共同题目 {sharedRows}
              </button>
            ) : null}
            {split.size ? (
              <button type="button" className="bench-split" aria-pressed={onlySplit} onClick={() => setSplitOnly(!splitOnly)}>
                <i className="bench-tick" aria-hidden="true" />
                {split.size} 题有分歧{columns.length === 2 ? soleWins(columns, split) : ""}
              </button>
            ) : null}
          </div>
        </div>
        <AnswerSheet
          label="答题卡"
          blocks={blocks}
          columns={columns.length}
          markAt={markAt}
          isMarked={(row) => split.has(row)}
          footer={solved}
          active={open}
          onOpen={(row, column) => setOpen({ row, column })}
        />
      </div>
      {open && place ? (
        <AnswerPanel
          key={open.row}
          client={client}
          title={`${place.block.label} ${place.row.number}`}
          columns={columns}
          row={open.row}
          column={open.column}
          onColumn={(column) => setOpen({ row: open.row, column })}
          onWork={onWork}
          onClose={() => setOpen(null)}
        />
      ) : null}
    </>
  );
}

/** Of two targets, how many questions only the one or only the other solved. */
function soleWins(columns: Column[], split: Set<string>) {
  const wins = columns.map((column) => [...split].filter((row) => isSolved(column.marks.get(row))).length);
  return `：仅 ${letterOf(0)} 通过 ${wins[0]}，仅 ${letterOf(1)} 通过 ${wins[1]}`;
}

/** The machine that reads the sheet: every target with its whole paper as a barcode, and its numbers. */
function Reader({ sheet, suites, totals, dated, action, markAt, onOpen }: {
  sheet: Sheet;
  suites: BenchmarkSuite[];
  totals: Totals[];
  dated?: boolean;
  action?: Props["action"];
  markAt: (row: string, column: number) => SheetMark | undefined;
  onOpen: (row: string, column: number) => void;
}) {
  const { blocks, columns } = sheet;
  const worth = worthOf(sheet, suites);
  const names = new Map(blocks.flatMap((block) => block.rows.map((row) => [row.key, `${block.label} ${row.number}`])));
  const { starts, total: width } = barPlaces(blocks.map((block) => block.rows.length));
  const step = Math.min(...starts.slice(1).map((start, index) => start - starts[index]));
  return (
    <div className="bench-reader">
      <table data-many={columns.length > 3 || undefined}>
        <thead>
          <tr>
            <th scope="col">评测对象</th>
            <th scope="col"><span className="sr-only">答题</span></th>
            <th scope="col">{worth ? "智力分" : "通过"}</th>
            <th scope="col">平均得分</th>
            <th scope="col">中位耗时</th>
            <th scope="col">输出 tokens</th>
            <th scope="col">费用</th>
          </tr>
        </thead>
        <tbody>
          {columns.map((column, index) => {
            const { target, run } = column;
            const total = totals[index];
            const letter = letterOf(index);
            const score = worth ? target.points! : total.passed;
            const lengths = lengthsOf(sheet, column);
            return (
              <tr key={column.key}>
                <th scope="row">
                  <div className="bench-target">
                    <Bubble letter={letter} kind="passed" className="bench-bubble--key" />
                    <div>
                      <div className="bench-target-model">{target.model || "默认模型"}</div>
                      <div className="bench-target-notes">
                        <span>{cliName(target.cliType)} {target.cliVersion}</span>
                        {targetDetails(target) ? <span>{targetDetails(target)}</span> : null}
                        {dated ? <span>{formatMoment(run.createdAt)}</span> : null}
                        {dated ? <span>{run.settings.executionProfile === "existing" ? "沿用我的配置" : "统一条件"}</span> : null}
                      </div>
                      <Writing column={column} names={names} />
                      {action?.(target)}
                    </div>
                  </div>
                </th>
                <td className="bench-lane">
                  <Barcode
                    blocks={blocks}
                    markAt={(row) => {
                      const mark = markAt(row, index);
                      return mark && { kind: mark.kind, credit: mark.credit ?? 0, label: `${letter} · ${names.get(row)} · ${mark.label}` };
                    }}
                    onOpen={(row) => onOpen(row, index)}
                  />
                </td>
                <td className="bench-total">
                  <span className="bench-score">
                    <b data-score={score} style={{ minWidth: `${formatPoints(score).length}ch` }}>{formatPoints(score)}</b>/{worth ? formatPoints(worth) : total.graded}
                  </span>
                  {boardsOf(sheet, column, suites).map((board) => (
                    <span key={board.name} className="bench-half">
                      {board.name} {board.totals.passed}/{board.totals.graded} · 均分 {Math.round(board.totals.credit! * 100)}
                    </span>
                  ))}
                  {lengths.some(({ share }) => share !== null) ? (
                    <span className="bench-half">
                      {lengths.map(({ tokens, share }) => `${tokens}K ${share === null ? "–" : Math.round(share * 100)}`).join(" · ")}
                    </span>
                  ) : null}
                  <Reach className="bench-half" tokens={reachOf(lengths)} />
                  {total.waiting ? <span className="bench-half">{total.waiting} 件待评分</span> : null}
                  {total.failures.map(([status, count]) => (
                    <span key={status} className="bench-trouble" data-status={status}>{RESULT_NAMES[status]} {count}</span>
                  ))}
                </td>
                <td data-label="平均得分">{total.credit === null ? "—" : Math.round(total.credit * 100)}</td>
                <td data-label="中位耗时">{formatDuration(total.durationMs)}</td>
                <td data-label="输出 tokens">{formatTokens(total.outputTokens)}</td>
                <td data-label="费用">{total.costs.map(({ amount, currency }) => formatCostAmount(amount, currency)).join(" + ") || "—"}</td>
              </tr>
            );
          })}
        </tbody>
        <tfoot aria-hidden="true">
          <tr>
            <td />
            <td>
              <div className="bench-lane-foot">
                <div className="bench-lane-names" style={{ "--steps": width / step } as CSSProperties}>
                  {blocks.map((block, index) => (
                    <span key={block.key} style={{ left: `${(starts[index] / width) * 100}%` }}>{block.label}</span>
                  ))}
                </div>
              </div>
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

/** What a target is writing at this moment. */
function Writing({ column, names }: { column: Column; names: Map<string, string> }) {
  const running = [...column.marks].flatMap(([row, mark]) => mark.results
    .filter((result) => result.status === "running").map((result) => ({ row, result })));
  if (!running.length) return null;
  return (
    <div className="bench-writing">
      {running.map(({ row, result }) => (
        <span key={result.id}>{names.get(row)}{result.startedAt ? <Elapsed from={result.startedAt} to={null} /> : null}</span>
      ))}
    </div>
  );
}
