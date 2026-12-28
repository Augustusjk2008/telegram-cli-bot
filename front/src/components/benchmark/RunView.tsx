import { ChartBarDecreasing, LoaderCircle, Pin, PinOff, RotateCcw, Square, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { BenchmarkReport, BenchmarkTarget } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { ChatConfirmDialog } from "../ChatConfirmDialog";
import { reasonName, suiteName } from "./bank";
import type { Pick } from "./CompareView";
import { Elapsed } from "./Elapsed";
import { formatMoment } from "./format";
import { shortfall, standardOf } from "./ladder";
import { buildSheet, isActive, RUN_NAMES, totalsOf } from "./results";
import { ResultSheet } from "./ResultSheet";
import { useEntry } from "./useEntry";
import { usePolling } from "./usePolling";

type Props = {
  client: WebBotClient;
  runId: string;
  /** The suite whose results can enter the ladder. */
  ladderSuite?: string;
  onAgain: (run: BenchmarkReport) => void;
  onCompare: (picks: Pick[]) => void;
  /** Something the list of runs shows has changed. */
  onChanged: () => void;
  onRemove: () => void;
};

type Behind = { name: string; picks: Pick[]; shared: number; now: number; before: number };

/** Which targets did clearly worse than the same model on the ladder. */
async function compareToLadder(client: WebBotClient, run: BenchmarkReport): Promise<Behind[]> {
  const ladder = await client.benchmarks.ladder();
  const found = await Promise.all(run.targets.map(async (target): Promise<Behind[]> => {
    const standard = standardOf(ladder, target);
    const other = standard && await client.benchmarks.run(standard.runId);
    const result = other && shortfall({ run, targetId: target.id }, { run: other, targetId: standard.id });
    return result ? [{
      ...result, name: [target.model, target.effort].filter(Boolean).join(" "),
      picks: [{ runId: run.id, targetId: target.id }, { runId: other.id, targetId: standard.id }],
    }] : [];
  }));
  return found.flat();
}

/** One run, filled in while it is under way. */
export function RunView({ client, runId, ladderSuite, onAgain, onCompare, onChanged, onRemove }: Props) {
  const [run, setRun] = useState<BenchmarkReport | null>(null);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [behind, setBehind] = useState<Behind[]>([]);
  const active = !run || isActive(run.status);
  const status = run?.status;

  usePolling(async () => {
    try {
      const next = await client.benchmarks.run(runId, run?.revision);
      setError("");
      // An older answer can arrive after that of a button.
      if (next) setRun((known) => (known && known.revision > next.revision ? known : next));
    } catch (err) {
      setError(getErrorMessage(err, "加载评测失败"));
    }
  }, 2000, active);

  useEffect(() => { if (status) onChanged(); }, [status]);

  useEffect(() => {
    if (!run || active || !ladderSuite) return;
    let current = true;
    // Only an addition to the results, so nothing is said when it fails.
    void compareToLadder(client, run).then((found) => { if (current) setBehind(found); }, () => undefined);
    return () => { current = false; };
  }, [active, client, ladderSuite, run?.id]);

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
  const reasons = [...new Set([run.stopReason, ...run.targets.map((target) => target.stopReason)])].filter((item): item is string => Boolean(item));
  const onLadder = run.targets.some((target) => target.onLadder);
  return (
    <article className="bench-result" aria-label="评测结果">
      <header className="bench-result-head">
        <h2>{suiteName(run.suiteId)}<time dateTime={new Date(run.createdAt).toISOString()}>{formatMoment(run.createdAt)}</time></h2>
        <p className="bench-result-notes">
          <span data-status={run.status}>{RUN_NAMES[run.status]}</span>
          <span role={active ? "progressbar" : undefined} aria-label={active ? "进度" : undefined} aria-valuemin={active ? 0 : undefined} aria-valuemax={active ? calls : undefined} aria-valuenow={active ? calls - totals.open : undefined}>
            {calls - totals.open}/{calls} 次调用
          </span>
          {run.startedAt ? <Elapsed from={run.startedAt} to={active ? null : run.finishedAt} /> : null}
          <span>{run.settings.executionProfile === "existing" ? "沿用我的配置" : "统一条件"}</span>
          {run.settings.repetitions > 1 ? <span>重复 {run.settings.repetitions} 次</span> : null}
        </p>
        <div className="bench-result-actions">
          {active ? (
            <button type="button" className="orbit-btn orbit-btn--secondary" disabled={busy || run.status === "cancelling"} onClick={() => setConfirming(true)}>
              <Square className="h-3.5 w-3.5" aria-hidden="true" />停止
            </button>
          ) : (
            <>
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
              <button type="button" className="orbit-btn orbit-btn--ghost orbit-btn--icon" disabled={busy || run.pinned || onLadder} aria-label="删除" title="删除" onClick={onRemove}>
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </>
          )}
        </div>
      </header>
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {reasons.length ? <p className="bench-note" data-tone="warning">{reasons.map(reasonName).join("；")}</p> : null}
      {behind.map(({ picks, name, shared: questions, now, before }) => (
        <p key={picks[0].targetId} className="bench-note" data-tone="warning">
          {name} 明显低于天梯：{questions} 道共同题目，本次通过 {now}，天梯 {before}
          <button type="button" className="orbit-btn orbit-btn--ghost" onClick={() => onCompare(picks)}>对比</button>
        </p>
      ))}
      <ResultSheet
        client={client}
        sheet={sheet}
        shared={shared}
        action={(target) => (target.onLadder || !active && run.suiteId === ladderSuite ? (
          <button type="button" className="bench-key" aria-pressed={Boolean(target.onLadder)} disabled={busy} 
            onClick={() => void (target.onLadder ? leave(target) : enter([target]))}>
            <ChartBarDecreasing className="h-3.5 w-3.5" aria-hidden="true" />{target.onLadder ? "移出天梯" : "加入天梯"}
          </button>
        ) : null)}
      />
      {question}
      {confirming ? (
        <ChatConfirmDialog label="停止评测" title="停止评测？" description={`还有 ${totals.open} 次调用未完成，已有的结果会保留。`} confirmLabel="停止" cancelLabel="继续评测" tone="danger"
          onCancel={() => setConfirming(false)}
          onConfirm={() => void act(async () => { setRun(await client.benchmarks.cancel(run.id)); }, "停止失败")} />
      ) : null}
    </article>
  );
}
