import type { ChatMessage } from "../services/types";
import { translatedMessageText } from "./chatTranslation";

const CHAT_ATTACHMENT_LINE_RE = /^(?:Attachment path:|附件路径为[:：])\s*(.+?)\s*$/;
const PLAN_WRAPPER_TAG_RE = /<\/?proposed_plan>/gi;
const MAX_SEARCH_TOKENS = 8;
const IGNORED_DOM_ANCESTOR_SELECTOR = "button, nav, select, input, textarea, [data-chat-search-ignore='true'], .sr-only";

export const CHAT_SEARCH_HIGHLIGHT_NAME = "tcb-chat-search";
export const CHAT_SEARCH_ACTIVE_HIGHLIGHT_NAME = "tcb-chat-search-active";

export type InSessionMatchedLayer = "displayed" | "original" | "translation";

export type InSessionSearchMatch = {
  index: number;
  messageIndex: number;
  messageId: string;
  messageClientStateKey: string;
  occurrenceInMessage: number;
  matchedLayer: InSessionMatchedLayer;
};

export type InSessionSearchIndex = {
  query: string;
  tokens: string[];
  matches: InSessionSearchMatch[];
  matchedMessageKeys: Set<string>;
};

export type HighlightSegment = {
  text: string;
  matched: boolean;
};

type CssHighlightRegistryLike = {
  set: (name: string, highlight: unknown) => void;
  delete: (name: string) => void;
};

type HighlightConstructorLike = new (...ranges: AbstractRange[]) => unknown;

function getCssHighlightApi(): {
  registry: CssHighlightRegistryLike;
  HighlightCtor: HighlightConstructorLike;
} | null {
  if (typeof globalThis === "undefined") {
    return null;
  }
  const cssObj = (globalThis as { CSS?: { highlights?: CssHighlightRegistryLike } }).CSS;
  const HighlightCtor = (globalThis as { Highlight?: HighlightConstructorLike }).Highlight;
  if (!cssObj?.highlights || typeof HighlightCtor !== "function") {
    return null;
  }
  return { registry: cssObj.highlights, HighlightCtor };
}

export function clearChatDomHighlights() {
  const api = getCssHighlightApi();
  if (!api) {
    return;
  }
  api.registry.delete(CHAT_SEARCH_HIGHLIGHT_NAME);
  api.registry.delete(CHAT_SEARCH_ACTIVE_HIGHLIGHT_NAME);
}

export function normalizeChatSearchQuery(query: string): string {
  return String(query || "").trim().replace(/\s+/g, " ");
}

export function splitChatSearchTokens(query: string): string[] {
  const normalized = normalizeChatSearchQuery(query);
  if (!normalized) {
    return [];
  }
  return normalized.split(" ").filter(Boolean).slice(0, MAX_SEARCH_TOKENS);
}

function isAbsoluteAttachmentPath(value: string): boolean {
  const trimmed = value.trim();
  return Boolean(
    trimmed.startsWith("/")
    || trimmed.startsWith("\\\\")
    || /^[a-zA-Z]:[\\/]/.test(trimmed),
  );
}

export function cleanSearchableChatText(role: ChatMessage["role"], rawText: string): string {
  const raw = String(rawText || "");
  if (!raw) {
    return "";
  }
  if (role === "user") {
    const kept: string[] = [];
    for (const line of raw.split(/\r?\n/)) {
      const matched = line.match(CHAT_ATTACHMENT_LINE_RE);
      if (matched?.[1] && isAbsoluteAttachmentPath(matched[1])) {
        continue;
      }
      kept.push(line);
    }
    return kept.join("\n").trim();
  }
  return raw.replace(PLAN_WRAPPER_TAG_RE, "").trim();
}

function findNonOverlappingOffsets(haystackLower: string, needleLower: string): Array<[number, number]> {
  const ranges: Array<[number, number]> = [];
  if (!haystackLower || !needleLower) {
    return ranges;
  }
  let cursor = 0;
  while (cursor <= haystackLower.length - needleLower.length) {
    const found = haystackLower.indexOf(needleLower, cursor);
    if (found < 0) {
      break;
    }
    ranges.push([found, found + needleLower.length]);
    cursor = found + Math.max(1, needleLower.length);
  }
  return ranges;
}

