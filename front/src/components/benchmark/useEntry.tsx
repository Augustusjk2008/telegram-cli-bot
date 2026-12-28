import { useState } from "react";
import type { BenchmarkTarget } from "../../services/benchmarks";
import { WebApiClientError } from "../../services/types";
import type { WebBotClient } from "../../services/webBotClient";
import { ChatConfirmDialog } from "../ChatConfirmDialog";
import { targetName } from "./format";

/**
 * Results enter the ladder at once, unless some questions have no result of the model. Those count as unsolved
 * there, so the page asks first. `act` shows that it is busy and what went wrong.
 */
export function useEntry(
  client: WebBotClient,
  act: (action: () => Promise<void>, fallback: string) => Promise<void>,
  onEntered: (targets: BenchmarkTarget[]) => Promise<void> | void,
) {
  const [doubtful, setDoubtful] = useState<{ target: BenchmarkTarget; message: string }[]>([]);

  function enter(targets: BenchmarkTarget[], accepted = false) {
    setDoubtful([]);
    return act(async () => {
      const entered: BenchmarkTarget[] = [];
      const refused: typeof doubtful = [];
      try {
        for (const target of targets) {
          try {
            await client.benchmarks.enterLadder(target.id, accepted);
            entered.push(target);
          } catch (err) {
            if (!(err instanceof WebApiClientError) || err.code !== "benchmark_ladder_unanswered") throw err;
            refused.push({ target, message: err.message });
          }
        }
      } finally {
        setDoubtful(refused);
        if (entered.length) await onEntered(entered);
      }
    }, "加入失败");
  }

  const question = doubtful.length ? (
    <ChatConfirmDialog label="加入天梯" title="加入天梯？" confirmLabel="加入"
      description={doubtful.map(({ target, message }) => `${targetName(target)}：${message}`).join("")}
      onCancel={() => setDoubtful([])} onConfirm={() => void enter(doubtful.map(({ target }) => target), true)} />
  ) : null;
  return { enter, question };
}
