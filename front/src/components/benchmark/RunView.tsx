import { LoaderCircle, Pin, PinOff, RotateCcw, Square, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { BenchmarkReport } from "../../services/benchmarks";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { ChatConfirmDialog } from "../ChatConfirmDialog";
import { reasonName, suiteName } from "./bank";
import { formatDuration, formatMoment } from "./format";
import { buildSheet, isActive, RUN_NAMES, totalsOf } from "./results";
import { ResultSheet } from "./ResultSheet";
import { usePolling } from "./usePolling";

type Props = {
  client: WebBotClient;
  runId: string;
  botName: (alias: string) => string;
  onAgain: (run: BenchmarkReport) => void;
  /** Something the list of runs shows has changed. */
  onChanged: () => void;
  onRemoved: () => void;
};

/** One run, filled in while it is under way. */
export function RunView({ client, runId, botName, onAgain, onChanged, onRemoved }: Props) {
  const [run, setRun] = useState<BenchmarkReport | null>(null);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState<"cancel" | "remove" | "">("");
  const [busy, setBusy] = useState(false);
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

  const sheet = useMemo(() => run && buildSheet(run.targets.map((target) => ({ run, targetId: target.id }))), [run]);
  if (!run || !sheet) {
    return error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : (
      <p className="bench-wait" role="status"><LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />正在加载</p>
    );
  }

  async function act(action: () => Promise<void>, fallback: string) {
    setConfirming("");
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

  const totals = totalsOf(run.instances);
  const calls = run.instances.length - totals.skipped;
  const reasons = [...new Set([run.stopReason, ...run.targets.map((target) => target.stopReason)])].filter((item): item is string => Boolean(item));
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
          <span>{botName(run.botAlias)}</span>
          <span>{run.settings.executionProfile === "existing" ? "沿用我的配置" : "统一条件"}</span>
          {run.settings.repetitions > 1 ? <span>重复 {run.settings.repetitions} 次</span> : null}
        </p>
        <div className="bench-result-actions">
          {active ? (
            <button type="button" className="orbit-btn orbit-btn--secondary" disabled={busy || run.status === "cancelling"} onClick={() => setConfirming("cancel")}>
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
              <button type="button" className="orbit-btn orbit-btn--ghost orbit-btn--icon" disabled={busy || run.pinned} aria-label="删除" title="删除" onClick={() => setConfirming("remove")}>
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </>
          )}
        </div>
      </header>
      {error ? <p className="bench-note" data-tone="danger" role="alert">{error}</p> : null}
      {reasons.length ? <p className="bench-note" data-tone="warning">{reasons.map(reasonName).join("；")}</p> : null}
      <ResultSheet client={client} sheet={sheet} />
      {confirming === "cancel" ? (
        <ChatConfirmDialog label="停止评测" title="停止评测？" description={`还有 ${totals.open} 次调用未完成，已有的结果会保留。`} confirmLabel="停止" cancelLabel="继续评测" tone="danger"
          onCancel={() => setConfirming("")}
          onConfirm={() => void act(async () => { setRun(await client.benchmarks.cancel(run.id)); }, "停止失败")} />
      ) : null}
      {confirming === "remove" ? (
        <ChatConfirmDialog label="删除评测" title="删除评测？" description="题目结果和回答会一并删除，无法恢复。" confirmLabel="删除" tone="danger"
          onCancel={() => setConfirming("")}
          onConfirm={() => void act(async () => { await client.benchmarks.remove(run.id); onRemoved(); }, "删除失败")} />
      ) : null}
    </article>
  );
}

function Elapsed({ from, to }: { from: number; to: number | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (to) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [to]);
  const seconds = Math.max(0, Math.floor(((to ?? now) - from) / 1000));
  return <span>{seconds < 10 ? `${seconds} 秒` : formatDuration(seconds * 1000)}</span>;
}
