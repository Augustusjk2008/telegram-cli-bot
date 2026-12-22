import type { WebBotClient } from "./webBotClient";

type WatchOptions = {
  /** Only hints about this Bot count. */
  botAlias?: string;
  /** Keep refreshing on hints while the page is hidden. */
  whileHidden?: boolean;
  /** Interval of the fallback for missed socket hints; 0 leaves it to the caller. */
  pollMs?: number;
};

/** Refresh activity on turn boundaries, with a fallback for missed socket hints. */
export function watchChatActivity(
  client: WebBotClient,
  refresh: (initial: boolean) => Promise<unknown>,
  { botAlias, whileHidden = false, pollMs = 15_000 }: WatchOptions = {},
) {
  const alias = botAlias?.trim().toLowerCase();
  const paused = () => !whileHidden && document.visibilityState === "hidden";
  let stopped = false;
  let running = false;
  let pending = false;
  let timer: number | undefined;

  function schedule() {
    if (stopped || paused()) return;
    if (running) {
      pending = true;
    } else if (timer === undefined) {
      timer = window.setTimeout(() => run(false), 150);
    }
  }

  async function run(initial: boolean) {
    timer = undefined;
    if (stopped || (!initial && paused())) return;
    running = true;
    try {
      await refresh(initial);
    } finally {
      running = false;
      if (pending) {
        pending = false;
        schedule();
      }
    }
  }

  void run(true);
  const unsubscribe = client.subscribeChatSync?.((event) => {
    if (event.type === "status") {
      if (event.active) schedule();
    } else if ((!alias || event.botAlias.trim().toLowerCase() === alias) && (
      event.reason === "turn_started" || event.reason === "turn_finished"
      || (!alias && event.reason === "cluster")
      // A Bot's chat catalog also changes when one of its named chats is deleted.
      || (!!alias && event.reason === "conversation")
    )) {
      schedule();
    }
  });
  const poll = pollMs > 0 ? window.setInterval(schedule, pollMs) : undefined;
  window.addEventListener("focus", schedule);
  document.addEventListener("visibilitychange", schedule);
  return () => {
    stopped = true;
    unsubscribe?.();
    window.clearTimeout(timer);
    window.clearInterval(poll);
    window.removeEventListener("focus", schedule);
    document.removeEventListener("visibilitychange", schedule);
  };
}
