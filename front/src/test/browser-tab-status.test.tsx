import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BrowserTabStatus, describeBrowserTab } from "../app/BrowserTabStatus";
import type { BotSummary, ChatSyncEvent } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { withPublicBase } from "../utils/publicBase";

function bot(alias: string, fields: Partial<BotSummary> = {}): BotSummary {
  return { alias, cliType: "codex", status: "running", workingDir: "/w", lastActiveText: "", ...fields };
}

const BEFORE = "2026-12-23T01:00:00+00:00";
const AFTER = "2026-12-23T01:05:00+00:00";

describe("browser tab", () => {
  it("puts the page's own Bot first and keeps the page's name for others", () => {
    const [main, docs, web] = [bot("main"), bot("docs", { displayName: "文档" }), bot("web")];
    const page = { title: "main", botAlias: "main" };
    expect(describeBrowserTab(page, [], [])).toEqual({ status: "idle", title: "main - Orbit Safe Claw" });
    expect(describeBrowserTab(page, [main, docs], [])).toEqual({ status: "running", title: "运行中 · main - Orbit Safe Claw" });
    expect(describeBrowserTab(page, [docs], []).title).toBe("main · 文档 运行中 - Orbit Safe Claw");
    expect(describeBrowserTab({ title: "管理中心" }, [docs, web], []).title).toBe("管理中心 · 2 个智能体运行中 - Orbit Safe Claw");
    // A finished answer is news, even while other agents are still at work.
    expect(describeBrowserTab(page, [docs], [main])).toEqual({ status: "done", title: "已完成 · main - Orbit Safe Claw" });
  });

  describe("while the app runs", () => {
    let listeners: Array<(event: ChatSyncEvent) => void>;
    let bots: BotSummary[];
    let favicon: HTMLLinkElement;
    let presence: { visible: boolean; focused: boolean };
    const icon = () => favicon.getAttribute("href");

    beforeEach(() => {
      vi.useFakeTimers();
      listeners = [];
      presence = { visible: true, focused: true };
      vi.spyOn(document, "visibilityState", "get").mockImplementation(() => presence.visible ? "visible" : "hidden");
      vi.spyOn(document, "hasFocus").mockImplementation(() => presence.focused);
      favicon = document.createElement("link");
      favicon.dataset.themeFavicon = "";
      document.head.append(favicon);
    });

    afterEach(() => {
      favicon.remove();
      vi.restoreAllMocks();
      vi.useRealTimers();
    });

    const client = {
      listBots: vi.fn(async () => bots),
      subscribeChatSync: (listener: (event: ChatSyncEvent) => void) => {
        listeners.push(listener);
        return () => { listeners = listeners.filter((item) => item !== listener); };
      },
    } as unknown as WebBotClient;

    const view = (unreadBots: string[] = []) => (
      <BrowserTabStatus client={client} page={{ title: "main", botAlias: "main" }} bots={bots} unreadBots={unreadBots} />
    );

    async function hint(reason: "turn_started" | "turn_finished", next: BotSummary[]) {
      bots = next;
      await act(async () => {
        listeners.forEach((listener) => listener({ type: "change", botAlias: next[0].alias, agentId: "main", reason }));
        await vi.advanceTimersByTimeAsync(200);
      });
    }

    async function leave(change: Partial<typeof presence>) {
      Object.assign(presence, change);
      await act(async () => { window.dispatchEvent(new Event(presence.focused ? "focus" : "blur")); });
    }

    it("follows a turn behind another tab until the page is looked at again", async () => {
      bots = [bot("main", { lastAnswerTerminalAt: BEFORE })];
      render(view());
      await act(async () => { await vi.advanceTimersByTimeAsync(200); });
      expect(document.title).toBe("main - Orbit Safe Claw");

      await leave({ visible: false, focused: false });
      await hint("turn_started", [bot("main", { status: "busy", lastAnswerTerminalAt: BEFORE })]);
      expect(document.title).toBe("运行中 · main - Orbit Safe Claw");
      expect(icon()).toBe(withPublicBase("/assets/app-logo-classic-running.svg"));

      // Scheduled turns and cluster follow-ups end like this: with a hint, but no unread marker.
      await hint("turn_finished", [bot("main", { lastAnswerTerminalAt: AFTER })]);
      expect(document.title).toBe("已完成 · main - Orbit Safe Claw");
      expect(icon()).toBe(withPublicBase("/assets/app-logo-classic-done.svg"));

      await leave({ visible: true, focused: true });
      expect(document.title).toBe("main - Orbit Safe Claw");
      expect(icon()).toBe(withPublicBase("/assets/app-logo-classic.svg"));
      // The same answer is not news again after the next absence.
      await leave({ focused: false });
      expect(document.title).toBe("main - Orbit Safe Claw");
    });

    it("drops the news once the answer was read on another device", async () => {
      bots = [bot("main", { lastAnswerTerminalAt: BEFORE })];
      const page = render(view());
      await act(async () => { await vi.advanceTimersByTimeAsync(200); });
      await leave({ visible: false, focused: false });
      await hint("turn_finished", [bot("main", { lastAnswerTerminalAt: AFTER })]);
      page.rerender(view(["main"]));
      expect(document.title).toContain("已完成");
      page.rerender(view([]));
      expect(document.title).toBe("main - Orbit Safe Claw");
    });

    it("notices the end of a turn whose hint was lost", async () => {
      bots = [bot("main", { status: "busy" })];
      render(view());
      await act(async () => { await vi.advanceTimersByTimeAsync(200); });
      expect(document.title).toContain("运行中");
      bots = [bot("main")];
      await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
      expect(document.title).toBe("main - Orbit Safe Claw");
    });
  });
});
