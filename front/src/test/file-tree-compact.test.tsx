import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MockWebBotClient } from "../services/mockWebBotClient";
import type { FileEntry } from "../services/types";
import { PersistentTerminalProvider } from "../terminal/PersistentTerminalProvider";
import { DesktopWorkbench } from "../workbench/DesktopWorkbench";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

function renderWorkbench(listings: Record<string, FileEntry[]>, props: { canBrowseExternalPaths?: boolean } = {}) {
  const client = new MockWebBotClient();
  const list = vi.spyOn(client, "listFiles").mockImplementation(async (_alias, path) => ({
    workingDir: path || "/workspace",
    entries: listings[path || "/workspace"] || [],
  }));
  render(
    <PersistentTerminalProvider client={client}>
      <DesktopWorkbench botAlias="main" client={client} {...props} />
    </PersistentTerminalProvider>,
  );
  return { client, list };
}

test("a listed single-child chain is one row that opens its innermost directory", async () => {
  const { list } = renderWorkbench({
    "/workspace": [
      { name: "java", isDir: true, childCount: 1, compactChain: [{ name: "com", childCount: 1 }, { name: "acme", childCount: 2 }] },
      { name: "README.md", isDir: false },
    ],
    "/workspace/java/com/acme": [{ name: "Main.java", isDir: false }, { name: "Util.java", isDir: false }],
  });

  const row = await screen.findByRole("button", { name: "展开 java/com/acme" });
  expect(row).toHaveTextContent("java/com/acme");
  expect(screen.queryByRole("button", { name: "展开 java" })).not.toBeInTheDocument();
  list.mockClear();

  fireEvent.click(row);
  expect(await screen.findByRole("button", { name: "打开 java/com/acme/Main.java" })).toBeInTheDocument();
  expect(list.mock.calls.map((call) => call[1])).toEqual(["/workspace/java/com/acme"]);

  // Each name stays reachable: a right click on an outer name acts on that directory.
  fireEvent.contextMenu(screen.getByText("com"));
  fireEvent.click(await screen.findByRole("button", { name: "改名" }));
  expect(await screen.findByLabelText("名称")).toHaveValue("com");
});

test("compact rows can be switched off and .git stays hidden until asked for", async () => {
  renderWorkbench({
    "/workspace": [
      { name: ".git", isDir: true, childCount: 9 },
      { name: "java", isDir: true, childCount: 1, compactChain: [{ name: "com", childCount: 3 }] },
    ],
  });

  await screen.findByRole("button", { name: "展开 java/com" });
  expect(screen.queryByRole("button", { name: "展开 .git" })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "更多文件操作" }));
  fireEvent.click(screen.getByRole("menuitemcheckbox", { name: "显示 .git" }));
  expect(await screen.findByRole("button", { name: "展开 .git" })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "更多文件操作" }));
  fireEvent.click(screen.getByRole("menuitemcheckbox", { name: "合并单一子文件夹" }));
  expect(await screen.findByRole("button", { name: "展开 java" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "展开 java/com" })).not.toBeInTheDocument();
});

test("the path jump bar opens from the menu and closes after a jump", async () => {
  const { client, list } = renderWorkbench(
    { "/workspace": [{ name: "README.md", isDir: false }], "/srv/data": [{ name: "notes.txt", isDir: false }] },
    { canBrowseExternalPaths: true },
  );
  vi.spyOn(client, "revealFileTreePath").mockRejectedValue(new Error("unused"));

  await screen.findByRole("button", { name: "打开 README.md" });
  expect(screen.queryByLabelText("跳转到绝对目录")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "更多文件操作" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "跳转到路径…" }));
  const input = screen.getByLabelText("跳转到绝对目录");
  expect(input).toHaveFocus();

  fireEvent.change(input, { target: { value: "/srv/data" } });
  fireEvent.click(screen.getByRole("button", { name: "跳转" }));
  await waitFor(() => expect(list).toHaveBeenCalledWith("main", "/srv/data", expect.anything()));
  await waitFor(() => expect(screen.queryByLabelText("跳转到绝对目录")).not.toBeInTheDocument());
});

test("opening a chat attachment opens the file without moving the file tree", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "listFiles").mockImplementation(async (_alias, path) => ({
    workingDir: path || "/workspace",
    entries: [{ name: "README.md", isDir: false }],
  }));
  const reveal = vi.spyOn(client, "revealFileTreePath");
  const resolveTarget = vi.spyOn(client, "resolveFileOpenTarget");
  render(
    <PersistentTerminalProvider client={client}>
      <DesktopWorkbench
        botAlias="main"
        client={client}
        chatPaneContent={({ requestOpenFile }) => (
          <button type="button" onClick={() => requestOpenFile("/workspace/.tcb/uploads/notes.txt")}>附件</button>
        )}
      />
    </PersistentTerminalProvider>,
  );

  await screen.findByRole("button", { name: "打开 README.md" });
  fireEvent.click(screen.getByRole("button", { name: "附件" }));

  await waitFor(() => expect(resolveTarget).toHaveBeenCalledWith("main", "/workspace/.tcb/uploads/notes.txt"));
  expect(await screen.findAllByText("notes.txt")).not.toHaveLength(0);
  expect(reveal).not.toHaveBeenCalled();
});

test("a chat link opens a file type a plugin claims in that plugin, while HTML and plain files keep the preview", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "listFiles").mockImplementation(async (_alias, path) => ({
    workingDir: path || "/workspace",
    entries: [{ name: "README.md", isDir: false }],
  }));
  const video = "reviews/door.mp4";
  const resolveTarget = vi.spyOn(client, "resolveFileOpenTarget").mockImplementation(async (_alias, path) => (
    path === video
      ? { kind: "plugin_view", pluginId: "media-player", viewId: "player", title: "door.mp4", input: { path } }
      : { kind: "file" }
  ));
  const openView = vi.spyOn(client, "openPluginView").mockResolvedValue({
    pluginId: "media-player", viewId: "player", title: "door.mp4", renderer: "media", mode: "snapshot",
    payload: { path: video, mediaType: "video" },
  });
  const readFile = vi.spyOn(client, "readFile");
  const createHtmlPreview = vi.spyOn(client, "createHtmlPreview");
  render(
    <PersistentTerminalProvider client={client}>
      <DesktopWorkbench
        botAlias="main"
        client={client}
        chatPaneContent={({ requestPreview }) => (
          <>
            <button type="button" onClick={() => requestPreview(video)}>视频</button>
            <button type="button" onClick={() => requestPreview("README.md")}>说明</button>
            <button type="button" onClick={() => requestPreview("reviews/compare.html")}>对比</button>
          </>
        )}
      />
    </PersistentTerminalProvider>,
  );

  await screen.findByRole("button", { name: "打开 README.md" });
  fireEvent.click(screen.getByRole("button", { name: "视频" }));
  expect(await screen.findByTestId("plugin-video")).toBeInTheDocument();
  expect(openView).toHaveBeenCalledWith("main", "media-player", "player", { path: video });
  expect(readFile).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "说明" }));
  await waitFor(() => expect(readFile).toHaveBeenCalledWith("main", "README.md"));
  fireEvent.click(screen.getByRole("button", { name: "对比" }));
  await waitFor(() => expect(createHtmlPreview).toHaveBeenCalled());
  expect(resolveTarget.mock.calls.map((call) => call[1])).toEqual([video, "README.md"]);
  expect(openView).toHaveBeenCalledTimes(1);
});
