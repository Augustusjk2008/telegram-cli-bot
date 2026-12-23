import { createContext } from "react";
import type { ChatMessage } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";

/** What the open chat shows right now, for a page that draws the agent's work next to it. */
export type ChatTranscript = {
  /** Reads the open chat session. */
  client: WebBotClient;
  sessionId: string;
  agentId: string;
  /** The Bot's alias for the main agent. */
  agentName: string;
  /** A running turn carries its execution details; a finished one may only carry their count. */
  messages: ChatMessage[];
  streaming: boolean;
  loading: boolean;
};

/** Hears the text being written in the composer, for a page that shows the agent listening. */
export const ChatDraftContext = createContext<((text: string) => void) | null>(null);
