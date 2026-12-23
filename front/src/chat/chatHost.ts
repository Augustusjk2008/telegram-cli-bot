import { createContext, type ReactNode } from "react";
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

/** Small marks the page around the chat adds to it. */
export type ChatMarks = {
  /** At the head of every message a user sent. */
  userMessage?: (message: ChatMessage) => ReactNode;
  /** In the free part of the composer's toolbar, for the text being written. */
  draft?: (text: string) => ReactNode;
};

export const ChatMarksContext = createContext<ChatMarks>({});
