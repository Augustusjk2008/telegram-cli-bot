import { useMemo, useState } from "react";
import type { WebBotClient } from "../../services/webBotClient";
import { getBotIdentityTextStyle } from "../../utils/botVisual";
import { formatCostAmount } from "../admin/costStatsModel";
import { AnswerPanel } from "./AnswerPanel";
import { AnswerSheet, Bubble, type SheetMark } from "./AnswerSheet";
import { cliName, letterOf, type SheetBlock } from "./bank";
import { formatDuration, formatMoment, formatTokens, targetDetails } from "./format";
import { columnResults, isSolved, isSplit, passRate, RESULT_NAMES, totalsOf, type Column, type Mark, type MarkKind, type Sheet, type Totals } from "./results";

type Props = {
  client: WebBotClient;
  sheet: Sheet;
  /** Says of each target when it was asked. */
  dated?: boolean;
};

const LEGEND: [MarkKind, string][] = [
  ["passed", "通过"], ["partial", "部分得分"], ["missed", "未通过"], ["error", "出错"],
  ["running", "作答中"], ["queued", "排队中"], ["stopped", "已停止"], ["skipped", "未发送"],
];

function describe(mark: Mark) {
  if (mark.results.length === 1) return RESULT_NAMES[mark.results[0].status];
  const totals = totalsOf(mark.results);
  if (totals.graded) return `${totals.passed}/${totals.graded} 次通过`;
  return LEGEND.find(([kind]) => kind === mark.kind)![1];
}

/** The targets with their numbers, and below them the sheet itself. */
export function ResultSheet({ client, sheet, dated }: Props) {
  const [splitOnly, setSplitOnly] = useState(false);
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

  /** Counts questions, so a target with repetitions can be compared to one without. */
  function solved(block: SheetBlock, column: number) {
    const rates = block.rows.flatMap((row) => passRate(columns[column].marks.get(row.key)) ?? []);
    const count = rates.reduce((sum, rate) => sum + rate, 0);
    return rates.length ? Number(count.toFixed(1)) : "–";
  }

  const place = open && sheet.blocks.flatMap((block) => block.rows.map((row) => ({ block, row }))).find(({ row }) => row.key === open.row);
  return (
    <>
      <TargetTable columns={columns} totals={totals} dated={dated} />
      <div className="bench-sheet-head">
        <ul className="bench-legend" aria-label="图例">
          {LEGEND.filter(([kind]) => kinds.has(kind)).map(([kind, name]) => (
            <li key={kind}><Bubble letter="A" kind={kind} credit={0.5} />{name}</li>
          ))}
        </ul>
        {split.size ? (
          <button type="button" className="bench-split" aria-pressed={onlySplit} onClick={() => setSplitOnly(!splitOnly)}>
            <i className="bench-tick" aria-hidden="true" />
            {split.size} 题有分歧{columns.length === 2 ? soleWins(columns, split) : ""}
          </button>
        ) : null}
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
      {open && place ? (
        <AnswerPanel
          key={open.row}
          client={client}
          title={`${place.block.label} ${place.row.number}`}
          columns={columns}
          row={open.row}
          column={open.column}
          onColumn={(column) => setOpen({ row: open.row, column })}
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

function TargetTable({ columns, totals, dated }: { columns: Column[]; totals: Totals[]; dated?: boolean }) {
  return (
    <table className="bench-targets">
      <thead>
        <tr>
          <th scope="col">评测对象</th>
          <th scope="col">通过</th>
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
          const problems = total.failures.map(([status, count]) => `${RESULT_NAMES[status]} ${count}`);
          return (
            <tr key={column.key}>
              <th scope="row">
                <div className="bench-target">
                  <Bubble letter={letterOf(index)} kind="passed" className="bench-bubble--key" />
                  <div>
                    <div className="bench-target-model">{target.model || "默认模型"}</div>
                    <div className="bench-target-notes">
                      <span style={getBotIdentityTextStyle(target.cliType)}>{cliName(target.cliType)} {target.cliVersion}</span>
                      {targetDetails(target) ? <span>{targetDetails(target)}</span> : null}
                      {dated ? <span>{formatMoment(run.createdAt)}</span> : null}
                      {dated ? <span>{run.settings.executionProfile === "existing" ? "沿用我的配置" : "统一条件"}</span> : null}
                    </div>
                  </div>
                </div>
              </th>
              <td data-label="通过">
                <span className="bench-score"><b>{total.passed}</b>/{total.graded}</span>
                {total.graded ? <span className="bench-rate">{Math.round((total.passed / total.graded) * 100)}%</span> : null}
                {problems.length ? <span className="bench-trouble">{problems.join(" · ")}</span> : null}
              </td>
              <td data-label="平均得分">{total.credit === null ? "—" : Math.round(total.credit * 100)}</td>
              <td data-label="中位耗时">{formatDuration(total.durationMs)}</td>
              <td data-label="输出 tokens">{formatTokens(total.outputTokens)}</td>
              <td data-label="费用">{total.costs.map(({ amount, currency }) => formatCostAmount(amount, currency)).join(" + ") || "—"}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
