import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { ChatTranscript } from "../../chat/chatHost";
import type { WebBotClient } from "../../services/webBotClient";
import { Feed } from "../../utils/feed";
import type { useEditorTabs } from "../useEditorTabs";
import type { EditorGroupId } from "../workbenchTypes";
import { readFollowedFile, type FollowWorkspace } from "./followFiles";
import type { FollowPlayer, FollowedFile, FollowedPlace } from "./followPlayer";

const AUTO_KEY = "web-agent-follow";
/** Someone who scrolls has this long to read before the agent moves on. */
const LOOK_MS = 5_000;
/** Nothing runs away from under a moving pointer. */
const POINT_MS = 1_200;

function readAuto() {
  try {
    return window.localStorage.getItem(AUTO_KEY) !== "off";
  } catch {
    return true;
  }
}

function snapshotOf({ text, lastModifiedNs, encoding }: FollowedFile) {
  return { content: text, lastModifiedNs, encoding };
}

type Options = {
  client: WebBotClient;
  accountId?: string;
  workspace: FollowWorkspace;
  /** Files and the details of the work may be seen, and the tabs of the last visit are back. */
  allowed: boolean;
  /** The editor is on the screen. */
  shown: boolean;
  chatVisible: boolean;
  /** The agent of the open chat is at work. */
  running: boolean;
  tabs: ReturnType<typeof useEditorTabs>;
  /** The group that follows although files are open. */
  pinned: EditorGroupId | null;
  onPin: (groupId: EditorGroupId | null) => void;
};

/**
 * Whether and where the editor follows the agent of the open chat. It does so by itself as long as
 * no file is open, and otherwise in the group where someone asked for it.
 */
export function useAgentFollow({
  client, accountId, workspace, allowed, shown, chatVisible, running, tabs, pinned, onPin,
}: Options) {
  const [auto, setAuto] = useState(readAuto);
  const [seen, setSeen] = useState<{ chat: string; place: FollowedPlace } | null>(null);
  const [connected, setConnected] = useState(true);
  const transcripts = useMemo(() => new Feed<ChatTranscript | null>(null), [accountId, workspace.alias]);
  const [doing] = useState(() => new Feed(""));
  const player = useRef<FollowPlayer | null>(null);
  const chat = useSyncExternalStore(transcripts.subscribe, () => {
    const transcript = transcripts.read();
    return transcript ? JSON.stringify([workspace.alias, transcript.sessionId, transcript.agentId]) : "";
  });
  const childName = useSyncExternalStore(transcripts.subscribe, () => {
    const transcript = transcripts.read();
    return transcript && transcript.agentId !== "main" ? transcript.agentName : "";
  });

  const empty = tabs.tabs.length === 0;
  const on = allowed && Boolean(chat) && (pinned !== null || (auto && empty));
  const live = on && shown && running && connected;
  const split = tabs.groups.right.paths.length > 0;
  const group: EditorGroupId = pinned === null ? tabs.groups.activeGroupId : split ? pinned : "left";
  const place = on && seen?.chat === chat ? seen.place : null;
  const latest = useRef({ tabs, chat, live });
  latest.current = { tabs, chat, live };

  useEffect(() => {
    if (!on) setSeen(null);
  }, [on]);

  // A chat that is hidden loses its turn unless someone follows it.
  useLayoutEffect(() => {
    if (chatVisible) setConnected(true);
    else if (!latest.current.live) setConnected(false);
  }, [chatVisible]);

  const show = useCallback((next: FollowedPlace) => {
    latest.current.tabs.refreshFile(next.file.path, snapshotOf(next.file));
    setSeen({ chat: latest.current.chat, place: next });
  }, []);

  const changeAuto = useCallback((next: boolean) => {
    setAuto(next);
    try {
      window.localStorage.setItem(AUTO_KEY, next ? "on" : "off");
    } catch {
      // Without storage the choice lasts until the page is closed.
    }
  }, []);

  return {
    on,
    live,
    /** The agent is at work and can be followed. */
    ready: allowed && Boolean(chat) && running && connected,
    /** Someone has to walk along with the agent. */
    driven: on && shown && connected,
    auto,
    changeAuto,
    group,
    place,
    /** A child agent's own name; empty for the Bot itself. */
    childName,
    transcripts,
    doing,
    player,
    show,
    look: useCallback((pointing = false) => player.current?.hold(pointing ? POINT_MS : LOOK_MS), []),
    /** Stops, and leaves the file open as one of the user's own. */
    takeOver() {
      if (!place) {
        onPin(null);
        return;
      }
      const { file } = place;
      if (tabs.tabs.some((tab) => tab.path === file.path)) void tabs.activateTab(file.path, group);
      else tabs.adoptFile(file.path, snapshotOf(file), group);
      // It may have changed since the agent was there.
      void readFollowedFile(client, workspace, file.path, true).then((now) => {
        if (now) latest.current.tabs.refreshFile(now.path, snapshotOf(now));
      });
    },
    /** Stops, and leaves nothing behind. `paths` are the open tabs that go with it. */
    close(paths: readonly string[] = []) {
      onPin(null);
      setSeen(null);
      // With no other file open the editor would follow again at the agent's next step.
      if (running && tabs.tabs.every((tab) => paths.includes(tab.path))) changeAuto(false);
    },
  };
}
