import type { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { useEffect, useImperativeHandle, useRef, useState, type Ref } from "react";
import { createTerminalSession, type TerminalSession } from "../../services/terminalSession";
import { getCurrentAppearance, resolvedTerminalTheme } from "../../theme/appearanceRuntime";

export type SignInTerminalHandle = { type: (text: string) => void };

/** The last address the command printed; long ones wrap over several rows. */
export function findPrintedLink(term: Pick<Terminal, "buffer">): string {
  const buffer = term.buffer.active;
  let text = "";
  for (let row = 0; row < buffer.length; row += 1) {
    const line = buffer.getLine(row);
    if (line) text += (line.isWrapped ? "" : "\n") + line.translateToString(true);
  }
  return text.match(/https:\/\/[^\s"'<>]+/g)?.pop() || "";
}

/** The agent's own sign-in command, live in the terminal `ownerId` of this account. */
export default function SignInTerminal({ ownerId, onLink, ref }: {
  ownerId: string;
  onLink: (url: string) => void;
  ref?: Ref<SignInTerminalHandle>;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const sessionRef = useRef<TerminalSession | null>(null);
  const onLinkRef = useRef(onLink);
  onLinkRef.current = onLink;
  const [error, setError] = useState("");

  useImperativeHandle(ref, () => ({ type: (text) => sessionRef.current?.sendText(text) }), []);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return undefined;
    // The browser's session cookie signs the connection in.
    const session = createTerminalSession(container, {
      token: "",
      ownerId,
      fontSize: 13,
      theme: resolvedTerminalTheme(getCurrentAppearance()),
      onOpen: () => {
        setError("");
        session.fit();
      },
      onError: setError,
    });
    sessionRef.current = session;
    const printed = session.term.onWriteParsed(() => {
      const url = findPrintedLink(session.term);
      if (url) onLinkRef.current(url);
    });
    const observer = new ResizeObserver(() => { session.fit(); });
    observer.observe(container);
    session.connect();
    return () => {
      observer.disconnect();
      printed.dispose();
      sessionRef.current = null;
      session.dispose();
    };
  }, [ownerId]);

  return (
    <div className="agent-terminal">
      {error ? <p className="agent-form-error" role="alert">{error}</p> : null}
      <div ref={containerRef} className="agent-terminal-screen" />
    </div>
  );
}
