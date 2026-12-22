import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { watchChatActivity } from "../services/watchChatActivity";
import type { BotSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { APP_NAME } from "../theme";
import { botDisplayName } from "../utils/botDisplayName";
import { applyFavicon, type FaviconStatus } from "../utils/favicon";
import { isBotBusy } from "./botActivity";

/** What the tab's page shows; `botAlias` is set while its title is a Bot's name. */
export type BrowserTabPage = { title: string; botAlias?: string };

/** Fallback for a lost "turn finished" hint; only runs while a Bot is running. */
const RUNNING_POLL_MS = 60_000;

/**
 * Title and icon of the browser tab. A finished answer is news and wins over agents still at work.
 * The page's own Bot comes first; for another one the page keeps its name, so that several open
 * tabs stay apart.
 */
export function describeBrowserTab(
  page: BrowserTabPage,
  running: BotSummary[],
  finished: BotSummary[],
): { status: FaviconStatus; title: string } {
  const [status, bots, word] = finished.length > 0
    ? ["done", finished, "已完成"] as const
    : ["running", running, "运行中"] as const;
  if (bots.length === 0) {
    return { status: "idle", title: `${page.title} - ${APP_NAME}` };
  }
  const own = bots.some((bot) => bot.alias === page.botAlias);
  const others = bots.length === 1 ? `${botDisplayName(bots[0])} ` : `${bots.length} 个智能体`;
  return {
    status,
    title: `${own ? `${word} · ${page.title}` : `${page.title} · ${others}${word}`} - ${APP_NAME}`,
  };
}

function isLookedAt() {
  return document.visibilityState !== "hidden" && document.hasFocus();
}

function answerTimes(bots: BotSummary[]) {
  return new Map(bots.map((bot) => [bot.alias, bot.lastAnswerTerminalAt || ""]));
}

type Props = {
  client: WebBotClient;
  page: BrowserTabPage;
  bots: BotSummary[];
  unreadBots: string[];
};

/**
 * Shows in the browser tab that an agent is running, or has finished since the page was last looked
 * at. It follows the Bots in a snapshot of its own: refreshing the app's list on every turn would
 * render the whole app and reset forms that are being edited.
 */
export function BrowserTabStatus({ client, page, bots, unreadBots }: Props) {
  const [snapshot, setSnapshot] = useState(bots);
  const [lookedAt, setLookedAt] = useState(isLookedAt);
  const [seen, setSeen] = useState<Map<string, string> | null>(null);

  useEffect(() => {
    const update = () => setLookedAt(isLookedAt());
    window.addEventListener("focus", update);
    window.addEventListener("blur", update);
    document.addEventListener("visibilitychange", update);
    return () => {
      window.removeEventListener("focus", update);
      window.removeEventListener("blur", update);
      document.removeEventListener("visibilitychange", update);
    };
  }, []);

  const refresh = useCallback(
    () => client.listBots().then(setSnapshot, () => undefined), // A failed read keeps the last snapshot.
    [client],
  );
  useEffect(
    // The app's own list may be an edited copy of an old reading, so a change of it only says that
    // there is something new to read.
    () => watchChatActivity(client, refresh, { whileHidden: true, pollMs: 0 }),
    [bots, client, refresh],
  );

  const running = useMemo(() => snapshot.filter((bot) => bot.canOperate !== false && isBotBusy(bot)), [snapshot]);
  const isRunning = running.length > 0;
  useEffect(() => {
    if (!isRunning) return;
    const timer = window.setInterval(() => void refresh(), RUNNING_POLL_MS);
    return () => window.clearInterval(timer);
  }, [isRunning, refresh]);

  useEffect(() => {
    // Answers that arrive while the page is looked at, or were there before, are not news.
    setSeen((previous) => lookedAt || !previous?.size ? answerTimes(snapshot) : previous);
  }, [lookedAt, snapshot]);
  const unreadRef = useRef(unreadBots);
  useEffect(() => {
    // Neither are answers that were read in another tab or on another device: their Bot loses its
    // unread marker. The markers cannot say what has finished, though. A scheduled task or the
    // follow-up of a cluster run gets none until the app's list is refreshed.
    const read = unreadRef.current.filter((alias) => !unreadBots.includes(alias));
    unreadRef.current = unreadBots;
    if (read.length > 0) {
      setSeen((previous) => new Map([
        ...(previous ?? []),
        ...answerTimes(snapshot.filter((bot) => read.includes(bot.alias))),
      ]));
    }
  }, [snapshot, unreadBots]);

  const finished = lookedAt || !seen ? [] : snapshot.filter((bot) => {
    const before = seen.get(bot.alias);
    return before !== undefined && Date.parse(bot.lastAnswerTerminalAt || "") > (Date.parse(before) || 0);
  });
  const { status, title } = describeBrowserTab(page, running, finished);

  useEffect(() => {
    document.title = title;
  }, [title]);
  useEffect(() => {
    applyFavicon(status);
  }, [status]);
  useEffect(() => () => applyFavicon("idle"), []);

  return null;
}
