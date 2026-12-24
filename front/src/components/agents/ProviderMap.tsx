import { clsx } from "clsx";
import { Plus } from "lucide-react";
import { useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { AgentConnection, AgentProviderOverview } from "../../services/agentProviders";
import { AgentTrack } from "./AgentTrack";
import {
  accountPlan,
  accountSource,
  assignLanes,
  installProgress,
  isUsed,
  linePath,
  LINE_COLORS,
  mapAgents,
  mapSources,
  providerSource,
  type LineEnds,
  type LinkTone,
  type MapStop,
} from "./lineMap";

type Line = LineEnds & { key: string; tone: LinkTone; chosen: boolean };
type Drawing = { width: number; height: number; left: number; right: number; lines: Line[] };

type Props = {
  overview: AgentProviderOverview;
  /** The choice being saved, as `agent/provider`; its row already shows the new state. */
  saving: string;
  /** The agent whose install is being taken away again. */
  cancelling: string;
  onInstall: (agentId: string) => void;
  onCancelInstall: (agentId: string) => void;
  onChoose: (agentId: string, provider: string) => void;
  /** Lets an agent without a service use one of the saved ones. */
  onLink: (agentId: string, provider: string) => void;
  onSignIn: (agentId: string) => void;
  onTest: (providerId: string) => void;
  onEdit: (providerId: string) => void;
  onAdd: (preset: string) => void;
};

const LANE_GAP = 13;
const CORNER = 11;
/** Room for the break between a line and its stop. */
const BREAK_FROM = 30;
const BREAK_TO = 13;

const lineColor = (color: number | null): CSSProperties => ({
  "--line": color === null ? "var(--line-official)" : `var(--line-${color === LINE_COLORS ? "rest" : color})`,
} as CSSProperties);

/** Reads where the rows ended up; the lines are drawn between them. */
function measure(root: HTMLElement, wanted: Array<{ stop: MapStop; key: string }>): Drawing | null {
  const box = root.getBoundingClientRect();
  const middle = (element: Element) => {
    const rect = element.getBoundingClientRect();
    return Math.round((rect.top + rect.height / 2 - box.top) * 2) / 2;
  };
  const sources = new Map([...root.querySelectorAll<HTMLElement>("[data-source]")].map((item) => [item.dataset.source, item]));
  const stops = new Map([...root.querySelectorAll<HTMLElement>("[data-stop]")].map((item) => [item.dataset.stop, item]));
  const [start, end] = [root.querySelector("[data-source]"), root.querySelector("[data-stop]")];
  if (!start || !end) return null;
  const mark = start.getBoundingClientRect();
  const left = mark.left + mark.width / 2 - box.left;
  const right = end.getBoundingClientRect().left - box.left;
  // One column, as on a phone: the rows carry the colours, and there is nothing to connect.
  if (right - left < 40) return null;
  const lines = wanted.flatMap(({ stop, key }) => {
    const [source, target] = [sources.get(stop.source), stops.get(key)];
    return source && target
      ? [{ key, source: stop.source, from: middle(source), to: middle(target), tone: stop.state.tone, chosen: stop.chosen }]
      : [];
  });
  return { width: box.width, height: box.height, left, right, lines };
}

function Lines({ drawing, colors, active }: { drawing: Drawing; colors: Map<string, number | null>; active: string }) {
  const { left, right, lines } = drawing;
  const lanes = assignLanes(lines);
  // The lanes keep clear of the source marks and of the breaks in front of the stops.
  const [from, to] = [left + CORNER + 8, right - BREAK_FROM - CORNER];
  const gap = Math.min(LANE_GAP, (to - from) / Math.max(1, lanes.length - 1));
  const first = (from + to - (lanes.length - 1) * gap) / 2;
  const laneOf = new Map(lanes.map((source, index) => [source, first + index * gap]));
  // Each source is drawn as a whole, so its branches join while other lines pass under or over it.
  const sources = [...new Set([...lanes, ...lines.map((line) => line.source)])];
  return (
    <svg className="agent-map-lines" width={drawing.width} height={drawing.height} aria-hidden="true">
      {sources.map((source) => {
        const own = lines.filter((line) => line.source === source)
          // The line in use lies on top of the thinner ones of the same service.
          .sort((one, other) => Number(one.chosen) - Number(other.chosen))
          .map((line) => ({
            ...line,
            path: linePath(line, laneOf.get(source) ?? right, left, line.tone === "broken" ? right - BREAK_FROM : right, CORNER),
          }));
        return (
          <g key={source} style={lineColor(colors.get(source) ?? null)} data-dim={(active && active !== source) || undefined}>
            {own.map((line) => <path key={line.key} className="agent-line-casing" d={line.path} data-chosen={line.chosen || undefined} />)}
            {own.map((line) => (
              // Choosing something else is a new line, which runs out of its source once.
              <g key={`${line.key}:${line.chosen}`} data-tone={line.tone} data-chosen={line.chosen || undefined}>
                <path className="agent-line" d={line.path} pathLength={1} />
                {line.tone === "busy" ? <path className="agent-line-train" d={line.path} pathLength={100} /> : null}
                {line.tone === "broken" ? (
                  <>
                    <path className="agent-line" d={`M${right - BREAK_TO} ${line.to}H${right}`} pathLength={1} />
                    <path className="agent-line-break" d={`M${right - BREAK_FROM + 5} ${line.to - 3.5}l7 7m0 -7l-7 7`} />
                  </>
                ) : null}
              </g>
            ))}
          </g>
        );
      })}
    </svg>
  );
}

function SourceRow({ source, color, name, facts, trouble, used, onActive, children }: {
  source: string;
  color: number | null;
  name: string;
  facts: string[];
  trouble?: boolean;
  used: boolean;
  onActive: (source: string) => void;
  children: ReactNode;
}) {
  return (
    <li
      className="agent-source"
      data-used={used || undefined}
      style={lineColor(color)}
      onPointerEnter={() => onActive(source)}
      onPointerLeave={() => onActive("")}
    >
      <span className="agent-source-name">{name}</span>
      <span className={clsx("agent-source-facts", trouble && "agent-trouble")}>
        {facts.filter(Boolean).map((fact) => <span key={fact}>{fact}</span>)}
      </span>
      <span className="agent-source-actions">{children}</span>
      <i className="agent-mark" data-source={source} aria-hidden="true" />
    </li>
  );
}

/** An agent the host does not have: a planned stop, and the line to it while it is being installed. */
function MissingAgent({ agent, cancelling, onInstall, onCancel }: {
  agent: AgentConnection;
  cancelling: boolean;
  onInstall: () => void;
  onCancel: () => void;
}) {
  const { install } = agent;
  const failed = install?.state === "failed";
  const progress = cancelling && !failed ? { text: "正在取消", share: null }
    : install ? installProgress(install) : { text: "未安装", share: 0 };
  const working = Boolean(install) && !failed;
  const reason = install?.message || agent.problem;
  return (
    <section className="agent-planned" data-tone={failed ? "broken" : undefined} aria-labelledby={`agent-${agent.id}`}>
      <svg className="agent-planned-mark" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="7.5" /></svg>
      <h3 id={`agent-${agent.id}`}>{agent.name}</h3>
      <span className="agent-stop-state">{progress.text}</span>
      {agent.sources?.length && (working || !agent.problem) ? (
        <button
          type="button"
          className={clsx("orbit-btn orbit-btn--sm", working ? "orbit-btn--ghost" : "orbit-btn--secondary")}
          aria-label={working ? `取消安装 ${agent.name}` : failed ? `重新安装 ${agent.name}` : `安装 ${agent.name}`}
          disabled={cancelling}
          onClick={working ? onCancel : onInstall}
        >
          {working ? "取消" : failed ? "重试" : "安装"}
        </button>
      ) : null}
      {working ? <AgentTrack share={progress.share} label={`安装 ${agent.name}`} /> : null}
      {reason ? <p className="agent-planned-reason">{reason}</p> : null}
    </section>
  );
}

/** The page's one picture: services on the left, agents on the right, and a line for everything in use. */
export function ProviderMap({
  overview, saving, cancelling, onInstall, onCancelInstall, onChoose, onLink, onSignIn, onTest, onEdit, onAdd,
}: Props) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const [active, setActive] = useState("");
  const agents = useMemo(() => mapAgents(overview).map((agent) => ({
    ...agent,
    stops: saving.startsWith(`${agent.id}/`)
      ? agent.stops.map((stop) => ({ ...stop, chosen: stop.key === saving }))
      : agent.stops,
  })), [overview, saving]);
  const { accounts, providers } = useMemo(() => mapSources(overview), [overview]);
  const colors = useMemo(
    () => new Map([...accounts, ...providers].map((source) => [source.key, source.color])),
    [accounts, providers],
  );
  const used = useMemo(
    () => agents.flatMap((agent) => agent.stops).filter(isUsed).map((stop) => ({ stop, key: stop.key })),
    [agents],
  );
  const usedSources = new Set(used.map(({ stop }) => stop.source));
  const missing = overview.agents.filter((agent) => !agent.installed);

  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root) return undefined;
    const draw = () => {
      const next = measure(root, used);
      setDrawing((current) => (JSON.stringify(current) === JSON.stringify(next) ? current : next));
    };
    draw();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(draw);
    observer.observe(root);
    return () => observer.disconnect();
  }, [used, overview]);

  return (
    <div className="agent-map" ref={rootRef}>
      {drawing ? <Lines drawing={drawing} colors={colors} active={active} /> : null}
      <div className="agent-sources">
        {accounts.length ? (
          <section aria-labelledby="agent-accounts">
            <h3 id="agent-accounts" className="agent-caption">官方账号</h3>
            <ul>
              {overview.agents.map((agent) => {
                const { account } = agent;
                if (!agent.installed || !account) return null;
                const signedOut = account.status?.state === "signed_out" || account.health?.state === "auth";
                return (
                  <SourceRow
                    key={agent.id}
                    source={accountSource(agent.id)}
                    color={null}
                    name={account.name}
                    facts={[accountPlan(account)]}
                    used={usedSources.has(accountSource(agent.id))}
                    onActive={setActive}
                  >
                    <button
                      type="button"
                      className={clsx("orbit-btn orbit-btn--sm", signedOut ? "orbit-btn--secondary" : "orbit-btn--ghost")}
                      aria-label={`${signedOut ? "登录" : "更换"} ${account.name}`}
                      onClick={() => onSignIn(agent.id)}
                    >
                      {signedOut ? "登录" : "更换"}
                    </button>
                  </SourceRow>
                );
              })}
            </ul>
          </section>
        ) : null}
        <section aria-labelledby="agent-providers">
          <div className="agent-caption-row">
            <h3 id="agent-providers" className="agent-caption">供应商</h3>
            {providers.length ? (
              <button type="button" className="orbit-btn orbit-btn--secondary orbit-btn--sm" onClick={() => onAdd("")}>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                添加
              </button>
            ) : null}
          </div>
          {providers.length ? (
            <ul>
              {overview.providers.map((provider, index) => {
                const source = providers[index];
                const linked = overview.agents.some((agent) => agent.links.some((link) => link.provider === provider.id));
                return (
                  <SourceRow
                    key={provider.id}
                    source={providerSource(provider.id)}
                    color={source.color}
                    name={provider.name}
                    facts={[provider.host, provider.keyHint ? `··${provider.keyHint}` : "", `${provider.models.length} 个模型`]}
                    used={usedSources.has(source.key)}
                    onActive={setActive}
                  >
                    <button
                      type="button"
                      className="orbit-btn orbit-btn--ghost orbit-btn--sm"
                      aria-label={`测试 ${provider.name}`}
                      disabled={!linked}
                      onClick={() => onTest(provider.id)}
                    >
                      测试
                    </button>
                    <button
                      type="button"
                      className="orbit-btn orbit-btn--ghost orbit-btn--sm"
                      aria-label={`编辑 ${provider.name}`}
                      onClick={() => onEdit(provider.id)}
                    >
                      编辑
                    </button>
                  </SourceRow>
                );
              })}
            </ul>
          ) : (
            <div className="agent-presets">
              {[...overview.presets, { id: "custom", name: "自定义地址" }].map((preset) => (
                <button key={preset.id} type="button" className="agent-preset" onClick={() => onAdd(preset.id)}>
                  {preset.name}
                </button>
              ))}
            </div>
          )}
        </section>
      </div>
      <div className="agent-targets">
        {agents.map((agent) => (
          <section key={agent.id} className="agent-target" aria-labelledby={`agent-${agent.id}`}>
            <h3 id={`agent-${agent.id}`}>{agent.name}</h3>
            {agent.problem ? <p className="agent-problem" role="alert">{agent.problem}</p> : null}
            {agent.stops.length ? (
              <div role="radiogroup" aria-labelledby={`agent-${agent.id}`}>
                {agent.stops.map((stop) => (
                  <label
                    key={stop.key}
                    className="agent-stop"
                    data-tone={stop.state.tone}
                    data-related={(active && active === stop.source) || undefined}
                    style={lineColor(stop.source ? colors.get(stop.source) ?? null : null)}
                  >
                    <input
                      type="radio"
                      name={`agent-default-${agent.id}`}
                      data-stop={stop.key}
                      checked={stop.chosen}
                      disabled={Boolean(saving)}
                      onChange={() => onChoose(agent.id, stop.provider)}
                    />
                    <span className="agent-stop-name">{stop.label}</span>
                    <span className="agent-stop-model">{stop.model}</span>
                    <span className="agent-stop-state">{stop.state.text}</span>
                    <span className="agent-stop-bots">{stop.bots ? `${stop.bots} 个 Bot` : ""}</span>
                    {stop.state.detail ? <span className="agent-stop-detail" title={stop.state.detail}>{stop.state.detail}</span> : null}
                  </label>
                ))}
              </div>
            ) : <p className="agent-empty">未接入供应商</p>}
            {agent.offers.length ? (
              <div className="agent-offers">
                {agent.offers.map((offer) => (
                  <button
                    key={offer.id}
                    type="button"
                    className="orbit-btn orbit-btn--secondary orbit-btn--sm"
                    aria-label={`${agent.name} 接入 ${offer.name}`}
                    disabled={Boolean(saving)}
                    onClick={() => onLink(agent.id, offer.id)}
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    {offer.name}
                  </button>
                ))}
              </div>
            ) : null}
          </section>
        ))}
        {missing.map((agent) => (
          <MissingAgent
            key={agent.id}
            agent={agent}
            cancelling={cancelling === agent.id}
            onInstall={() => onInstall(agent.id)}
            onCancel={() => onCancelInstall(agent.id)}
          />
        ))}
      </div>
    </div>
  );
}
