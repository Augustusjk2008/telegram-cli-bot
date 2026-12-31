import { ChartBarDecreasing, Download, LoaderCircle, PanelsTopLeft, Pin, PinOff, Play, RotateCcw, Square, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { BenchmarkReport, BenchmarkRunSummary, BenchmarkSuite, BenchmarkTarget } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { ChatConfirmDialog } from "../ChatConfirmDialog";
import { cliName, reasonName, suiteName } from "./bank";
import type { Pick } from "./CompareView";
import { Elapsed } from "./Elapsed";
import { formatMoment } from "./format";
import { runsBefore, shortfall, standardsOf } from "./ladder";
import { buildSheet, isActive, rowCount, RUN_NAMES, totalsOf } from "./results";
import { ResultSheet } from "./ResultSheet";
import { ResumeDialog } from "./ResumeDialog";
import { useEntry } from "./useEntry";
import { usePolling } from "./usePolling";

type Props = {
  client: WebBotClient;
  /** May change the run and start others. */
  canRun: boolean;
  runId: string;
  /** The known runs, to judge this one together with those before it. */
  runs: BenchmarkRunSummary[];
  /** Those that are offered now. */
  suites: BenchmarkSuite[];
  /** Opens a page that a model has made, or all of them. */
  onWork: (workId?: string) => void;
  onAgain: (run: BenchmarkReport) => void;
  onCompare: (picks: Pick[]) => void;
  /** Something the list of runs shows has changed. */
  onChanged: () => void;
  onExport: () => Promise<void>;
  onRemove: () => void;
};

type Behind = NonNullable<ReturnType<typeof shortfall>> & { name: string; picks: Pick[] };

const nameOf = (target: BenchmarkTarget) => [target.model || cliName(target.cliType), target.effort].filter(Boolean).join(" ");

/** Fewer questions than this show nothing but a steep fall. */
const LONG_RUN = 40;

/** Which targets did clearly worse than the same model on the ladder. A short run is also judged together with the two before it. */
async function compareToLadder(client: WebBotClient, run: BenchmarkReport, runs: BenchmarkRunSummary[]): Promise<Behind[]> {
  const ladder = await client.benchmarks.ladder();
  const read = async (pick: Pick) => ({ run: (await client.benchmarks.run(pick.runId))!, targetId: pick.targetId });
  const found = await Promise.all(run.targets.map(async (target): Promise<Behind[]> => {
    const side = { run, targetId: target.id };
    // Of the results that count there, the one with the most questions in common.
    const standards = await Promise.all(standardsOf(ladder, target).map(async ({ runId, id }) => {
      const measure = await read({ runId, targetId: id });
      return { measure, shared: rowCount(buildSheet([side, measure], true)) };
    }));
    const [standard] = standards.sort((left, right) => right.shared - left.shared);
    if (!standard?.shared) return [];
    const { measure } = standard;
    const own = { runId: run.id, targetId: target.id };
    const best = { runId: measure.run.id, targetId: measure.targetId };
    const alone = shortfall([side], measure);
    if (alone) return [{ ...alone, name: nameOf(target), picks: [own, best] }];
    const before = new Set(run.instances.map(({ questionId }) => questionId)).size < LONG_RUN ? runsBefore(runs, run, target, 2) : [];
    const together = before.length ? shortfall([side, ...await Promise.all(before.map(read))], measure) : null;
    return together ? [{ ...together, name: nameOf(target), picks: [own, ...before, best] }] : [];
  }));
  return found.flat();
}

/** Why a run or some of its targets stopped early. */
function stopReasons({ stopReason, targets }: BenchmarkReport) {
  const names = new Map<string, string[]>();
  for (const target of targets) {
    if (target.stopReason) names.set(target.stopReason, [...(names.get(target.stopReason) || []), nameOf(target)]);
  }
  return [
    ...(stopReason ? [reasonName(stopReason)] : []),
    ...[...names].map(([reason, stopped]) => (stopped.length < targets.length ? `${stopped.join("、")}：` : "") + reasonName(reason)),
  ];
}

/** One run, filled in while it is under way. */
export function RunView({ client, canRun, runId, runs, suites, onWork, onAgain, onCompare, onChanged, onExport, onRemove }: Props) {
  const [run, setRun] = useState<BenchmarkReport | null>(null);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [resuming, setResuming] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const [behind, setBehind] = useState<Behind[]>([]);
  const active = !run || isActive(run.status);
  const status = run?.status;
  // Somebody else has resumed it, scored a page or changed its place on the ladder.
  const outdated = Boolean(run && runs.some(({ id, revision }) => id === runId && revision > run.revision));

  usePolling(async () => {
    try {
      const next = await client.benchmarks.run(runId, run?.revision);
      setError("");
      // An older answer can arrive after that of a button.
      if (next) setRun((known) => (known && known.revision > next.revision ? known : next));
    } catch (err) {
      setError(getErrorMessage(err, "加载评测失败"));
    }
  }, 2000, active || outdated);

  useEffect(() => { if (status) onChanged(); }, [status]);

  useEffect(() => {
    setBehind([]);
    if (!run || active || !suites.length) return;
    let current = true;
    // Only an addition to the results, so nothing is said when it fails.
    void compareToLadder(client, run, runs).then((found) => { if (current) setBehind(found); }, () => undefined);
    return () => { current = false; };
  }, [active, client, suites, run?.id]);

  const [sheet, shared] = useMemo(() => {
    const targets = run?.targets.map((target) => ({ run, targetId: target.id })) || [];
    return [run && buildSheet(targets), run && targets.length > 1 && !isActive(run.status) ? buildSheet(targets, true) : undefined];
  }, [run]);
  const { enter, question } = useEntry(client, act, (targets) => {
    for (const target of targets) showOnLadder(target, true);
    onChanged();
  });
  if (!run || !sheet) {
    return error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : (
      <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在加载</p>
    );
  }

  async function act(action: () => Promise<void>, fallback: string) {
    setConfirming(false);
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (err) {
      setError(getErrorMessage(err, fallback));
    } finally {
      setBusy(false);
    }
  }

  function showOnLadder({ id }: BenchmarkTarget, onLadder: boolean) {
    setRun((known) => known && { ...known, targets: known.targets.map((item) => (item.id === id ? { ...item, onLadder } : item)) });
  }
  const leave = (target: BenchmarkTarget) => act(async () => {
    await client.benchmarks.leaveLadder(target.id);
    showOnLadder(target, false);
    onChanged();
  }, "移出失败");

  const totals = totalsOf(run.instances);
  const calls = run.instances.length - totals.skipped;
  const reasons = stopReasons(run);
  const onLadder = run.targets.some((target) => target.onLadder);
  const exporting = (
    <button type="button" className="orbit-btn orbit-btn--ghost orbit-btn--icon" disabled={busy} aria-label="导出" title="导出"
      onClick={() => void act(onExport, "导出失败")}>
      <Download className="h-4 w-4" aria-hidden="true" />
    </button>
  );
  return (
    <article className="bench-result" aria-label="评测结果">
      <header className="bench-result-head">
        <h2>{suiteName(run.suiteId)}<time dateTime={new Date(run.createdAt).toISOString()}>{formatMoment(run.createdAt)}</time></h2>
        <p className="bench-result-notes">
          <span data-status={run.status}>{RUN_NAMES[run.status]}</span>
          <span role={active ? "progressbar" : undefined} aria-label={active ? "进度" : undefined} aria-valuemin={active ? 0 : undefined} aria-valuemax={active ? calls : undefined} aria-valuenow={active ? calls - totals.open : undefined}>
            {active ? `${calls - totals.open}/${calls} 次调用` : `${totals.graded + totals.waiting}/${calls} 次作答`}
          </span>
          {run.startedAt ? <Elapsed from={run.startedAt} to={active ? null : run.finishedAt} /> : null}
          <span>{run.settings.executionProfile === "existing" ? "沿用我的配置" : "统一条件"}</span>
          {run.settings.repetitions > 1 ? <span>重复 {run.settings.repetitions} 次</span> : null}
        </p>
        <div className="bench-result-actions">
          {!canRun ? (active ? null : exporting) : active ? (
            <button type="button" className="orbit-btn orbit-btn--secondary" disabled={busy || run.status === "cancelling"} onClick={() => setConfirming(true)}>
              <Square className="h-3.5 w-3.5" aria-hidden="true" />停止
            </button>
          ) : (
            <>
              {totals.waiting ? (
                <button type="button" className="orbit-btn orbit-btn--primary" onClick={() => onWork()}>
                  <PanelsTopLeft className="h-4 w-4" aria-hidden="true" />评分 {totals.waiting} 件作品
                </button>
              ) : null}
              {run.resumable ? (
                <button type="button" className={`orbit-btn orbit-btn--${totals.waiting ? "secondary" : "primary"}`} disabled={busy} onClick={() => setChoosing(true)}>
                  {resuming ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Play className="h-4 w-4" aria-hidden="true" />}
                  继续 {run.resumable} 题
                </button>
              ) : null}
              <button type="button" className="orbit-btn orbit-btn--secondary" onClick={() => onAgain(run)}>
                <RotateCcw className="h-4 w-4" aria-hidden="true" />再测一次
              </button>
              <button type="button" className="orbit-btn orbit-btn--ghost orbit-btn--icon" disabled={busy}
                aria-label={run.pinned ? "取消固定" : "固定"} title={run.pinned ? "取消固定" : "固定"}
                onClick={() => void act(async () => {
                  await client.benchmarks.setPinned(run.id, !run.pinned);
                  setRun({ ...run, pinned: !run.pinned });
                  onChanged();
                }, "操作失败")}>
                {run.pinned ? <PinOff className="h-4 w-4" aria-hidden="true" /> : <Pin className="h-4 w-4" aria-hidden="true" />}
              </button>
              {exporting}
              <button type="button" className="orbit-btn orbit-btn--ghost orbit-btn--icon" disabled={busy || run.pinned || onLadder} aria-label="删除" title="删除" onClick={onRemove}>
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </>
          )}
        </div>
      </header>
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {reasons.length ? <p className="bench-note" data-tone="warning">{reasons.join("；")}</p> : null}
      {behind.map(({ picks, name, shared: questions, now, before }) => (
        <p key={picks[0].targetId} className="bench-note" data-tone="warning">
          {name} 明显低于天梯：{picks.length > 2 ? `最近 ${picks.length - 1} 次的 ` : ""}{questions} 道共同题目，{picks.length > 2 ? "平均" : "本次"}通过 {now}，天梯 {before}
          <button type="button" className="orbit-btn orbit-btn--ghost" onClick={() => onCompare(picks)}>对比</button>
        </p>
      ))}
      <ResultSheet
        client={client}
        suites={suites}
        sheet={sheet}
        shared={shared}
        onWork={onWork}
        action={(target) => (canRun && (target.onLadder || !active && run.ranked) ? (
          <button type="button" className="bench-key" aria-pressed={Boolean(target.onLadder)} disabled={busy}
            onClick={() => void (target.onLadder ? leave(target) : enter([target]))}>
            <ChartBarDecreasing className="h-3.5 w-3.5" aria-hidden="true" />{target.onLadder ? "移出天梯" : "加入天梯"}
          </button>
        ) : null)}
      />
      {question}
      {choosing ? (
        <ResumeDialog run={run} onCancel={() => setChoosing(false)} onChoose={(session, concurrency) => {
          setChoosing(false);
          setResuming(true);
          void act(async () => { setRun(await client.benchmarks.resume(run.id, session, concurrency)); }, "继续失败").finally(() => setResuming(false));
        }} />
      ) : null}
      {confirming ? (
        <ChatConfirmDialog label="停止评测" title="停止评测？" description={`还有 ${totals.open} 次调用未完成，已有的结果会保留。`} confirmLabel="停止" cancelLabel="继续评测" tone="danger"
          onCancel={() => setConfirming(false)}
          onConfirm={() => void act(async () => { setRun(await client.benchmarks.cancel(run.id)); }, "停止失败")} />
      ) : null}
    </article>
  );
}
