import { LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";
import type { AgentConnection, AgentSourceOffer } from "../../services/agentProviders";
import type { WebBotClient } from "../../services/webBotClient";
import { getErrorMessage } from "../../utils/errorMessage";
import { formatFileSize } from "../../utils/fileSize";
import { AgentDialog } from "./AgentDialog";
import { AgentTrack } from "./AgentTrack";

/** What a source answered; nothing while it is still being asked. */
type Answer = { offer?: AgentSourceOffer; error?: string };

/** How much faster another source has to be before it is suggested instead of the vendor's own. */
const CLEARLY_FASTER = 1.5;

type Props = {
  client: WebBotClient;
  agent: AgentConnection;
  onInstall: (source: string) => Promise<unknown>;
  onClose: () => void;
};

/** Chooses where a missing agent is downloaded from, with what each source has and how fast it is from the host. */
export function AgentInstallDialog({ client, agent, onInstall, onClose }: Props) {
  // They never change, but every look at the host brings a new list.
  const [sources] = useState(agent.sources || []);
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const [picked, setPicked] = useState("");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    for (const source of sources) {
      void client.checkAgentSource(agent.id, source.id)
        .then((offer): Answer => ({ offer }), (err): Answer => ({ error: getErrorMessage(err, "无法连接") }))
        .then((answer) => { if (current) setAnswers((known) => ({ ...known, [source.id]: answer })); });
    }
    return () => { current = false; };
  }, [agent.id, client, sources]);

  const speedOf = (source: string) => answers[source]?.offer?.speed || 0;
  const suggested = sources.reduce(
    (best, source) => (speedOf(source.id) > CLEARLY_FASTER * speedOf(best) ? source.id : best), "",
  );
  const chosen = picked || suggested;
  const fastest = Math.max(1, ...sources.map((source) => speedOf(source.id)));

  async function install() {
    setStarting(true);
    setError("");
    try {
      await onInstall(chosen);
    } catch (err) {
      setError(getErrorMessage(err, "无法开始安装"));
      setStarting(false);
    }
  }

  return (
    <AgentDialog
      title={`安装 ${agent.name}`}
      onClose={onClose}
      footer={(
        <button
          type="button"
          className="orbit-btn orbit-btn--primary"
          disabled={!chosen || starting}
          onClick={() => void install()}
        >
          {starting ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
          安装
        </button>
      )}
    >
      <div className="agent-form">
        <div className="agent-routes" role="radiogroup" aria-label="安装来源">
          {sources.map((source) => {
            const { offer, error: refusal } = answers[source.id] || {};
            const facts = [source.host, offer?.version, offer?.size ? formatFileSize(offer.size) : ""];
            return (
              <label key={source.id} className="agent-route">
                <input
                  type="radio"
                  name="agent-source"
                  className="agent-ring"
                  checked={chosen === source.id}
                  onChange={() => setPicked(source.id)}
                />
                <span className="agent-route-name">{source.name}</span>
                <span className="agent-route-speed">
                  {offer ? `${formatFileSize(offer.speed)}/s` : refusal ? "" : "正在测速"}
                </span>
                <span className="agent-route-facts">
                  {facts.filter(Boolean).map((fact) => <span key={fact}>{fact}</span>)}
                </span>
                {refusal
                  ? <span className="agent-route-refusal">{refusal}</span>
                  : <AgentTrack share={offer ? speedOf(source.id) / fastest : null} />}
              </label>
            );
          })}
        </div>
        {agent.replaces ? <p className="agent-route-note">{`会替换 ${agent.name} ${agent.replaces}`}</p> : null}
        {error ? <p className="agent-form-error" role="alert">{error}</p> : null}
      </div>
    </AgentDialog>
  );
}
