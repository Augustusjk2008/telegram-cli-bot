import { WebApiClientError } from "./types";
import type { DeepSeekSelectionResponse } from "./types";
import type { WebBotClient } from "./webBotClient";

const chatMethods = new Set<keyof WebBotClient>([
  "getBotOverview", "sendMessage", "steerMessage", "killTask",
  "enqueueChatMessage", "cancelQueuedChatMessage", "retryQueuedChatMessage",
  "listMessages", "listMessageDelta", "getMessageTrace", "getMessageTraceEvent",
  "retryAnswerTranslation", "skipInputTranslation", "retryInputTranslation", "executePlan", "listFavoriteAnswers", "favoriteAnswer",
  "deleteFavoriteAnswer", "listConversations", "createConversation", "selectConversation",
  "deleteConversation", "archiveConversation", "deleteAllConversations",
]);

const unsupportedMethods = new Set<keyof WebBotClient>([
  "listAgents", "getClusterStatus", "getClusterTaskStatus", "prepareClusterSetup",
  "updateClusterConfig", "connectCodexVoice", "resetSession",
]);

const cliControlMethods = new Set<keyof WebBotClient>(["getCliParams", "updateCliParam", "updateDeepSeekSelection"]);
const cliControlKeys = new Set(["model", "provider", "effort", "reasoning_effort"]);

function controlFields<T>(fields: Record<string, T>): Record<string, T> {
  return Object.fromEntries(Object.entries(fields).filter(([key]) => cliControlKeys.has(key)));
}

function chatCliControls(payload: DeepSeekSelectionResponse, legacy: boolean): DeepSeekSelectionResponse {
  const { cliPath, diagnostic, catalogDiagnostic, ...controls } = payload;
  return {
    ...controls,
    params: controlFields(payload.params),
    defaults: controlFields(payload.defaults),
    schema: controlFields(payload.schema),
    ...(!legacy && diagnostic ? { diagnostic } : {}),
    ...(!legacy && catalogDiagnostic ? { catalogDiagnostic } : {}),
  };
}

/** A bound view shares its owner's account, workspace and notifications. Only chat
 * methods run on the session-specific receiver, including throughout async streams. */
export function bindChatSession<T extends WebBotClient>(
  owner: T,
  cache: Map<string, WebBotClient>,
  botAlias: string,
  sessionId: string,
  createChatReceiver: () => T,
  usesLegacyCliControls?: () => boolean,
): WebBotClient {
  if (sessionId === "main") return owner;
  if (!sessionId.trim() || sessionId === "." || sessionId === "..") {
    throw new Error("无效的 Agent ID");
  }
  const key = JSON.stringify([botAlias, sessionId]);
  const existing = cache.get(key);
  if (existing) return existing;

  const chat = createChatReceiver();
  const methods = new Map<PropertyKey, unknown>();
  const view = new Proxy(owner, {
    get(target, property: keyof WebBotClient) {
      if (methods.has(property)) return methods.get(property);
      const method = target[property];
      if (typeof method !== "function") return method;
      let bound;
      if (unsupportedMethods.has(property)) {
        const unsupported = () => {
          throw new WebApiClientError("此会话不支持该操作", { code: "chat_session_unsupported", status: 409 });
        };
        bound = property === "connectCodexVoice" ? unsupported : async () => unsupported();
      } else if (chatMethods.has(property) || cliControlMethods.has(property)) {
        bound = async (alias: string, ...args: unknown[]) => {
          if (alias !== botAlias) throw new Error("Agent 与 Bot 不匹配");
          if (cliControlMethods.has(property)) {
            if (property === "updateCliParam" && !cliControlKeys.has(String(args[0]))) {
              throw new WebApiClientError("此会话不支持更改该参数", { status: 400, code: "invalid_chat_cli_param" });
            }
            const legacy = usesLegacyCliControls?.() === true;
            const payload = await Reflect.apply(method, legacy ? target : chat, [alias, ...args]);
            return chatCliControls(payload, legacy);
          }
          return Reflect.apply(method, chat, [alias, ...args]);
        };
      } else {
        bound = method.bind(target);
      }
      methods.set(property, bound);
      return bound;
    },
  });
  cache.set(key, view);
  return view;
}
