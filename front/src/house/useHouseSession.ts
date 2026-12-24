import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  chatUnreadStoragePrefix, markStoredChatRead, markStoredChatUnread, reconcileStoredChatUnread, recordStoredChatCompletion,
  type ChatUnreadState,
} from "../app/chatUnreadState";
import { useChatReadSync } from "../app/useChatReadSync";
import type { BotSummary, SessionState } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { watchChatActivity } from "../services/watchChatActivity";
import { isGuest } from "../utils/capabilities";

type Connection = { client: WebBotClient; session: SessionState };

function visibleBots(bots: BotSummary[]) {
  return bots.filter((bot) => bot.isMain || bot.alias === "main" || bot.archived !== true);
}

/** Signs in with the session of the classic interface and follows the account's agents. */
export function useHouseSession(createClient: () => WebBotClient) {
  const [connection, setConnection] = useState<Connection | null>(null);
  const [restoring, setRestoring] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [bots, setBots] = useState<BotSummary[] | null>(null);
  const [botsError, setBotsError] = useState("");
  const [unread, setUnread] = useState<readonly string[]>([]);
  const client = connection?.client ?? null;
  const session = connection?.session ?? null;
  const accountKey = (session?.accountId || session?.username || "").trim();
  /** For what the page asks before anybody has signed in. */
  const [idleClient] = useState(createClient);

  useEffect(() => {
    let active = true;
    const next = createClient();
    next.restoreSession("").then(
      (restored) => { if (active) setConnection({ client: next, session: restored }); },
      () => undefined,
    ).finally(() => { if (active) setRestoring(false); });
    return () => { active = false; };
  }, [createClient]);

  const connect = useCallback(async (signIn: (client: WebBotClient) => Promise<SessionState>) => {
    const next = createClient();
    setBusy(true);
    setError("");
    try {
      setConnection({ client: next, session: await signIn(next) });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "登录失败");
    } finally {
      setBusy(false);
    }
  }, [createClient]);

  const logout = useCallback(() => {
    void client?.logout().catch(() => undefined);
    setConnection(null);
    setBots(null);
    setUnread([]);
  }, [client]);

  const refreshBots = useCallback(async () => {
    if (!client) return;
    try {
      const next = visibleBots(await client.listBots());
      // An unchanged list stays the same object: a new one makes the browser tab read the Bots again.
      setBots((current) => JSON.stringify(current) === JSON.stringify(next) ? current : next);
      setBotsError("");
    } catch (reason) {
      setBotsError(reason instanceof Error ? reason.message : "读取智能体失败");
    }
  }, [client]);

  useEffect(() => {
    if (!client) return;
    return watchChatActivity(client, refreshBots);
  }, [client, refreshBots]);

  const applyUnread = useCallback((state: ChatUnreadState) => {
    setUnread((current) => current.length === state.unreadBots.length && current.every((alias, index) => alias === state.unreadBots[index])
      ? current
      : state.unreadBots);
  }, []);
  const readSync = useChatReadSync({
    client: client ?? idleClient,
    accountKey,
    enabled: Boolean(session),
    serverSupported: !isGuest(session),
    onState: applyUnread,
  });
  const { flush, mode } = readSync;

  /** The agent on screen; its answers count as read while the page is looked at. */
  const openAlias = useRef("");
  const reconcile = useCallback(() => {
    if (!accountKey || !bots || mode === "pending") return;
    applyUnread(reconcileStoredChatUnread(
      accountKey,
      bots,
      document.visibilityState !== "hidden" ? openAlias.current : null,
      { initialize: mode !== "offline" },
    ));
    void flush().catch(() => undefined);
  }, [accountKey, applyUnread, bots, flush, mode]);

  useEffect(() => {
    reconcile();
    const onStorage = (event: StorageEvent) => {
      if (event.key === null || event.key.startsWith(chatUnreadStoragePrefix(accountKey))) reconcile();
    };
    window.addEventListener("storage", onStorage);
    document.addEventListener("visibilitychange", reconcile);
    return () => {
      window.removeEventListener("storage", onStorage);
      document.removeEventListener("visibilitychange", reconcile);
    };
  }, [accountKey, reconcile]);

  const recordCompletion = useCallback((alias: string, completedAt = "", isUnread = true) => {
    if (!accountKey) return;
    if (completedAt) applyUnread(recordStoredChatCompletion(accountKey, alias, completedAt, isUnread));
    else applyUnread(isUnread ? markStoredChatUnread(accountKey, alias) : markStoredChatRead(accountKey, alias));
    if (!isUnread) void flush().catch(() => undefined);
  }, [accountKey, applyUnread, flush]);

  /** Tells the hook which agent is open and marks its answers as read. */
  const enterRoom = useCallback((alias: string) => {
    openAlias.current = alias;
    if (alias) recordCompletion(alias, "", false);
  }, [recordCompletion]);

  return useMemo(() => ({
    client, idleClient, session, accountKey, restoring, busy, error, bots, botsError, unread,
    login: (input: { username: string; password: string }) => connect((next) => next.login(input)),
    loginGuest: () => connect((next) => next.loginGuest()),
    logout, refreshBots, recordCompletion, enterRoom,
    applyRemoteReads: readSync.applyRemoteReads,
  }), [
    accountKey, bots, botsError, busy, client, connect, enterRoom, error, idleClient, logout, readSync.applyRemoteReads,
    recordCompletion, refreshBots, restoring, session, unread,
  ]);
}

export type HouseSession = ReturnType<typeof useHouseSession>;