function mergeSortedRanges(ranges: Array<[number, number]>): Array<[number, number]> {
  if (ranges.length <= 1) {
    return ranges;
  }
  const sorted = [...ranges].sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  const merged: Array<[number, number]> = [sorted[0]];
  for (let i = 1; i < sorted.length; i += 1) {
    const [start, end] = sorted[i];
    const last = merged[merged.length - 1];
    if (start < last[1]) {
      last[1] = Math.max(last[1], end);
    } else {
      merged.push([start, end]);
    }
  }
  return merged;
}

export function findQueryMatchRanges(
  text: string,
  normalizedQuery: string,
  tokens: string[],
  options: { requireAllTokens?: boolean } = {},
): Array<[number, number]> {
  const requireAll = options.requireAllTokens ?? true;
  if (!text || !normalizedQuery) {
    return [];
  }
  const lower = text.toLowerCase();
  const phraseLower = normalizedQuery.toLowerCase();
  const phraseRanges = findNonOverlappingOffsets(lower, phraseLower);
  if (phraseRanges.length > 0 || tokens.length <= 1) {
    return phraseRanges;
  }
  const lowerTokens = tokens.map((tok) => tok.toLowerCase());
  if (requireAll && !lowerTokens.every((tok) => lower.includes(tok))) {
    return [];
  }
  const collected: Array<[number, number]> = [];
  for (const tok of lowerTokens) {
    collected.push(...findNonOverlappingOffsets(lower, tok));
  }
  return mergeSortedRanges(collected);
}

export function buildInSessionSearchMatches(
  items: readonly ChatMessage[],
  query: string,
  getMessageKey: (item: ChatMessage) => string,
): InSessionSearchIndex {
  const normalized = normalizeChatSearchQuery(query);
  const tokens = splitChatSearchTokens(normalized);
  const matches: InSessionSearchMatch[] = [];
  const matchedMessageKeys = new Set<string>();
  if (!normalized || tokens.length === 0) {
    return { query: "", tokens: [], matches, matchedMessageKeys };
  }

  for (let messageIndex = 0; messageIndex < items.length; messageIndex += 1) {
    const item = items[messageIndex];
    if (item.role !== "user" && item.role !== "assistant") {
      continue;
    }
    const key = getMessageKey(item);
    const displayedRaw = translatedMessageText(item);
    const displayedCleaned = cleanSearchableChatText(item.role, displayedRaw);
    const displayedRanges = findQueryMatchRanges(displayedCleaned, normalized, tokens);
    if (displayedRanges.length > 0) {
      matchedMessageKeys.add(key);
      for (let occ = 0; occ < displayedRanges.length; occ += 1) {
        matches.push({
          index: matches.length,
          messageIndex,
          messageId: item.id,
          messageClientStateKey: key,
          occurrenceInMessage: occ,
          matchedLayer: "displayed",
        });
      }
      continue;
    }

    const hasCompletedTranslation = item.translation?.status === "completed" && Boolean(item.translation.text?.trim());
    if (!hasCompletedTranslation) {
      continue;
    }
    const showingOriginal = item.translationView === "original";
    const alternateText = cleanSearchableChatText(
      item.role,
      showingOriginal ? (item.translation?.text || "") : item.text,
    );
    const alternateRanges = findQueryMatchRanges(alternateText, normalized, tokens);
    if (alternateRanges.length > 0) {
      matchedMessageKeys.add(key);
      matches.push({
        index: matches.length,
        messageIndex,
        messageId: item.id,
        messageClientStateKey: key,
        occurrenceInMessage: 0,
        matchedLayer: showingOriginal ? "translation" : "original",
      });
    }
  }

  return { query: normalized, tokens, matches, matchedMessageKeys };
}

export function highlightTextParts(text: string, query: string): HighlightSegment[] {
  const source = String(text || "");
  if (!source) {
    return [];
  }
  const normalized = normalizeChatSearchQuery(query);
  const tokens = splitChatSearchTokens(normalized);
  if (!normalized || tokens.length === 0) {
    return [{ text: source, matched: false }];
  }
  const ranges = findQueryMatchRanges(source, normalized, tokens, { requireAllTokens: false });
  if (ranges.length === 0) {
    return [{ text: source, matched: false }];
  }
  const segments: HighlightSegment[] = [];
  let cursor = 0;
  for (const [start, end] of ranges) {
    if (start > cursor) {
      segments.push({ text: source.slice(cursor, start), matched: false });
    }
    segments.push({ text: source.slice(start, end), matched: true });
    cursor = end;
  }
  if (cursor < source.length) {
    segments.push({ text: source.slice(cursor), matched: false });
  }
  return segments;
}

