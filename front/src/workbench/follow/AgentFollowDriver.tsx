import { useEffect, useMemo, useRef, useSyncExternalStore, type RefObject } from "react";
import type { ChatTranscript } from "../../chat/chatHost";
import { readTraceEvent } from "../../chat/readTraceEvent";
import { useTurnTrace } from "../../chat/useTurnTrace";
import { readSteps, STEP_NAMES, type WorkStep } from "../../chat/workSteps";
import type { ChatMessage } from "../../services/types";
import type { Feed } from "../../utils/feed";
import { readFollowedFile, resolveFollowPath, type FollowWorkspace } from "./followFiles";
import { placesOf } from "./followMoves";
import { FollowPlayer, type FollowedPlace } from "./followPlayer";

type Props = {
  workspace: FollowWorkspace;
  transcripts: Feed<ChatTranscript | null>;
  /** Takes what the agent does while it works at no file. */
  doing: Feed<string>;
  /** Holds the player as long as there is one. */
  player: RefObject<FollowPlayer | null>;
  onShow: (place: FollowedPlace) => void;
};

function lastAnswer(messages: readonly ChatMessage[]) {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    if (messages[index].role === "assistant") return messages[index];
  }
  return undefined;
}

function describeActivity(step: WorkStep | undefined) {
  if (!step?.running || !["run", "web", "team"].includes(step.kind) || placesOf(step).moves.length > 0) return "";
  return step.kind === "team" ? STEP_NAMES.team : `${STEP_NAMES[step.kind]} ${step.label}`;
}

/** Reads the running turn of the open chat and has a player walk through the files it is about. Draws nothing. */
export function AgentFollowDriver({ workspace, transcripts, doing, player, onShow }: Props) {
  const transcript = useSyncExternalStore(transcripts.subscribe, transcripts.read);
  const answer = useMemo(() => lastAnswer(transcript?.messages ?? []), [transcript?.messages]);
  const running = answer?.state === "streaming";
  const { trace } = useTurnTrace(workspace.alias, transcript, answer, running);
  const steps = useMemo(() => readSteps(trace), [trace]);
  // The message gets its final id only once the host has answered.
  const turn = answer?.meta?.renderKey || answer?.id || "";
  const chat = transcript ? JSON.stringify([transcript.sessionId, transcript.agentId]) : "";
  const latest = useRef({ workspace, transcript, answer, onShow });
  latest.current = { workspace, transcript, answer, onShow };

  useEffect(() => {
    if (!chat) return;
    const next = new FollowPlayer({
      resolve: (path, folder) => resolveFollowPath(latest.current.workspace, path, folder),
      read: async (path, checked) => {
        const { transcript: from, workspace: at } = latest.current;
        return from ? readFollowedFile(from.client, at, path, checked) : null;
      },
      readCall: async (call) => {
        const { transcript: from, answer: message, workspace: at } = latest.current;
        return from && message ? readTraceEvent(from.client, at.alias, message.id, call, from.agentId) : null;
      },
      show: (place) => latest.current.onShow(place),
    });
    player.current = next;
    return () => {
      next.stop();
      player.current = null;
    };
  }, [chat, player]);

  useEffect(() => {
    if (turn) player.current?.update(turn, steps, running);
  }, [chat, player, running, steps, turn]);

  const activity = useMemo(() => running ? describeActivity(steps[steps.length - 1]) : "", [running, steps]);
  useEffect(() => {
    doing.publish(activity);
    return () => doing.publish("");
  }, [activity, doing]);

  return null;
}
