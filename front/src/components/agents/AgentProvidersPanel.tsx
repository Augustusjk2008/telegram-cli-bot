import { LoaderCircle, TriangleAlert } from "lucide-react";
import { useState } from "react";
import type { AgentProviderChange, AgentProviderOverview } from "../../services/agentProviders";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { AgentInstallDialog } from "./AgentInstallDialog";
import { AgentSignInDialog } from "./AgentSignInDialog";
import { describeProviderProblems } from "./lineMap";
import { ProviderDialog } from "./ProviderDialog";
import { ProviderMap } from "./ProviderMap";
import { useAgentProviders } from "./useAgentProviders";
import "./agents.css";

type Window =
  | { kind: "add"; preset: string }
  | { kind: "edit"; provider: string }
  | { kind: "sign-in"; agent: string }
  | { kind: "install"; agent: string };

type Props = {
  client: WebBotClient;
  /** Counts up when the page's refresh button is pressed. */
  refreshKey: number;
};

/** Which account or service each agent of this host uses, and everything to change that. */
export function AgentProvidersPanel({ client, refreshKey }: Props) {
  const { overview, error, change } = useAgentProviders(client, refreshKey);
  const [window, setWindow] = useState<Window | null>(null);
  const [saving, setSaving] = useState("");
  const [cancelling, setCancelling] = useState("");
  const [problem, setProblem] = useState("");

  async function attempt(action: () => Promise<unknown>, fallback: string) {
    setProblem("");
    try {
      await action();
    } catch (err) {
      setProblem(getErrorMessage(err, fallback));
    }
  }

  async function choose(agentId: string, provider: string) {
    setSaving(`${agentId}/${provider}`);
    await attempt(async () => {
      setProblem(describeProviderProblems(await change(() => client.setAgentDefaultProvider(agentId, provider))));
    }, "切换失败");
    setSaving("");
  }

  async function link(agentId: string, provider: string) {
    setSaving(`${agentId}/${provider}`);
    await attempt(async () => {
      // The host takes the whole list, and it may have grown since this page last asked.
      const { agents } = await client.getAgentProviders();
      const linked = agents.filter((agent) => agent.links.some((item) => item.provider === provider)).map((agent) => agent.id);
      setProblem(describeProviderProblems(await change(() => client.setAgentProviderAgents(provider, [...linked, agentId]))));
    }, "接入失败");
    setSaving("");
  }

  async function cancelInstall(agentId: string) {
    setCancelling(agentId);
    await attempt(() => change(() => client.cancelAgentInstall(agentId)), "取消失败");
    setCancelling("");
  }

  function test(current: AgentProviderOverview, provider: string) {
    void attempt(async () => {
      for (const agent of current.agents.filter((item) => item.links.some((link) => link.provider === provider))) {
        await change(() => client.testAgentProvider(provider, agent.id));
      }
    }, "测试失败");
  }

  /** The window already has the host's answer, so showing it is all that is left. */
  function finish(answer: AgentProviderChange) {
    setWindow(null);
    setProblem(describeProviderProblems(answer));
    void change(async () => answer);
  }

  const edited = window?.kind === "edit" ? overview?.providers.find((item) => item.id === window.provider) : undefined;
  const account = window?.kind === "sign-in" ? overview?.agents.find((item) => item.id === window.agent)?.account : undefined;
  const missing = window?.kind === "install"
    ? overview?.agents.find((item) => item.id === window.agent && !item.installed) : undefined;
  return (
    <section className="admin-island orbit-island orbit-island--solid agent-providers" aria-label="智能体接入">
      {problem || error ? (
        <p className="admin-callout agent-callout" data-tone="danger" role="alert">
          <TriangleAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
          {problem || error}
        </p>
      ) : null}
      {overview ? (
        <ProviderMap
          overview={overview}
          saving={saving}
          cancelling={cancelling}
          onInstall={(agent) => setWindow({ kind: "install", agent })}
          onCancelInstall={(agent) => void cancelInstall(agent)}
          onChoose={(agent, provider) => void choose(agent, provider)}
          onLink={(agent, provider) => void link(agent, provider)}
          onSignIn={(agent) => setWindow({ kind: "sign-in", agent })}
          onTest={(provider) => test(overview, provider)}
          onEdit={(provider) => setWindow({ kind: "edit", provider })}
          onAdd={(preset) => setWindow({ kind: "add", preset })}
        />
      ) : error ? null : (
        <p className="agent-waiting" role="status">
          <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />
          正在加载
        </p>
      )}
      {overview && window?.kind === "add" ? (
        <ProviderDialog client={client} overview={overview} preset={window.preset} onClose={() => setWindow(null)} onSaved={finish} />
      ) : null}
      {overview && edited ? (
        <ProviderDialog
          client={client}
          overview={overview}
          provider={edited}
          onClose={() => setWindow(null)}
          onSaved={finish}
          onDeleted={finish}
        />
      ) : null}
      {missing ? (
        <AgentInstallDialog
          client={client}
          agent={missing}
          onInstall={async (source) => {
            await change(() => client.startAgentInstall(missing.id, source));
            setWindow(null);
          }}
          onClose={() => setWindow(null)}
        />
      ) : null}
      {window?.kind === "sign-in" && account ? (
        <AgentSignInDialog
          client={client}
          agentId={window.agent}
          accountName={account.name}
          onClose={() => {
            setWindow(null);
            void attempt(() => change(() => client.getAgentProviders()), "加载供应商失败");
          }}
        />
      ) : null}
    </section>
  );
}
