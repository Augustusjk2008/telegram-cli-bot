import { useCallback, useEffect, useRef, useState } from "react";
import type { AgentProviderOverview } from "../../services/agentProviders";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";

const LIVELY_POLL_MS = 1_500;
const QUIET_POLL_MS = 20_000;

/** Whether something on the page is about to change by itself. */
function isLively(overview: AgentProviderOverview): boolean {
  return overview.agents.some((agent) => (
    agent.account?.pending || agent.account?.signIn?.state === "waiting" || agent.links.some((link) => link.testing)
    || (agent.install && agent.install.state !== "failed")
  ));
}

/** The services and accounts of the host, kept current while they are on screen. */
export function useAgentProviders(client: WebBotClient, refreshKey = 0) {
  const [overview, setOverview] = useState<AgentProviderOverview | null>(null);
  const [error, setError] = useState("");
  // Counts the changes: an answer to a question asked before the latest one is out of date.
  const changes = useRef(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const load = useCallback(async (fresh = false) => {
    const asked = changes.current;
    try {
      const next = await client.getAgentProviders(fresh);
      if (!mounted.current || asked !== changes.current) return;
      setOverview(next);
      setError("");
    } catch (err) {
      if (mounted.current) setError(getErrorMessage(err, "加载供应商失败"));
    }
  }, [client]);

  /** Sends a change and shows what the host made of it; failures are the caller's to report. */
  const change = useCallback(async <T extends AgentProviderOverview>(send: () => Promise<T>): Promise<T> => {
    changes.current += 1;
    const own = changes.current;
    const next = await send();
    if (mounted.current && own === changes.current) setOverview(next);
    return next;
  }, []);

  useEffect(() => { void load(true); }, [load, refreshKey]);

  const lively = overview !== null && isLively(overview);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!document.hidden) void load();
    }, lively ? LIVELY_POLL_MS : QUIET_POLL_MS);
    return () => window.clearInterval(timer);
  }, [lively, load]);

  return { overview, error, change };
}
