import type { ChatMessage, ChatStatusUpdate, ChatTranslation, ChatTranslationConfig } from "../services/types";

export const DEFAULT_CHAT_TRANSLATION_CONFIG: ChatTranslationConfig = {
  method: "llm",
  reasoning_effort: "none",
  user_target_language: "en",
  assistant_target_language: "zh-Hans",
  user_failure_action: "send_original",
  target_languages: [
    { code: "en", label: "English" },
    { code: "zh-Hans", label: "简体中文" },
    { code: "zh-Hant", label: "繁體中文" },
    { code: "ja", label: "日本語" },
    { code: "ko", label: "한국어" },
    { code: "fr", label: "Français" },
    { code: "de", label: "Deutsch" },
    { code: "ar", label: "العربية" },
    { code: "it", label: "Italiano" },
    { code: "es", label: "Español" },
  ],
  translate_user_enabled: false,
  translate_assistant_enabled: false,
  base_url: "",
  api_key_configured: false,
  model: "",
  request_timeout_seconds: 15,
  cli_type: "codex",
  cli_path: "codex",
  cli_params: {},
  cli_defaults: {},
  cli_schema: {},
  cli_options: {},
};

export const TRANSLATION_FAILURE_REASONS: Record<string, string> = {
  timeout: "翻译请求超时",
  translation_skipped: "翻译模型跳过了本次翻译",
  translation_failed: "翻译模型报告翻译失败",
  cancelled: "翻译已取消",
  user_skipped: "已跳过翻译，按原文发送",
  interrupted: "翻译任务已中断",
  service_closed: "翻译服务已关闭",
  invalid_config: "翻译服务配置不完整或无效",
  empty_source: "原文为空，无需翻译",
  authentication_error: "翻译服务认证失败",
  http_error: "翻译服务返回请求错误",
  network_error: "无法连接翻译服务",
  invalid_response: "翻译服务返回的内容格式无效",
  invalid_format: "翻译结果不是约定的 JSON 格式",
  empty_response: "翻译服务未返回译文",
  truncated: "译文因长度限制被截断",
  translation_error: "翻译服务发生内部错误",
  cli_not_found: "未找到翻译 CLI",
  cli_failed: "翻译 CLI 执行失败",
  invalid_cli_config: "翻译 CLI 配置无效",
};

export function mapChatTranslation(value: unknown): ChatTranslation | null {
  if (!value || typeof value !== "object") return null;
  const raw = value as Record<string, unknown>;
  if (raw.status !== "pending" && raw.status !== "completed" && raw.status !== "failed") return null;
  if (typeof raw.source_digest !== "string" || typeof raw.target_language !== "string") return null;
  return {
    status: raw.status,
    target_language: raw.target_language,
    source_digest: raw.source_digest,
    ...(typeof raw.text === "string" ? { text: raw.text } : {}),
    ...(typeof raw.completed_at === "string" ? { completed_at: raw.completed_at } : {}),
    ...(typeof raw.error === "string" ? { error: raw.error } : {}),
    ...(raw.awaiting_decision === true ? { awaiting_decision: true } : {}),
  };
}

export function mergeTranslation(previous: ChatMessage["translation"], next: ChatMessage["translation"], allowRetry = false) {
  if (next === undefined) return previous;
  if (next === null && previous?.status === "completed") return previous;
  if (previous && next && previous.source_digest === next.source_digest
    && previous.target_language === next.target_language
    // A question waiting after a failed translation may be translated again.
    && (previous.status === "completed" || (!allowRetry && !previous.awaiting_decision
      && previous.status === "failed" && next.status === "pending"))) {
    return previous;
  }
  return next;
}

export function mergeMessageTranslation(previous: ChatMessage, next: ChatMessage): Partial<ChatMessage> {
  const sameSource = previous.text === next.text;
  return {
    translation: sameSource ? mergeTranslation(previous.translation, next.translation, previous.role === "assistant") : next.translation,
    agentInputText: next.agentInputText === undefined && sameSource ? previous.agentInputText : next.agentInputText,
    translationView: previous.translationView ?? next.translationView,
  };
}

export function translatedMessageText(item: ChatMessage) {
  return item.translationView !== "original" && item.translation?.status === "completed" && item.translation.text?.trim()
    ? item.translation.text : item.text;
}

/** CLI meta/status carry these translation fields. */
export function mapUserTranslationUpdate(value: unknown): ChatStatusUpdate {
  if (!value || typeof value !== "object") return {};
  const event = value as Record<string, unknown>;
  const nested = event.type === "CUSTOM" && event.value && typeof event.value === "object"
    ? event.value as Record<string, unknown> : {};
  const raw = { ...event, ...nested };
  return {
    ...(typeof raw.turn_id === "string" && raw.turn_id ? { turnId: raw.turn_id } : {}),
    ...(typeof raw.assistant_message_id === "string" && raw.assistant_message_id ? { assistantMessageId: raw.assistant_message_id } : {}),
    ...(typeof raw.user_message_id === "string" && raw.user_message_id ? { userMessageId: raw.user_message_id } : {}),
    ...("user_translation" in raw ? { userTranslation: mapChatTranslation(raw.user_translation) } : {}),
    ...(typeof raw.agent_input_text === "string" || raw.agent_input_text === null ? { agentInputText: raw.agent_input_text as string | null } : {}),
  };
}

export function applyUserTranslationUpdate(items: ChatMessage[], localId: string, status: ChatStatusUpdate) {
  if (!status.userMessageId && !status.turnId && status.userTranslation === undefined && status.agentInputText === undefined) return items;
  let index = items.findIndex((item) => item.role === "user" && (item.id === localId || item.id === status.userMessageId));
  if (index < 0 && status.turnId) {
    const matchingUsers = items.filter((item) => item.role === "user" && item.turnId === status.turnId);
    if (matchingUsers.length === 1) {
      index = items.indexOf(matchingUsers[0]);
    }
  }
  if (index < 0) return items;
  const item = items[index];
  const next = items.slice();
  next[index] = {
    ...item,
    ...(status.userMessageId ? { id: status.userMessageId } : {}),
    ...(status.turnId ? { turnId: status.turnId } : {}),
    ...(status.userTranslation !== undefined ? { translation: mergeTranslation(item.translation, status.userTranslation) } : {}),
    ...(status.agentInputText !== undefined ? { agentInputText: status.agentInputText } : {}),
  };
  return next;
}
