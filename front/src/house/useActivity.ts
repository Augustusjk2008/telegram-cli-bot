import { useEffect, useMemo, useState } from "react";
import { getBusyActivity, isBotBusy } from "../app/botActivity";
import type { BotSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { Feed } from "../utils/feed";
import { pollActivity } from "../utils/pollActivity";
import type { Report } from "./activity";

/** What everybody is doing, asked for as long as somebody works. */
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
    if (!wanted) return;
    return pollActivity(client, (data) => {
      const heard = { data, at: Date.now() };
      reports.publish(heard);
      setReport(heard);
    });
  }, [client, reports, wanted, working]);

  return { report, reports };
}
