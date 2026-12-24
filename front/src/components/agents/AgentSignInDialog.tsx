import { Check, Copy, ExternalLink, LoaderCircle } from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { AgentConnection, AgentProviderOverview, AgentSignIn } from "../../services/agentProviders";
import type { WebBotClient } from "../../services/webBotClient";
import { formatMomentAhead } from "../../utils/agentFailureText";
import { copyText } from "../../utils/clipboard";
import { getErrorMessage } from "../../utils/errorMessage";
import { AgentDialog } from "./AgentDialog";
import { accountPlan } from "./lineMap";
import type { SignInTerminalHandle } from "./SignInTerminal";

const SignInTerminal = lazy(() => import("./SignInTerminal"));

const POLL_MS = 1_500;

function newOwnerId() {
  // `randomUUID` needs a secure page; a home network often has none.
  const random = crypto.getRandomValues(new Uint32Array(4));
  return `sign-in-${Array.from(random, (part) => part.toString(16).padStart(8, "0")).join("")}`;
}

function agentOf(overview: AgentProviderOverview, agentId: string): AgentConnection | undefined {
  return overview.agents.find((agent) => agent.id === agentId);
}

type Props = {
  client: WebBotClient;
  agentId: string;
  /** Shown before the first answer of the host arrives. */
  accountName: string;
  onClose: (signedIn: boolean) => void;
};

/**
 * Signs an agent in with its vendor. Codex hands out a link and a code; the others run their own
 * command in a terminal, whose link and question are also offered as a button and a box.
 */
export function AgentSignInDialog({ client, agentId, accountName, onClose }: Props) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<AgentSignIn | null>(null);
  const [terminalOwner, setTerminalOwner] = useState("");
  const [plan, setPlan] = useState("");
  const [link, setLink] = useState("");
  const [code, setCode] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const terminalRef = useRef<SignInTerminalHandle>(null);
  /** Settles once the host has ended the previous attempt; it would end a new one just as well. */
  const ended = useRef<Promise<unknown>>(Promise.resolve());
  const done = state?.state === "done";

  useEffect(() => {
    let current = true;
    let timer = 0;
    const ownerId = agentId === "codex" ? "" : newOwnerId();
    let signIn: AgentSignIn | null = null;
    const show = (overview: AgentProviderOverview) => {
      const account = agentOf(overview, agentId)?.account;
      // One the host knows nothing of any more has ended, for example from another window.
      if (signIn?.state !== "done") signIn = account?.signIn || { state: "failed" };
      setState(signIn);
      if (account && signIn.state === "done") setPlan(account.status ? accountPlan(account) : "");
      // Afterwards the agent is asked which account it uses now, which takes it a moment.
      if (signIn.state === "waiting" || (signIn.state === "done" && !account?.status)) timer = window.setTimeout(poll, POLL_MS);
    };
    const poll = async () => {
      try {
        const overview = await client.getAgentProviders();
        if (current) show(overview);
      } catch {
        // The host may be busy; the sign-in itself goes on.
        if (current) timer = window.setTimeout(poll, POLL_MS);
      }
    };
    void (async () => {
      try {
        await ended.current;
        if (!current) return;
        const overview = await client.startAgentSignIn(agentId, ownerId || undefined);
        if (!current) return;
        setTerminalOwner(ownerId);
        show(overview);
      } catch (err) {
        if (current) setError(getErrorMessage(err, "无法开始登录"));
      }
    })();
    return () => {
      current = false;
      window.clearTimeout(timer);
      ended.current = client.cancelAgentSignIn(agentId).catch(() => undefined);
    };
  }, [agentId, attempt, client]);

  function retry() {
    setState(null);
    setTerminalOwner("");
    setLink("");
    setCode("");
    setError("");
    setAttempt((count) => count + 1);
  }

  const copyCode = () => void copyText(state?.code || "").then(setCopied);
  const url = state?.url || link;
  const failed = Boolean(error) || state?.state === "failed";
  return (
    <AgentDialog
      title={`登录 ${accountName}`}
      onClose={() => onClose(done)}
      footer={failed ? (
        <button type="button" className="orbit-btn orbit-btn--primary" onClick={retry}>重试</button>
      ) : done ? (
        <button type="button" className="orbit-btn orbit-btn--primary" data-autofocus onClick={() => onClose(true)}>完成</button>
      ) : undefined}
    >
      {done ? (
        <p className="agent-signed-in" role="status">
          <Check className="h-5 w-5" aria-hidden="true" />
          {["已登录", plan === "已登录" ? "" : plan].filter(Boolean).join(" · ")}
        </p>
      ) : failed ? (
        <p className="agent-form-error" role="alert">{error || state?.message || "登录没有完成"}</p>
      ) : (
        <div className="agent-sign-in">
          {state?.code ? (
            <div className="agent-sign-in-code">
              <output aria-label="验证码">{state.code}</output>
              <button type="button" className="orbit-btn orbit-btn--ghost" onClick={copyCode}>
                {copied ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
                {copied ? "已复制" : "复制"}
              </button>
            </div>
          ) : null}
          {url ? (
            <a
              className="orbit-btn orbit-btn--primary orbit-btn--lg"
              href={url}
              target="_blank"
              rel="noreferrer"
              onClick={state?.code ? copyCode : undefined}
            >
              打开登录页
              <ExternalLink className="h-4 w-4" aria-hidden="true" />
            </a>
          ) : null}
          {terminalOwner ? (
            <>
              <form
                className="agent-sign-in-answer"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (!code.trim()) return;
                  terminalRef.current?.type(`${code.trim()}\r`);
                  setCode("");
                }}
              >
                <input
                  type="text"
                  className="orbit-field"
                  aria-label="登录页给出的代码"
                  placeholder="登录页给出的代码"
                  value={code}
                  autoComplete="off"
                  spellCheck={false}
                  onChange={(event) => setCode(event.target.value)}
                />
                <button type="submit" className="orbit-btn orbit-btn--secondary orbit-btn--lg" disabled={!code.trim()}>提交</button>
              </form>
              <Suspense fallback={null}>
                <SignInTerminal key={terminalOwner} ref={terminalRef} ownerId={terminalOwner} onLink={setLink} />
              </Suspense>
            </>
          ) : null}
          <p className="agent-waiting" role="status">
            <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />
            {state
              ? `等待登录${state.expiresAt ? ` · ${formatMomentAhead(state.expiresAt)} 前有效` : ""}`
              : "正在准备"}
          </p>
        </div>
      )}
    </AgentDialog>
  );
}
