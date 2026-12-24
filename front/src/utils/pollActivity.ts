import type { ActivitySnapshot } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";

/** A client that can tell what every agent is doing. */
export type ActivitySource = Pick<WebBotClient, "getActivity">;

const READ_MS = 2_000;
/** After an error, or on a host that does not report steps: it may have been updated by then. */
const RETRY_MS = 30_000;

/** Asks the host again and again what everybody is doing, for as long as the page is looked at. The result ends it. */
export function pollActivity(client: ActivitySource, onAnswer: (data: ActivitySnapshot | null) => void) {
  let stopped = false;
  let asking = false;
  let timer = 0;
  const read = async () => {
    window.clearTimeout(timer);
    if (stopped || asking || !client.getActivity || document.visibilityState === "hidden") return;
    asking = true;
    let next = RETRY_MS;
    try {
      const data = await client.getActivity();
      if (stopped) return;
      onAnswer(data);
      if (data) next = READ_MS;
    } catch {
      // What was known last stays.
    } finally {
      asking = false;
    }
    if (!stopped) timer = window.setTimeout(read, next);
  };
  void read();
  document.addEventListener("visibilitychange", read);
  return () => {
    stopped = true;
    window.clearTimeout(timer);
    document.removeEventListener("visibilitychange", read);
  };
}
