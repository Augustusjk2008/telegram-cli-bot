import { useCallback, useEffect, useRef, useState } from "react";
import { WebApiClientError } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import {
  applyServerChatReads,
  isStoredChatUnreadInitialized,
  mergeChatReads,
  storedChatReadsAheadOf,
  type ChatUnreadState,
} from "./chatUnreadState";

/**
 * - `pending`: the host's read state is still loading, so no Bot is reported unread yet.
 * - `server`: the host keeps the account's read watermarks; this browser mirrors them.
 * - `local`: the host has no read state for this session (guests, older hosts).
 * - `offline`: loading failed; local watermarks are shown and loading is retried.
 */
export type ChatReadSyncMode = "pending" | "server" | "local" | "offline";

const OFFLINE_RETRY_MS = 30_000;

type Options = {
  client: WebBotClient;
  accountKey: string;
  enabled: boolean;
  /** False for sessions whose read state stays in the browser, such as guests. */
  serverSupported: boolean;
  onState: (state: ChatUnreadState) => void;
};

function unsupportedStatus(error: unknown) {
  const status = error instanceof WebApiClientError ? error.status : undefined;
  return status === 403 || status === 404 || status === 405;
}

/**
 * Keeps the browser's Bot read watermarks in step with the account's copy on the host,
 * so reading a Bot on one device clears its unread marker on the others.
 */
export function useChatReadSync({ client, accountKey, enabled, serverSupported, onState }: Options) {
  const canUseServer = enabled
    && serverSupported
    && Boolean(accountKey)
    && typeof client.getChatReadState === "function"
    && typeof client.markChatRead === "function";
  // The mode belongs to one client and account; until it is loaded for them it reads as pending,
  // so a new browser never settles its own read view before the host's state arrives.
  const [loaded, setLoaded] = useState<{ client: WebBotClient; accountKey: string; mode: ChatReadSyncMode } | null>(null);
  const mode: ChatReadSyncMode = !canUseServer
    ? "local"
    : loaded && loaded.client === client && loaded.accountKey === accountKey
      ? loaded.mode
      : "pending";
  const modeRef = useRef<ChatReadSyncMode>("pending");
  const generationRef = useRef(0);
  const knownRef = useRef<Record<string, string>>({});
  const initializeServerRef = useRef(false);
  const queueRef = useRef<Promise<void>>(Promise.resolve());
  const onStateRef = useRef(onState);
  onStateRef.current = onState;

  const changeMode = useCallback((next: ChatReadSyncMode) => {
    modeRef.current = next;
    setLoaded({ client, accountKey, mode: next });
  }, [accountKey, client]);

  const pushOnce = useCallback(async (generation: number) => {
    if (generation !== generationRef.current || modeRef.current !== "server" || !client.markChatRead) {
      return;
    }
    // A browser that has not settled its own view yet must not mark anything read on the host.
    if (!isStoredChatUnreadInitialized(accountKey)) {
      return;
    }
    const ahead = storedChatReadsAheadOf(accountKey, knownRef.current);
    if (Object.keys(ahead).length === 0 && !initializeServerRef.current) {
      return;
    }
    const result = await client.markChatRead(ahead);
    if (generation !== generationRef.current) {
      return;
    }
    initializeServerRef.current = false;
    knownRef.current = mergeChatReads(knownRef.current, result.reads);
    onStateRef.current(applyServerChatReads(accountKey, result.reads));
  }, [accountKey, client]);

  /** Uploads newer local read watermarks; rejects when the host could not store them. */
  const flush = useCallback(() => {
    const generation = generationRef.current;
    const run = queueRef.current.then(() => pushOnce(generation));
    queueRef.current = run.catch(() => undefined);
    return run;
  }, [pushOnce]);

  const load = useCallback(async (generation: number) => {
    if (!client.getChatReadState) {
      return;
    }
    try {
      const remote = await client.getChatReadState();
      if (generation !== generationRef.current) {
        return;
      }
      knownRef.current = mergeChatReads(knownRef.current, remote.reads);
      if (remote.initialized) {
        onStateRef.current(applyServerChatReads(accountKey, remote.reads));
      } else {
        // The first browser to sync this account seeds the host with its own view.
        initializeServerRef.current = true;
      }
      changeMode("server");
      void flush().catch(() => undefined);
    } catch (error) {
      if (generation !== generationRef.current || modeRef.current === "server") {
        return;
      }
      changeMode(unsupportedStatus(error) ? "local" : "offline");
    }
  }, [accountKey, changeMode, client, flush]);

  useEffect(() => {
    generationRef.current += 1;
    knownRef.current = {};
    initializeServerRef.current = false;
    queueRef.current = Promise.resolve();
    if (!canUseServer) {
      modeRef.current = "local";
      return;
    }
    modeRef.current = "pending";
    void load(generationRef.current);
  }, [canUseServer, changeMode, load]);

  useEffect(() => {
    if (mode !== "server" && mode !== "offline") {
      return;
    }
    const reload = () => {
      if (document.visibilityState !== "hidden") {
        void load(generationRef.current);
      }
    };
    document.addEventListener("visibilitychange", reload);
    const retry = mode === "offline" ? window.setInterval(reload, OFFLINE_RETRY_MS) : null;
    return () => {
      document.removeEventListener("visibilitychange", reload);
      if (retry !== null) {
        window.clearInterval(retry);
      }
    };
  }, [load, mode]);

  /** Applies reads that another page or device of this account reported through the host. */
  const applyRemoteReads = useCallback((reads: Record<string, string>) => {
    if (modeRef.current !== "server" || !accountKey) {
      return;
    }
    knownRef.current = mergeChatReads(knownRef.current, reads);
    onStateRef.current(applyServerChatReads(accountKey, reads, { clearPending: true }));
  }, [accountKey]);

  return { mode, flush, applyRemoteReads };
}
