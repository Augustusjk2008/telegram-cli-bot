import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChatScreen } from "../screens/ChatScreen";
import { MockWebBotClient } from "../services/mockWebBotClient";
import { RealWebBotClient } from "../services/realWebBotClient";
import type { ChatMessage, ConversationSearchResult, ConversationSummary } from "../services/types";
import { buildInSessionSearchMatches, highlightTextParts } from "../utils/chatSearch";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

function buildTurnMessages(turnNum: number, userText: string, assistantText: string, conversationId = "conv-main-1"): ChatMessage[] {
  return [
    {
      id: `u-${turnNum}`,
      turnId: `t-${turnNum}`,
      conversationId,
      role: "user",
      text: userText,
      state: "done",
      createdAt: `2026-12-01T00:0${turnNum}:00Z`,
    },
    {
      id: `a-${turnNum}`,
      turnId: `t-${turnNum}`,
      conversationId,
      role: "assistant",
      text: assistantText,
      state: "done",
      createdAt: `2026-12-01T00:0${turnNum}:30Z`,
    },
  ];
}

describe("chatSearch utilities", () => {
  it("strips hidden attachment paths, detects alternate translation layers, and splits highlight parts", () => {
    const messages: ChatMessage[] = [
      {
        id: "m1",
        role: "user",
        text: "请检查日志\nAttachment path: C:\\Users\\secret_dir\\trace.png",
        state: "done",
        createdAt: "2026-12-01T00:00:00Z",
      },
      {
        id: "m2",
        role: "assistant",
        text: "Connection pool exhausted under burst traffic.",
        translation: {
          status: "completed",
          target_language: "zh-Hans",
          source_digest: "d1",
          text: "突发流量下连接池耗尽。",
        },
        state: "done",
        createdAt: "2026-12-01T00:00:30Z",
      },
    ];

    expect(buildInSessionSearchMatches(messages, "secret_dir", (m) => m.id).matches).toEqual([]);

    const originalLayer = buildInSessionSearchMatches(messages, "exhausted", (m) => m.id);
    expect(originalLayer.matches).toHaveLength(1);
    expect(originalLayer.matches[0]).toMatchObject({
      messageId: "m2",
      matchedLayer: "original",
    });

    const displayedLayer = buildInSessionSearchMatches(messages, "连接池耗尽", (m) => m.id);
    expect(displayedLayer.matches).toHaveLength(1);
    expect(displayedLayer.matches[0]).toMatchObject({
      messageId: "m2",
      matchedLayer: "displayed",
    });

    expect(highlightTextParts("排查 Redis 连接池超时", "redis 超时")).toEqual([
      { text: "排查 ", matched: false },
      { text: "Redis", matched: true },
      { text: " 连接池", matched: false },
      { text: "超时", matched: true },
    ]);
  });

  it("routes searchConversations to the Bot-level endpoint even from a bound named session client", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      Response.json({
        ok: true,
        data: {
          query: "canary",
          items: [
            {
              session_id: "ses_review",
              session_title: "架构评审",
              agent_id: "@ses_review",
              conversation_id: "conv-2",
              conversation_title: "发布检查",
              conversation_active: false,
              pinned: false,
              message_id: "msg-9",
              turn_id: "turn-9",
              role: "assistant",
              match_source: "content",
              title_matched: false,
              snippet: "canary 灰度通过",
              conversation_match_count: 2,
              created_at: "2026-12-10T01:00:00Z",
              updated_at: "2026-12-10T01:00:00Z",
            },
          ],
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const client = new RealWebBotClient().forChatSession("main", "ses_review");
    const result = await client.searchConversations!("main", "canary", { sessionId: "ses_review" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/bots/main/conversations/search?q=canary&limit=50&session_id=ses_review");
    expect(result.items[0]).toMatchObject({
      sessionId: "ses_review",
      sessionTitle: "架构评审",
      conversationId: "conv-2",
      messageId: "msg-9",
      conversationMatchCount: 2,
    });
  });
});

describe("ChatScreen in-session and cross-session global search", () => {
  it("unfolds older turns and steps across matches during in-session search", async () => {
    const user = userEvent.setup();
    const client = new MockWebBotClient();
    const fourTurns: ChatMessage[] = [
      ...buildTurnMessages(1, "第一轮关于 needle-token 的背景", "第一轮结论：先压测 needle-token 阈值"),
      ...buildTurnMessages(2, "第二轮常规重构", "第二轮完成"),
      ...buildTurnMessages(3, "第三轮日志清理", "第三轮完成"),
      ...buildTurnMessages(4, "第四轮收尾", "第四轮全部通过"),
    ];
    vi.spyOn(client, "listMessages").mockResolvedValue({
      items: fourTurns,
      revision: 4,
    });
    vi.spyOn(client, "listConversations").mockResolvedValue({
      activeConversationId: "conv-main-1",
      items: [
        {
          id: "conv-main-1",
          title: "性能压测",
          lastMessagePreview: "第四轮全部通过",
          messageCount: 8,
          pinned: false,
          active: true,
          status: "active",
          botAlias: "main",
          cliType: "codex",
          workingDir: "/workspace",
          createdAt: "2026-12-01T00:01:00Z",
          updatedAt: "2026-12-01T00:04:30Z",
        },
      ],
    });

    render(<ChatScreen botAlias="main" client={client} />);
    await screen.findByText("第四轮全部通过");
    // Turn 1 is initially folded out of the DOM because CHAT_INITIAL_VISIBLE_TURNS === 2.
    expect(screen.queryByText(/先压测 needle-token 阈值/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "会话内搜索" }));
    const input = screen.getByRole("textbox", { name: "在当前会话中搜索" });
    await user.type(input, "needle-token");

    await waitFor(() => {
      expect(screen.getByTestId("chat-in-session-search-count")).toHaveTextContent("2 / 2");
    });
    // Older turn 1 is automatically unfolded and mounted into the DOM!
    expect(await screen.findByText(/先压测 needle-token 阈值/)).toBeInTheDocument();

    const activeRowAfterType = document.querySelector("[data-testid='chat-message-row'][data-search-active='true']");
    expect(activeRowAfterType?.querySelector("[data-message-id='a-1']")).toBeTruthy();

    fireEvent.keyDown(input, { key: "Enter", shiftKey: true });
    await waitFor(() => {
      expect(screen.getByTestId("chat-in-session-search-count")).toHaveTextContent("1 / 2");
    });
    const activeRowAfterPrev = document.querySelector("[data-testid='chat-message-row'][data-search-active='true']");
    expect(activeRowAfterPrev?.querySelector("[data-message-id='u-1']")).toBeTruthy();

    // Escalate from in-session search bar directly into cross-session Global Search with the same query!
    await user.click(screen.getByRole("button", { name: "跨会话搜索" }));
    const escalatedGlobalInput = await screen.findByRole("textbox", { name: "跨会话搜索" });
    expect(escalatedGlobalInput).toHaveValue("needle-token");
  });

  it("searches across sessions of the current Bot and jumps into another named Agent conversation", async () => {
    const user = userEvent.setup();
    const client = new MockWebBotClient();
    const named = await client.createChatSession("main", "架构评审", "claude");

    const namedClient = client.forChatSession("main", named.id);
    const targetConv: ConversationSummary = {
      id: "conv-review-archived-topic",
      title: "跨会话缓存设计",
      lastMessagePreview: "最终采用双层布隆过滤器（bloom-shield）",
      messageCount: 6,
      pinned: false,
      active: false,
      status: "active",
      botAlias: "main",
      cliType: "claude",
      workingDir: "/workspace",
      createdAt: "2026-12-02T00:01:00Z",
      updatedAt: "2026-12-02T00:03:30Z",
    };
    const activeNamedConv: ConversationSummary = {
      ...targetConv,
      id: "conv-review-current",
      title: "当前空谈",
      lastMessagePreview: "当前最新对话",
      active: true,
    };
    const targetMessages: ChatMessage[] = [
      ...buildTurnMessages(1, "怎么防缓存穿透？", "核心方案：引入双层布隆过滤器（bloom-shield）。", targetConv.id),
      ...buildTurnMessages(2, "误判率怎么设？", "建议 0.1%。", targetConv.id),
      ...buildTurnMessages(3, "内存开销？", "约 12MB。", targetConv.id),
    ];

    vi.spyOn(namedClient, "listMessages").mockResolvedValue({
      items: buildTurnMessages(1, "你好", "当前最新对话", activeNamedConv.id),
      revision: 1,
    });
    vi.spyOn(namedClient, "listConversations").mockResolvedValue({
      activeConversationId: activeNamedConv.id,
      items: [activeNamedConv, targetConv],
    });
    const selectSpy = vi.spyOn(namedClient, "selectConversation").mockResolvedValue({
      conversation: { ...targetConv, active: true },
      messages: targetMessages,
    });

    const searchSpy = vi.spyOn(client, "searchConversations").mockImplementation(
      async (_alias, query): Promise<ConversationSearchResult> => ({
        query,
        items: [
          {
            sessionId: named.id,
            sessionTitle: "架构评审",
            agentId: `@${named.id}`,
            conversationId: targetConv.id,
            conversationTitle: targetConv.title,
            conversationActive: false,
            pinned: false,
            messageId: "a-1",
            turnId: "t-1",
            role: "assistant",
            matchSource: "content",
            titleMatched: false,
            snippet: "核心方案：引入双层布隆过滤器（bloom-shield）。",
            conversationMatchCount: 1,
            createdAt: "2026-12-02T00:01:30Z",
            updatedAt: "2026-12-02T00:03:30Z",
          },
        ],
      }),
    );

    render(<ChatScreen botAlias="main" client={client} />);
    await waitFor(() => {
      expect(screen.getByRole("combobox", { name: "当前 Agent" })).toHaveValue("main");
    });

    // Press Ctrl+K to open Global Cross-Session Search directly.
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const globalInput = await screen.findByRole("textbox", { name: "跨会话搜索" });
    await user.type(globalInput, "bloom-shield");

    await waitFor(() => {
      expect(searchSpy).toHaveBeenCalledWith("main", "bloom-shield", { sessionId: "", limit: 50 });
    });

    const hitButton = await screen.findByTestId("conversation-global-search-hit");
    expect(hitButton).toHaveTextContent("架构评审");
    expect(hitButton).toHaveTextContent("跨会话缓存设计");

    await user.click(hitButton);

    // Automatically switches Agent session to `named.id`, selects `targetConv.id`, unfolds turn 1, and highlights `a-1`!
    await waitFor(() => {
      expect(screen.getByRole("combobox", { name: "当前 Agent" })).toHaveValue(named.id);
    });
    await waitFor(() => {
      expect(selectSpy).toHaveBeenCalledWith("main", targetConv.id);
    });
    expect(await screen.findByText(/引入双层布隆过滤器（bloom-shield）/)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByTestId("chat-in-session-search-count")).toHaveTextContent("1 / 1");
      const activeRow = document.querySelector("[data-testid='chat-message-row'][data-search-active='true']");
      expect(activeRow?.querySelector("[data-message-id='a-1']")).toBeTruthy();
    });
  });
});
