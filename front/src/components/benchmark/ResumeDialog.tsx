import type { BenchmarkSession } from "../../services/benchmarks";
import { ChatConfirmDialog } from "../ChatConfirmDialog";

type Props = {
  run: { resumable?: number; continuable?: number };
  onChoose: (session: BenchmarkSession) => void;
  onCancel: () => void;
};

/** Whether the questions without a result go on in their sessions or start over in new ones. */
export function ResumeDialog({ run: { resumable = 0, continuable = 0 }, onChoose, onCancel }: Props) {
  const lost = resumable - continuable;
  const choice = { label: "继续评测", title: `继续 ${resumable} 题`, onCancel };
  if (!continuable) {
    return <ChatConfirmDialog {...choice} description="没有保留的会话，只能重新开始。" confirmLabel="新会话重新开始" onConfirm={() => onChoose("new")} />;
  }
  return (
    <ChatConfirmDialog
      {...choice}
      description={lost ? `${continuable} 题的会话还在，另外 ${lost} 题只能重新开始。` : "出错前的会话都还在。"}
      alternateLabel={lost ? "全部重新开始" : "新会话重新开始"}
      onAlternate={() => onChoose("new")}
      confirmLabel="在原会话中继续"
      onConfirm={() => onChoose("same")}
    />
  );
}
