import { useState } from "react";
import type { BenchmarkRun, BenchmarkSession } from "../../services/benchmarks";
import { ChatConfirmDialog } from "../ChatConfirmDialog";
import { CONCURRENCY, NumberField } from "./NumberField";

type Props = {
  run: Pick<BenchmarkRun, "resumable" | "continuable" | "settings">;
  /** With the number of questions at the same time, if it was changed. */
  onChoose: (session: BenchmarkSession, concurrency?: number) => void;
  onCancel: () => void;
};

/** Whether the questions without a result go on in their sessions or start over in new ones. */
export function ResumeDialog({ run: { resumable = 0, continuable = 0, settings }, onChoose, onCancel }: Props) {
  const [concurrency, setConcurrency] = useState(settings.concurrency);
  const choose = (session: BenchmarkSession) => onChoose(session, concurrency === settings.concurrency ? undefined : concurrency);
  const lost = resumable - continuable;
  const choice = { label: "继续评测", title: `继续 ${resumable} 题`, onCancel, children: <NumberField label="同时作答" value={concurrency} options={CONCURRENCY} onChange={setConcurrency} /> };
  if (!continuable) {
    return <ChatConfirmDialog {...choice} description="没有保留的会话，只能重新开始。" confirmLabel="新会话重新开始" onConfirm={() => choose("new")} />;
  }
  return (
    <ChatConfirmDialog
      {...choice}
      description={lost ? `${continuable} 题的会话还在，另外 ${lost} 题只能重新开始。` : "出错前的会话都还在。"}
      alternateLabel={lost ? "全部重新开始" : "新会话重新开始"}
      onAlternate={() => choose("new")}
      confirmLabel="在原会话中继续"
      onConfirm={() => choose("same")}
    />
  );
}
