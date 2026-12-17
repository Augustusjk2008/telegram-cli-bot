import { expect, test } from "@playwright/test";

test.skip(!process.env.PLAYWRIGHT_BASE_URL, "Requires a user-started service serving the built frontend");

// Regression: TUIs such as Codex CLI send DECRQM (`CSI Ps $ p`) on startup. A minifier bug in the
// production bundle once made xterm's requestMode throw, which froze all later terminal output.
test("terminal answers DECRQM queries and keeps rendering the output that follows", async ({ page }) => {
  const pageErrors: string[] = [];
  const inputs: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.addInitScript(() => {
    localStorage.setItem("web-terminal-tabs:v1", JSON.stringify([{
      id: "qa-terminal", ownerId: "qa-owner", title: "QA", cwd: "/repo", shell: "auto", sourceBotAlias: "main",
    }]));
  });
  await page.routeWebSocket("**/*", (socket) => {
    if (!new URL(socket.url()).pathname.endsWith("/terminal/ws")) return socket.close();
    socket.onMessage((message) => {
      if (typeof message !== "string") return;
      if (!message.includes("protocol_version")) {
        inputs.push(message);
        return;
      }
      socket.send(JSON.stringify({ pty_mode: true }));
      socket.send("\x1b[8$p\x1b[?2026$pafter-mode-query\r\n");
    });
  });
  const bot = { alias: "main", name: "main", cli_type: "codex", status: "running", working_dir: "/repo" };
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname.split("/api/")[1];
    let data: unknown = {};
    if (path === "auth/me") data = {
      is_logged_in: true, username: "terminal-qa", account_id: "terminal-qa", role: "member", current_bot_alias: "main",
      capabilities: ["view_bots", "view_bot_status", "view_file_tree", "read_file_content", "view_chat_history", "terminal_exec"],
    };
    else if (path === "bots") data = [bot];
    else if (path === "bots/main") data = { bot, session: { working_dir: "/repo", is_processing: false }, agents: [{ id: "main", name: "main" }] };
    else if (path === "terminal/session") data = { started: true, pty_mode: true, cwd: "/repo" };
    else if (path.endsWith("/ls")) data = { working_dir: "/repo", entries: [] };
    else if (path.endsWith("/pwd")) data = { working_dir: "/repo" };
    else if (path.endsWith("/history") || path.endsWith("/history/delta")) data = { items: [], revision: 0, reset: false };
    else if (path.endsWith("/conversations")) data = { items: [], active_conversation_id: "" };
    else if (path.endsWith("/agents")) data = { items: [{ id: "main", name: "main" }], active_agent_id: "main" };
    else if (path === "announcements" || path.endsWith("/favorites")) data = { items: [] };
    else if (path.endsWith("/terminal-actions/config")) data = { schemaVersion: 1, actions: [], errors: [], runtimePlatform: "linux" };
    await route.fulfill({ json: { ok: true, data } });
  });
  await page.setViewportSize({ width: 1680, height: 1000 });
  await page.goto("./");

  await expect(page.locator(".xterm-rows > div").filter({ hasText: "after-mode-query" })).toBeVisible();
  await expect.poll(() => inputs.join("")).toContain("\x1b[8;0$y");
  expect(inputs.join("")).toContain("\x1b[?2026;2$y");
  expect(pageErrors).toEqual([]);
});
