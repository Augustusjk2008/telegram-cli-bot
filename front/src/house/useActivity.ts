import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { getBusyActivity, isBotBusy } from "../app/botActivity";
import { WebApiClientError, type BotSummary } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { Feed } from "../utils/feed";
import { pollActivity } from "../utils/pollActivity";
import { offsetOf, type Report } from "./activity";
import { setHostClock, setSilence } from "./time";

const SECOND = 1_000;
/** A host that has been asked in vain for so many seconds is gone. */
const SILENT = 20;
/** After a request that has failed it is asked again. */
const AGAIN_MS = 5_000;
/** So many questions may hang at once; a browser has only a few connections to a host, and others need them, too. */
const HANGING = 3;
/** An answer that is on its way for longer makes the clock of the host look a little late. If it is so far away, it has been set anew. */
const SET_ANEW = 30_000;

/** What the host answers when it does not do what it is asked; whoever stands between it and the page gives no status. */
const statusOf = (reason: unknown) => reason instanceof WebApiClientError ? reason.status : undefined;

/**
 * Counts for how long there has been no answer, whether the questions fail or hang. Only time in which
 * somebody asks counts: not that in which nobody looks at the page, or in which the computer sleeps.
 */
export class Patience {
  /** The moment of the last answer, once there has been none for too long, and 0 until then. */
  readonly silent = new Feed(0);
  /** Since when it only answers that somebody has to sign in, and 0 while it lets this session in. */
  readonly expired = new Feed(0);
  private heard = Date.now();
  private waited = 0;
  private open = 0;
  private timer = 0;

  constructor(private readonly most = SILENT) {}

  readonly begin = () => { this.timer ||= window.setInterval(this.wait, SECOND); };
  readonly hear = (status?: number) => {
    window.clearInterval(this.timer);
    this.timer = this.waited = 0;
    this.heard = Date.now();
    this.expired.publish(status === 401 ? this.expired.read() || this.heard : 0);
    this.silent.publish(0);
  };
  private readonly wait = () => {
    this.waited = document.visibilityState === "hidden" ? 0 : this.waited + 1;
    if (this.waited === this.most) this.silent.publish(this.heard);
  };

  /** Asks a question; a refusal is an answer, too. One that hangs is given up, so that another can be asked; if its answer still comes, that counts. */
  async ask<T>(question: () => Promise<T>): Promise<T> {
    this.begin();
    this.open += 1;
    let timer = 0;
    const answer = question().then(
      (value) => { this.hear(); return value; },
      (reason) => {
        const status = statusOf(reason);
        if (status) this.hear(status);
        throw reason;
      },
    ).finally(() => { this.open -= 1; });
    const given = new Promise<never>((_, giveUp) => {
      timer = window.setTimeout(() => { if (this.open < HANGING) giveUp(new Error("主机没有回应")); }, SILENT * SECOND);
    });
    try {
      return await Promise.race([answer, given]);
    } finally {
      window.clearTimeout(timer);
    }
  }
}

/**
 * What everybody is doing: asked for once, because a report also shows the clock of the host, and then
 * as long as somebody works. Otherwise the list of agents is the only thing that `host` is asked for.
 * `silent` is the moment of its last answer before it fell silent, and 0 while it answers.
 */
export function useActivity(client: WebBotClient, bots: readonly BotSummary[], host: Patience) {
  const [reports] = useState(() => new Feed<Report>({ data: null, at: 0 }));
  const [report, setReport] = useState(reports.read);
  // A turn that begins or ends is asked about at once.
  const working = useMemo(
    () => JSON.stringify(bots.filter(isBotBusy).map((bot) => [bot.alias, ...getBusyActivity(bot).chats.map(({ id }) => id)])),
    [bots],
  );
  // The child agents that have just finished are still on their way out.
  const lingering = Boolean(report.data?.items.length);
  const wanted = working !== "[]" || lingering || !report.at;
  const [attempt, setAttempt] = useState(0);
  const silent = useSyncExternalStore(host.silent.subscribe, host.silent.read);
  const expired = useSyncExternalStore(host.expired.subscribe, host.expired.read);
  /** From the clock of the host to this one, by the answer that has been quickest: with slow ones all clocks would go back. */
  const offset = useRef(Infinity);
  // The list of agents is asked for every quarter of a minute: by then a host that is gone has fallen silent.
  const [steps] = useState(() => new Patience(2 * SILENT));
  const lost = useSyncExternalStore(steps.silent.subscribe, steps.silent.read);

  useEffect(() => {
    if (!wanted) return;
    let ended = false;
    let timer = 0;
    const getActivity = client.getActivity && (async () => {
      steps.begin();
      try {
        const data = await host.ask(() => client.getActivity!());
        steps.hear();
        return data;
      } catch (reason) {
        if (!ended) timer = window.setTimeout(() => setAttempt((times) => times + 1), AGAIN_MS);
        throw reason;
      }
    });
    const end = pollActivity({ getActivity }, (data) => {
      const now = Date.now();
      const own = offsetOf({ data, at: now });
      if (data && (own < offset.current || own - offset.current > SET_ANEW)) offset.current = own;
      const given = { data, at: data ? now - own + offset.current : now };
      setHostClock(offsetOf(given));
      reports.publish(given);
      setReport(given);
    });
    return () => {
      ended = true;
      window.clearTimeout(timer);
      end();
    };
  }, [attempt, client, host, reports, steps, wanted, working]);
  useEffect(() => wanted ? () => steps.hear() : undefined, [steps, wanted]);

  // The host answers, but not when it is asked about the work: then nobody knows how that goes on. While it is
  // silent, or lets nobody in, the page keeps what was known last, and afterwards it waits for a report anew.
  const since = silent || expired;
  useEffect(() => {
    if (!lost || host.silent.read() || host.expired.read()) return;
    const given = { data: null, at: Date.now() };
    reports.publish(given);
    setReport(given);
  }, [host, lost, reports]);
  useEffect(() => since ? () => steps.hear() : undefined, [since, steps]);

  // Before the page is written, so that all of its clocks stop in the same picture.
  useLayoutEffect(() => {
    setSilence(since, !silent && expired > 0);
  }, [expired, silent, since]);
  useLayoutEffect(() => () => setSilence(0), []);

  return { report, reports, silent };
}
