import type { ChatTranscript } from "../chat/chatHost";
import { ChatScreen } from "../screens/ChatScreen";
import type { ChatComposerHandle } from "../components/ChatComposer";
import type { WebBotClient } from "../services/webBotClient";
import type { ChatWorkbenchStatus } from "./workbenchTypes";

type Props = {
  botAlias: string;
  client: WebBotClient;
  readOnly?: boolean;
  readOnlyReason?: string;
  disabledReason?: string;
  allowTrace?: boolean;
  enterToSend?: boolean;
  visible?: boolean;
  focused?: boolean;
  onToggleFocus?: () => void;
  onUnreadResult?: (botAlias: string, completedAt?: string, unread?: boolean) => void;
  onWorkbenchStatusChange?: (status: ChatWorkbenchStatus) => void;
  onInitialLoadSettled?: () => void;
  onTranscriptChange?: (transcript: ChatTranscript) => void;
  keepConnected?: boolean;
  onRequestDesktopPreview?: (path: string) => void;
  onRequestDesktopOpenFile?: (path: string) => void;
  onDraftTargetChange?: (target: ChatComposerHandle | null) => void;
};

export function ChatPane({
  botAlias,
  client,
  readOnly = false,
  readOnlyReason,
  disabledReason,
  allowTrace = true,
  enterToSend = true,
  visible = true,
  focused = false,
  onToggleFocus,
  onUnreadResult,
  onWorkbenchStatusChange,
  onInitialLoadSettled,
  onTranscriptChange,
  keepConnected,
  onRequestDesktopPreview,
  onRequestDesktopOpenFile,
  onDraftTargetChange,
}: Props) {
  return (
    <ChatScreen
      botAlias={botAlias}
      client={client}
      readOnly={readOnly}
      readOnlyReason={readOnlyReason}
      disabledReason={disabledReason}
      allowTrace={allowTrace}
      enterToSend={enterToSend}
      isVisible={visible}
      embedded
      focused={focused}
      onToggleFocus={onToggleFocus}
      onUnreadResult={onUnreadResult}
      onWorkbenchStatusChange={onWorkbenchStatusChange}
      onInitialLoadSettled={onInitialLoadSettled}
      onTranscriptChange={onTranscriptChange}
      keepConnected={keepConnected}
      onRequestDesktopPreview={onRequestDesktopPreview}
      onRequestDesktopOpenFile={onRequestDesktopOpenFile}
      onDraftTargetChange={onDraftTargetChange}
    />
  );
}
