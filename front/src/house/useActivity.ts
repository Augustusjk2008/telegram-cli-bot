import { useEffect, useMemo, useState } from "react";
import { getBusyActivity, isBotBusy } from "../app/botActivity";
import type { BotSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { Feed } from "../utils/feed";
import type { Report } from "./activity";

const READ_MS = 2_000;
/** After an error, or on a host that does not report steps: it may have been updated by then. */
const RETRY_MS = 30_000;

/** Asks the host what everybody is doing, for as long as somebody works and the page is looked at. */
export function useActivity(client: WebBotClient, bots: readonly BotSummary[]) {
  const [reports] = useState(() => new Feed<Report>({ data: null, at: 0 }));
  const [report, setReport] = useState(reports.read);
  // A turn that begins or ends is asked about at once.
  const working = useMemo(
    () => JSON.stringify(bots.filter(isBotBusy).map((bot) => [bot.alias, ...getBusyActivity(bot).chats.map(({ id }) => id)])),
    [bots],
  );
  // The child agents that have just finished are still on their way out.
  const lingering = Boolean(report.data?.items.length);
  const wanted = working !== "[]" || lingering;

  useEffect(() => {
    if (!wanted || !client.getActivity) return;
    let stopped = false;
    let asking = false;
    let timer = 0;
    const read = async () => {
      window.clearTimeout(timer);
      if (stopped || asking || document.visibilityState === "hidden") return;
      asking = true;
      let next = RETRY_MS;
      try {
        const data = await client.getActivity!();
        if (stopped) return;
        const heard = { data, at: Date.now() };
        reports.publish(heard);
        setReport(heard);
        if (data) next = READ_MS;
      } catch {
        // What was known last stays on the stage.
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
  }, [client, reports, wanted, working]);

  return { report, reports };
}
