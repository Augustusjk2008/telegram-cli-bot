import type { ReactNode } from "react";
import type { BenchmarkRunSummary } from "../../services/benchmarks";
import { BarcodeThumb } from "./Barcode";
import { cliName, suiteName } from "./bank";
import { formatMoment, targetDetails, targetName } from "./format";
import { countTotals, markKinds, RUN_NAMES } from "./results";

type Props = {
  run: BenchmarkRunSummary;
  target: BenchmarkRunSummary["targets"][number];
  checked: boolean;
  disabled?: boolean;
  onCheck: (on: boolean) => void;
  /** The number at the end of the row. */
  children: ReactNode;
};

/** One model of a run as a row that can be ticked. */
export function RecordRow({ run, target, checked, disabled, onCheck, children }: Props) {
  const totals = countTotals(target.counts);
  const details = targetDetails({ ...target, effort: null });
  return (
    <li>
      <label>
        <input type="checkbox" checked={checked} disabled={disabled}
          aria-label={`${targetName(target)}，${suiteName(run.suiteId)}，${formatMoment(run.createdAt)}`}
          onChange={(event) => onCheck(event.target.checked)} />
        <span className="bench-rung-name">
          <span className="bench-target-model">{target.model || cliName(target.cliType)}{target.effort ? <i> {target.effort}</i> : null}</span>
          <span className="bench-target-notes">
            <span>{suiteName(run.suiteId)}</span>
            <time dateTime={new Date(run.createdAt).toISOString()}>{formatMoment(run.createdAt)}</time>
            <span>{cliName(target.cliType)}</span>
            {details ? <span>{details}</span> : null}
            {run.status === "completed" ? null : <span className="bench-trouble">{RUN_NAMES[run.status]}</span>}
            {totals.failed ? <span className="bench-trouble">{totals.failed} 题出错</span> : null}
            {totals.waiting ? <span>{totals.waiting} 件待评分</span> : null}
          </span>
        </span>
        <span className="bench-picker-lane">{target.results?.length ? <BarcodeThumb kinds={markKinds(target)} /> : null}</span>
        <span className="bench-picker-count">{children}</span>
      </label>
    </li>
  );
}
