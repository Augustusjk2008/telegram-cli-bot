import { ChartBarDecreasing, LoaderCircle, Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { BenchmarkLadder, BenchmarkRunSummary, LadderResult } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { suiteName } from "./bank";
import { formatPoints } from "./format";
import { climb, OVERALL, rivalOf, sortBy, type Rung } from "./ladder";
import { candidatesOf, LadderPicker } from "./LadderPicker";
import { LadderSheet } from "./LadderSheet";
import { LadderTable } from "./LadderTable";
import { useEntry } from "./useEntry";
import { fillOf, vendorOf } from "./vendors";
import "./ladder.css";

type Props = {
  client: WebBotClient;
  /** May choose the results and start evaluations. */
  canRun: boolean;
  runs: BenchmarkRunSummary[];
  /** Reads older runs. Missing once all are here. */
  onMore?: () => void;
  onOpen: (runId: string) => void;
  /** Sets up an evaluation of a suite, or of the questions that a model still misses. */
  onStart: (suiteId: string, missing?: Rung) => void;
  /** A result has entered or left the ladder. */
  onChanged: () => void;
};

/** All models and what they can do in one table. A click on a model compares it with the best one. */
export function LadderView({ client, canRun, runs, onMore, onOpen, onStart, onChanged }: Props) {
  const [ladder, setLadder] = useState<BenchmarkLadder | null>(null);
  const [sort, setSort] = useState(OVERALL);
  const [error, setError] = useState("");
  /** The model on the sheet, and where its row was. */
  const [open, setOpen] = useState<{ key: string; from: DOMRect } | null>(null);
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  const pageRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      setLadder(await client.benchmarks.ladder());
    } catch (err) {
      setError(getErrorMessage(err, "加载天梯失败"));
    }
  }, [client]);
  // Others choose results as well, and every change raises the revision of its run.
  const entered = runs.filter((run) => run.targets.some((target) => target.onLadder)).map(({ id, revision }) => `${id} ${revision}`).join();
  useEffect(() => { void load(); }, [entered, load]);

  const rungs = useMemo(() => (ladder ? climb(ladder) : []), [ladder]);
  const order = useMemo(() => sortBy(rungs, sort), [rungs, sort]);
  const at = order.findIndex(({ key }) => key === open?.key);

  async function act(action: () => Promise<void>, fallback: string) {
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (err) {
      setError(getErrorMessage(err, fallback));
    } finally {
      setBusy(false);
    }
  }
  const { enter, question } = useEntry(client, act, async () => {
    setPicking(false);
    await load();
    onChanged();
  });
  const candidates = useMemo(
    () => (ladder && canRun ? candidatesOf(runs, new Set(ladder.models.flatMap(({ results }) => results.map(({ id }) => id)))) : []),
    [canRun, ladder, runs],
  );
  const leave = (result: LadderResult) => act(async () => {
    await client.benchmarks.leaveLadder(result.id);
    onChanged();
    await load();
  }, "移出失败");

  function step(by: number) {
    setOpen({ ...open!, key: order[(at + by + order.length) % order.length].key });
  }
  function close() {
    setOpen(null);
    // Back to the row of the model that was seen last.
    pageRef.current?.querySelectorAll<HTMLElement>(".ladder-row")[at]?.focus({ preventScroll: true });
  }
  const suiteId = ladder?.suiteId ?? "";
  const vendors = [...new Set(rungs.map(({ model }) => vendorOf(model.model)))];
  return (
    <article className="bench-result" aria-label="天梯">
      <header className="bench-result-head">
        <h2>天梯</h2>
        <p className="bench-result-notes">
          {rungs.length ? <span>{rungs.length} 个模型</span> : null}
          {ladder ? <span>满分 {formatPoints(ladder.areas.reduce((sum, { points }) => sum + points, 0))}</span> : null}
          {vendors.map((vendor) => <span key={vendor.name} className="ladder-vendor"><i style={{ background: fillOf(vendor) }} />{vendor.name}</span>)}
        </p>
        <div className="bench-result-actions">
          {ladder?.models.length && candidates.length ? (
            <button type="button" className="orbit-btn orbit-btn--secondary" aria-expanded={picking} onClick={() => setPicking(!picking)}>
              <Plus className="h-4 w-4" aria-hidden="true" />加入成绩
            </button>
          ) : null}
        </div>
      </header>
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {!ladder && !error ? (
        <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在加载</p>
      ) : null}
      {ladder ? (
        <div ref={pageRef} className="bench-ladder">
          {candidates.length && (picking || !ladder.models.length) ? (
            <LadderPicker candidates={candidates} busy={busy} onMore={onMore} onEnter={(targets) => void enter(targets)}
              onCancel={ladder.models.length ? () => setPicking(false) : undefined} />
          ) : null}
          {rungs.length ? (
            <LadderTable ladder={ladder} rungs={order} sort={sort} onSort={setSort}
              onOpen={({ key }, row) => { setError(""); setOpen({ key, from: row.getBoundingClientRect() }); }} />
          ) : candidates.length ? null : (
            <div className="bench-ladder-empty">
              <ChartBarDecreasing className="h-8 w-8" aria-hidden="true" />
              <p>还没有成绩</p>
              {canRun ? <button type="button" className="bench-key" onClick={() => onStart(suiteId)}>评测{suiteName(suiteId)}</button> : null}
            </div>
          )}
        </div>
      ) : null}
      {ladder && open && at >= 0 ? (
        <LadderSheet ladder={ladder} rung={order[at]} rival={rivalOf(rungs, order[at])} from={open.from} error={error} busy={busy}
          onStep={step} onClose={close} onOpenRun={onOpen}
          onFill={canRun ? () => onStart(suiteId, order[at]) : undefined} onLeave={canRun ? (result) => void leave(result) : undefined} />
      ) : null}
      {question}
    </article>
  );
}
