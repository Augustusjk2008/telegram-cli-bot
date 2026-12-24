import { TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { OFFICIAL_PROVIDER, type AgentProviderChange, type AgentProviderOverview } from "../services/agentProviders";
import type { ChatTurnFailure, CliParamsPayload } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { describeAgentFailure, hasRecovered } from "../utils/agentFailureText";
import { AgentSignInDialog } from "./agents/AgentSignInDialog";
import { describeProviderProblems, linkOf, refuses } from "./agents/lineMap";
import { ProviderDialog } from "./agents/ProviderDialog";
import { isLegacyDefaultOption } from "./CustomOptionSelect";

/** What to change before the conversation goes on. */
export type ChatContinueChange = { provider?: string; model?: string };

type Props = {
  client: WebBotClient;
  failure: ChatTurnFailure;
  cliParams: CliParamsPayload | null;
  /** What the next turn would use. */
  selectedProvider: string;
  selectedModel: string;
  /** May change the service and the model of this chat. */
  canChoose: boolean;
  /** May sign the host's agents in and manage its services. */
  canManage: boolean;
  disabled: boolean;
  onContinue: (change: ChatContinueChange) => void;
  onServicesChanged: () => void;
};

const MAX_CHOICES = 3;
const POLL_MS = 1_500;

/** The ways on from a turn that failed because of its service: sign in, another key, another service. */
export function ChatFailureActions({
  client, failure, cliParams, selectedProvider, selectedModel, canChoose, canManage, disabled, onContinue, onServicesChanged,
}: Props) {
  /** Undefined until the host has answered, null when it could not. */
  const [overview, setOverview] = useState<AgentProviderOverview | null>();
  const [window, setWindow] = useState<"" | "sign-in" | "key" | "add">("");
  const [repaired, setRepaired] = useState(false);
  const [problem, setProblem] = useState("");

  const agent = cliParams ? overview?.agents.find((item) => item.cliTypes.includes(cliParams.cliType)) : undefined;
  // After a restart the host first has to ask the agent whether somebody is signed in.
  const asking = Boolean(agent?.account?.pending && !agent.account.status);
  useEffect(() => {
    if (!canManage || (overview !== undefined && !asking)) return undefined;
    let current = true;
    const load = () => client.getAgentProviders().then(
      (next) => { if (current) setOverview(next); },
      () => { if (current) setOverview(null); },
    );
    const timer = overview ? setTimeout(load, POLL_MS) : undefined;
    if (!overview) void load();
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [asking, canManage, client, overview]);

  const { kind } = failure;
  const failed = failure.provider || selectedProvider;
  const official = failed === OFFICIAL_PROVIDER;
  const services = cliParams?.providerOptions || [];
  const nameOf = (id: string) => services.find((item) => item.id === id)?.label || id;
  const moved = Boolean(selectedProvider) && selectedProvider !== failed;
  const ownLink = agent && linkOf(agent, failed);
  const service = ownLink && overview?.providers.find((item) => item.id === ownLink.provider);

  const otherModels = kind !== "model" || moved ? [] : (
    services.length
      ? (cliParams?.modelOptionsByProvider?.[failed] || []).map((model) => model.id)
      : cliParams?.schema.model?.enum || []
  ).filter((model) => model !== selectedModel && !isLegacyDefaultOption(model));
  // Whoever may see how the services are is not sent to one that does not work either.
  const known = !canManage || (overview !== undefined && !asking);
  const otherServices = services.filter((item) => (
    item.id !== failed && item.id !== selectedProvider && item.modelOptions?.length !== 0
    && !(agent && refuses(agent, item.id))
  ));
  const choices: Array<{ key: string; label: string; change: ChatContinueChange }> = !canChoose ? [] : otherModels.length
    ? otherModels.map((model) => ({ key: model, label: model, change: { model } }))
    : known ? otherServices.map((item) => ({ key: item.id, label: item.label, change: { provider: item.id } })) : [];
  const canGoOn = moved || kind === "busy" || hasRecovered(failure);
  const canAdd = known && !moved && !otherServices.length
    && (kind === "usage_limit" || kind === "balance" || kind === "auth")
    && Boolean(agent && overview?.presets.some((preset) => preset.agents.includes(agent.id)));

  function finish(change: AgentProviderChange) {
    setWindow("");
    setOverview(change);
    setProblem(describeProviderProblems(change));
    onServicesChanged();
  }

  const button = (label: string, onClick: () => void) => (
    <button key={label} type="button" className="orbit-btn orbit-btn--secondary orbit-btn--sm text-xs" disabled={disabled} onClick={onClick}>
      {label}
    </button>
  );
  return (
    <div className="agent-failure" role="group" aria-label="处理失败的回答">
      {repaired ? button("继续", () => onContinue({})) : (
        <>
          <span className="agent-failure-reason">
            <TriangleAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            {describeAgentFailure(kind, { official, resetsAt: failure.resetsAt })}
          </span>
          {canGoOn ? button(moved ? `用 ${nameOf(selectedProvider)} 继续` : "继续", () => onContinue({})) : null}
          {kind === "auth" && official && agent?.account ? button("重新登录", () => setWindow("sign-in")) : null}
          {kind === "auth" && service ? button("更换 Key", () => setWindow("key")) : null}
          {choices.slice(0, MAX_CHOICES).map((choice) => button(`改用 ${choice.label} 继续`, () => onContinue(choice.change)))}
          {canAdd ? button("添加供应商", () => setWindow("add")) : null}
        </>
      )}
      {problem ? <span role="alert" className="agent-failure-reason">{problem}</span> : null}
      {window === "sign-in" && agent?.account ? (
        <AgentSignInDialog
          client={client}
          agentId={agent.id}
          accountName={agent.account.name}
          onClose={(signedIn) => {
            setWindow("");
            if (signedIn) setRepaired(true);
          }}
        />
      ) : null}
      {window === "key" && overview && service ? (
        <ProviderDialog
          client={client}
          overview={overview}
          provider={service}
          onClose={() => setWindow("")}
          onSaved={(change) => {
            finish(change);
            setRepaired(true);
          }}
          onDeleted={finish}
        />
      ) : null}
      {window === "add" && overview ? (
        <ProviderDialog client={client} overview={overview} onClose={() => setWindow("")} onSaved={finish} />
      ) : null}
    </div>
  );
}
