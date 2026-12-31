import type { ChatMessage } from "../services/types";
import { parseUserMessageDisplay } from "./chatUserMessage";

const PLAN_WRAPPER_TAG_RE = /<\/?proposed_plan>/gi;
// Characters that Windows, macOS or Linux refuse in a file name, plus control characters.
const UNSAFE_FILENAME_RE = /[\\/:*?"<>|\u0000-\u001f\u007f]+/g;
const MAX_FILENAME_TITLE_LENGTH = 60;

export type ConversationMarkdownInput = {
  title: string;
  botName: string;
  assistantName: string;
  items: ChatMessage[];
  exportedAt?: Date;
};

function pad(value: number) {
  return String(value).padStart(2, "0");
}

function formatLocalDateTime(date: Date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatMessageTime(value: string | undefined) {
  const parsed = Date.parse(value || "");
  return Number.isNaN(parsed) ? "" : formatLocalDateTime(new Date(parsed));
}

/** The question as its author typed it: never the translation the agent received. */
function userMessageBody(item: ChatMessage) {
  const { visibleText, attachments } = parseUserMessageDisplay(item.text);
  const files = attachments.map((attachment) => attachment.filename);
  return [visibleText, files.length > 0 ? `附件：${files.join("、")}` : ""].filter(Boolean).join("\n\n");
}

/** The final answer in the reader's language: its completed translation, otherwise the original. */
function assistantMessageBody(item: ChatMessage) {
  if (item.state === "streaming") {
    return "_（回答生成中，导出时尚未完成）_";
  }
  const translated = item.translation?.status === "completed" ? item.translation.text?.trim() || "" : "";
  const text = (translated || item.text).replace(PLAN_WRAPPER_TAG_RE, "").trim();
  const completion = String(item.meta?.completionState || "").trim().toLowerCase();
  const note = completion === "cancelled" || completion === "canceled"
    ? "_（已手动停止）_"
    : item.state === "error" ? "_（本轮未正常完成）_" : "";
  return [note, text].filter(Boolean).join("\n\n") || "_（没有回答内容）_";
}

/**
 * A Markdown transcript of the user's questions and the agent's final answers, without the
 * execution process (tool calls, results, reasoning) that the chat shows in between.
 */
export function buildConversationMarkdown({
  title,
  botName,
  assistantName,
  items,
  exportedAt = new Date(),
}: ConversationMarkdownInput) {
  const sections: string[] = [];
  let turnCount = 0;
  let previousRole: ChatMessage["role"] | "" = "";
  for (const item of items) {
    if (item.role !== "user" && item.role !== "assistant") continue;
    const isUser = item.role === "user";
    const body = isUser ? userMessageBody(item) : assistantMessageBody(item);
    if (isUser && !body) continue;
    if (isUser && previousRole !== "user") {
      turnCount += 1;
      if (previousRole) sections.push("---");
    }
    const name = isUser ? item.author?.username?.trim() || "用户" : assistantName;
    const time = formatMessageTime(isUser ? item.createdAt : item.updatedAt || item.createdAt);
    sections.push(`## ${time ? `${name} · ${time}` : name}\n\n${body}`);
    previousRole = item.role;
  }
  const header = [
    `# ${title.trim() || "对话"}`,
    [
      `- Bot：${botName}`,
      `- 导出时间：${formatLocalDateTime(exportedAt)}`,
      `- 共 ${turnCount} 轮问答`,
    ].join("\n"),
    "> 仅包含提问与最终回答，不含执行过程；提问为原文，回答有译文时使用译文。",
  ].join("\n\n");
  return `${[header, ...sections].join("\n\n")}\n`;
}

export function conversationExportFilename(title: string, exportedAt = new Date()) {
  const cleanTitle = title.replace(UNSAFE_FILENAME_RE, " ").replace(/\s+/g, " ").trim().replace(/^\.+/, "");
  // Cut by code point so an emoji is never split in half.
  const safeTitle = Array.from(cleanTitle).slice(0, MAX_FILENAME_TITLE_LENGTH).join("").trim() || "对话";
  const stamp = `${exportedAt.getFullYear()}${pad(exportedAt.getMonth() + 1)}${pad(exportedAt.getDate())}-${pad(exportedAt.getHours())}${pad(exportedAt.getMinutes())}`;
  return `${safeTitle}-${stamp}.md`;
}

export function downloadTextFile(filename: string, text: string, type = "text/markdown;charset=utf-8") {
  downloadBlob(filename, new Blob([text], { type }));
}

export function downloadBlob(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
    // Some browsers read the object URL after click() returns.
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
