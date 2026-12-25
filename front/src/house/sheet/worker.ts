import { Stage } from "./stage";
import type { FromStage, ToStage } from "./link";

/* The stage in a thread of its own, where the work of the page cannot hold it up. */

const scope = self as unknown as { postMessage: (message: FromStage) => void; onmessage: ((event: MessageEvent<ToStage>) => void) | null };
let stage: Stage | null = null;

scope.onmessage = ({ data }) => {
  if (data.kind === "open") {
    stage = new Stage(data.canvas, {
      ready: () => scope.postMessage({ kind: "ready" }),
      failed: (reason) => scope.postMessage({ kind: "failed", reason }),
    }, data.measured);
  } else if (data.kind === "orders") stage?.take(data.orders);
  else if (data.kind === "began") stage?.began(data.since, data.at);
  else if (data.kind === "show") stage?.show(data.visible);
  else if (stage) scope.postMessage({ kind: "stats", stats: stage.stats });
};