function collectRowTextRanges(row: HTMLElement, normalizedQuery: string, tokens: string[]): Range[] {
  if (typeof document === "undefined") {
    return [];
  }
  const textNodes: Array<{ node: Text; start: number; end: number }> = [];
  let combined = "";
  const walker = document.createTreeWalker(row, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      const parent = node.parentElement;
      if (!parent || parent.closest(IGNORED_DOM_ANCESTOR_SELECTOR)) {
        return NodeFilter.FILTER_REJECT;
      }
      if (!node.nodeValue) {
        return NodeFilter.FILTER_SKIP;
      }
      return NodeFilter.FILTER_ACCEPT;
    },
  });

  let current = walker.nextNode();
  while (current) {
    const textNode = current as Text;
    const val = textNode.nodeValue || "";
    const start = combined.length;
    combined += val;
    textNodes.push({ node: textNode, start, end: combined.length });
    current = walker.nextNode();
  }

  if (!combined || textNodes.length === 0) {
    return [];
  }

  const charRanges = findQueryMatchRanges(combined, normalizedQuery, tokens, { requireAllTokens: false });
  if (charRanges.length === 0) {
    return [];
  }

  const domRanges: Range[] = [];
  let nodeCursor = 0;
  for (const [matchStart, matchEnd] of charRanges) {
    while (nodeCursor < textNodes.length && textNodes[nodeCursor].end <= matchStart) {
      nodeCursor += 1;
    }
    const startEntry = textNodes[nodeCursor];
    if (!startEntry) {
      break;
    }
    let endIndex = nodeCursor;
    while (endIndex + 1 < textNodes.length && textNodes[endIndex].end < matchEnd) {
      endIndex += 1;
    }
    const endEntry = textNodes[endIndex];
    if (!endEntry) {
      continue;
    }
    try {
      const range = document.createRange();
      range.setStart(startEntry.node, Math.max(0, matchStart - startEntry.start));
      range.setEnd(endEntry.node, Math.min(endEntry.node.length, matchEnd - endEntry.start));
      domRanges.push(range);
    } catch {
      // Ignore transient detached DOM nodes during virtual scroll or streaming updates.
    }
  }
  return domRanges;
}

export function applyChatDomHighlights(
  container: HTMLElement | null,
  query: string,
  activeMessageKey: string,
  activeOccurrenceInMessage: number,
): Range | null {
  const normalized = normalizeChatSearchQuery(query);
  const tokens = splitChatSearchTokens(normalized);
  if (!container || !normalized || tokens.length === 0) {
    clearChatDomHighlights();
    return null;
  }

  const rows = container.querySelectorAll<HTMLElement>("[data-testid='chat-message-row']");
  const inactiveRanges: Range[] = [];
  let activeRange: Range | null = null;

  rows.forEach((row) => {
    const anchor = row.querySelector<HTMLElement>("[data-message-key]");
    const rowKey = anchor?.dataset.messageKey || "";
    const rowRanges = collectRowTextRanges(row, normalized, tokens);
    if (rowRanges.length === 0) {
      return;
    }
    if (rowKey && rowKey === activeMessageKey) {
      const chosenIndex = Math.max(0, Math.min(activeOccurrenceInMessage, rowRanges.length - 1));
      rowRanges.forEach((range, idx) => {
        if (idx === chosenIndex) {
          activeRange = range;
        } else {
          inactiveRanges.push(range);
        }
      });
    } else {
      inactiveRanges.push(...rowRanges);
    }
  });

  const api = getCssHighlightApi();
  if (api) {
    if (inactiveRanges.length > 0) {
      api.registry.set(CHAT_SEARCH_HIGHLIGHT_NAME, new api.HighlightCtor(...inactiveRanges));
    } else {
      api.registry.delete(CHAT_SEARCH_HIGHLIGHT_NAME);
    }
    if (activeRange) {
      api.registry.set(CHAT_SEARCH_ACTIVE_HIGHLIGHT_NAME, new api.HighlightCtor(activeRange));
    } else {
      api.registry.delete(CHAT_SEARCH_ACTIVE_HIGHLIGHT_NAME);
    }
  }

  return activeRange;
}
