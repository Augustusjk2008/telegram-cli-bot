import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { BotListScreen } from "../screens/BotListScreen";
import { draftFromBot } from "../screens/botManagerModel";
import { useBotManager } from "../screens/useBotManager";
import { RemoteConnectionForm } from "../components/RemoteConnectionForm";
import { RemoteSshMenu } from "../components/RemoteSshMenu";
import { FilesScreen } from "../screens/FilesScreen";
import type { MobileFilePreviewRequest } from "../hooks/useMobileFilePreview";
import { MockWebBotClient } from "../services/mockWebBotClient";
import { RealWebBotClient } from "../services/realWebBotClient";
import { WebApiClientError, type BotSummary, type RemoteWorkspace } from "../services/types";
import { PersistentTerminalProvider, usePersistentTerminal } from "../terminal/PersistentTerminalProvider";
import { readTerminalTabs } from "../terminal/terminalStorage";
import { DesktopWorkbench } from "../workbench/DesktopWorkbench";
import { RemoteWorkspacePicker } from "../components/RemoteWorkspacePicker";
import { joinRemotePath, normalizeRemotePath, parentRemotePath, relativeRemotePath } from "../services/remoteWorkspace";
import { resolveMarkdownImagePath, resolvePreviewFilePath } from "../utils/fileLinks";
import { useEditorTabs } from "../workbench/useEditorTabs";
import { useFileTree } from "../workbench/useFileTree";

const remote: RemoteWorkspace = { connectionId: "ssh-1", host: "linux.test", port: 22, username: "dev", root: "/home/dev", hostKeyFingerprint: "SHA256:abc" };
const wire = { connection_id: "ssh-1", host: "linux.test", port: 22, username: "dev", root: "/srv/project", host_key_fingerprint: "SHA256:abc", key_filename: "C:/keys/id_ed25519" };
const rawBot = { alias: "remote", cli_type: "codex", status: "running", working_dir: "C:/control/remote", remote_workspace: wire };
const windowsRemote: RemoteWorkspace = { ...remote, platform: "windows", host: "windows.test", root: "/C:/Users/dev" };
const ok = (data: unknown) => ({ ok: true, json: async () => ({ ok: true, data }) });

beforeEach(() => localStorage.clear());
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

test("existing remote workspace can browse a new root or connect to a different SSH address", async () => {
  const client = new MockWebBotClient();
  const reconnected = { ...remote, connectionId: "ssh-2" };
  const next = { ...remote, connectionId: "ssh-3", host: "new.test", root: "/srv" };
  vi.spyOn(client, "listRemoteDirectories").mockImplementation(async (_id, path) => ({ workingDir: path, entries: [] }));
  const connect = vi.spyOn(client, "connectRemote").mockResolvedValueOnce(reconnected).mockResolvedValueOnce(next);
  const pick = vi.fn();
  render(<RemoteWorkspacePicker client={client} initial={remote} onPick={pick} />);
  expect(screen.getByLabelText("SSH 主机")).toHaveValue("linux.test");
  fireEvent.change(screen.getByLabelText("SSH 密码"), { target: { value: "fresh" } });
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(screen.getByLabelText("远程目录路径")).toHaveValue(remote.root));
  fireEvent.change(screen.getByLabelText("远程目录路径"), { target: { value: "/home/other" } });
  fireEvent.click(screen.getByRole("button", { name: "打开" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "选择此远程工作目录" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "选择此远程工作目录" }));
  expect(pick).toHaveBeenCalledWith(expect.objectContaining({ connectionId: "ssh-2", root: "/home/other" }));

  fireEvent.click(screen.getByRole("button", { name: "更换 SSH 地址" }));
  fireEvent.change(screen.getByLabelText("SSH 主机"), { target: { value: "new.test" } });
  fireEvent.change(screen.getByLabelText("SSH 密码"), { target: { value: "fresh" } });
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(connect).toHaveBeenCalledWith(expect.objectContaining({ host: "new.test", password: "fresh" }), undefined));
  await waitFor(() => expect(screen.getByLabelText("远程目录路径")).toHaveValue("/srv"));
  await waitFor(() => expect(screen.getByRole("button", { name: "选择此远程工作目录" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "选择此远程工作目录" }));
  expect(pick).toHaveBeenLastCalledWith(expect.objectContaining({ connectionId: "ssh-3", host: "new.test", root: "/srv" }));
});

test("saving a changed remote workspace sends its connection and root through the workdir update", async () => {
  const bot: BotSummary = { alias: "remote", cliType: "codex", cliPath: "codex", status: "running", workingDir: "C:/control/remote", remoteWorkspace: remote, lastActiveText: "" };
  const next = { ...remote, connectionId: "ssh-2", host: "new.test", root: "/srv/project" };
  const client = new MockWebBotClient();
  vi.spyOn(client, "listBots").mockResolvedValue([bot]);
  const update = vi.spyOn(client, "updateBotWorkdir").mockResolvedValue({ ...bot, remoteWorkspace: next });
  const { result } = renderHook(() => useBotManager({ client }));
  await waitFor(() => expect(result.current.loading).toBe(false));
  await act(async () => {
    expect(await result.current.saveBotEdits(bot, { ...draftFromBot(bot), remoteWorkspace: next })).toMatchObject({ ok: true });
  });
  expect(update).toHaveBeenCalledWith("remote", bot.workingDir, { remoteWorkspace: next });
});

test("remote workdir update serializes the selected connection without SSH credentials", async () => {
  const fetch = vi.fn().mockResolvedValue(ok({ bot: rawBot }));
  vi.stubGlobal("fetch", fetch);
  await new RealWebBotClient().updateBotWorkdir("remote", "C:/control/remote", {
    remoteWorkspace: { connectionId: "ssh-2", root: "/srv/project" }, forceReset: true,
  });
  expect(JSON.parse(fetch.mock.lastCall![1].body)).toEqual({
    working_dir: "C:/control/remote", force_reset: true,
    remote_workspace: { connection_id: "ssh-2", root: "/srv/project" },
  });
});

test("remote create requires explicit host key trust and a chosen directory, without local workingDir or secrets", async () => {
  const selectedRoot = "/srv/project";
  const client = new MockWebBotClient();
  const connect = vi.spyOn(client, "connectRemote").mockRejectedValueOnce(new WebApiClientError("Unknown host", { code: "remote_host_key_unknown", status: 409, data: { fingerprint: remote.hostKeyFingerprint } })).mockResolvedValue(remote);
  const browse = vi.spyOn(client, "listRemoteDirectories").mockImplementation(async (_id, path) => ({ workingDir: path, entries: [] }));
  const add = vi.spyOn(client, "addBot").mockResolvedValue({ alias: "remote", cliType: "codex", status: "running", workingDir: "C:/control", remoteWorkspace: remote, lastActiveText: "" });
  render(<BotListScreen client={client} onSelect={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("新智能体别名"), { target: { value: "remote" } });
  fireEvent.click(within(screen.getByRole("group", { name: "工作区位置" })).getByRole("button", { name: "远程 SSH" }));
  expect(screen.getByLabelText("目标系统")).toHaveValue("posix");
  expect(screen.queryByLabelText("新智能体工作目录")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "创建智能体" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("SSH 主机"), { target: { value: remote.host } });
  fireEvent.change(screen.getByLabelText("SSH 用户名"), { target: { value: remote.username } });
  fireEvent.change(screen.getByLabelText("SSH 密码"), { target: { value: "secret-value" } });
  expect(screen.getByRole("checkbox", { name: "记住密码" })).not.toBeChecked();
  fireEvent.click(screen.getByRole("checkbox", { name: "记住密码" }));
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  expect(await screen.findByText("SHA256:abc")).toBeInTheDocument();
  expect(connect).toHaveBeenCalledTimes(1);
  expect(browse).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "信任此主机密钥并连接" }));
  await screen.findByLabelText("远程目录路径");
  expect(connect).toHaveBeenLastCalledWith(expect.objectContaining({ platform: "posix", password: "secret-value", rememberPassword: true, hostKeyFingerprint: "SHA256:abc" }), undefined);
  expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain("secret-value");
  expect(screen.queryByLabelText("SSH 密码")).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("远程目录路径"), { target: { value: selectedRoot } });
  fireEvent.click(screen.getByRole("button", { name: "打开" }));
  await waitFor(() => expect(browse).toHaveBeenLastCalledWith("ssh-1", selectedRoot));
  await waitFor(() => expect(screen.getByRole("button", { name: "选择此远程工作目录" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "选择此远程工作目录" }));
  // Re-pressing the active location keeps the chosen directory.
  fireEvent.click(within(screen.getByRole("group", { name: "工作区位置" })).getByRole("button", { name: "远程 SSH" }));
  fireEvent.click(screen.getByRole("button", { name: "创建智能体" }));
  await waitFor(() => expect(add).toHaveBeenCalledWith(expect.objectContaining({ remoteWorkspace: { connectionId: "ssh-1", root: selectedRoot }, workingDir: undefined })));
  expect(JSON.stringify(add.mock.calls)).not.toContain("secret-value");
  expect(JSON.stringify(localStorage)).not.toContain("secret-value");
});

test("remote reconnect can replace a changed host key while keeping the bound connection", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "getRemoteCredentialStatus").mockResolvedValue({ passwordSaved: false });
  const connect = vi.spyOn(client, "connectRemote")
    .mockRejectedValueOnce(new WebApiClientError("Host key changed", {
      code: "host_key_mismatch", status: 409, data: { host_key_fingerprint: "SHA256:new" },
    }))
    .mockResolvedValue(remote);
  const done = vi.fn();
  render(<RemoteConnectionForm client={client} botAlias="remote" initial={remote} onConnected={done} />);

  await waitFor(() => expect(screen.getByLabelText("SSH 密码")).not.toBeDisabled());
  fireEvent.change(screen.getByLabelText("SSH 密码"), { target: { value: "secret-value" } });
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  expect(await screen.findByText("SHA256:new")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "替换主机密钥并连接" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "替换主机密钥并连接" }));

  await waitFor(() => expect(done).toHaveBeenCalledWith(remote));
  expect(connect).toHaveBeenLastCalledWith(expect.objectContaining({
    hostKeyFingerprint: "SHA256:new", replaceHostKey: true,
  }), "remote");
});

test("maps public remote config and exact wire payloads, preserving local runtime path", async () => {
  const fetch = vi.fn().mockResolvedValue(ok(wire));
  vi.stubGlobal("fetch", fetch);
  const client = new RealWebBotClient();
  expect(await client.connectRemote({ ...remote, keyFilename: "C:/keys/id_ed25519", passphrase: "key-secret" })).toMatchObject({ connectionId: "ssh-1", keyFilename: "C:/keys/id_ed25519" });
  expect(JSON.parse(fetch.mock.lastCall![1].body)).toEqual({ host: "linux.test", port: 22, username: "dev", key_filename: "C:/keys/id_ed25519", passphrase: "key-secret", host_key_fingerprint: "SHA256:abc" });
  await client.connectRemote({ ...remote, password: "temporary" }, "remote/name");
  expect(fetch.mock.lastCall![0]).toBe("/api/bots/remote%2Fname/remote/connect");
  expect(JSON.parse(fetch.mock.lastCall![1].body)).toEqual({ password: "temporary", host_key_fingerprint: "SHA256:abc" });
  await client.connectRemote({ ...remote, replaceHostKey: true }, "remote/name");
  expect(JSON.parse(fetch.mock.lastCall![1].body)).toEqual({ host_key_fingerprint: "SHA256:abc", replace_host_key: true });
  await client.disconnectRemote("remote/name");
  expect(fetch.mock.lastCall![0]).toBe("/api/bots/remote%2Fname/remote/disconnect");
  expect(fetch.mock.lastCall![1].method).toBe("POST");
  fetch.mockResolvedValue(ok({ bot: rawBot }));
  const created = await client.addBot({ alias: "remote", cliType: "codex", cliPath: "codex", remoteWorkspace: { connectionId: "ssh-1", root: "/srv/project" } });
  const body = JSON.parse(fetch.mock.lastCall![1].body);
  expect(body.remote_workspace).toEqual({ connection_id: "ssh-1", root: "/srv/project" });
  expect(body).not.toHaveProperty("working_dir");
  expect(created).toMatchObject({ workingDir: "C:/control/remote", remoteWorkspace: { root: "/srv/project", host: "linux.test" } });
  fetch.mockResolvedValue(ok({ bot: rawBot, session: { working_dir: "C:/control/remote", message_count: 0, history_count: 0, is_processing: false } }));
  expect(await client.getBotOverview("remote")).toMatchObject({ remoteWorkspace: created.remoteWorkspace, workingDir: created.workingDir });
  fetch.mockResolvedValue(ok({ working_dir: "/srv/a b", entries: [{ name: "src", is_dir: true }] }));
  expect((await client.listRemoteDirectories("ssh/1", "/srv/a b")).entries[0].isDir).toBe(true);
  expect(fetch.mock.lastCall![0]).toBe("/api/remote/connections/ssh%2F1/directories?path=%2Fsrv%2Fa+b");
  fetch.mockResolvedValue(ok({}));
  await client.createTerminalSession("owner", "/srv/project", "auto", "remote");
  expect(JSON.parse(fetch.mock.lastCall![1].body)).toEqual({ owner_id: "owner", cwd: "/srv/project", shell: "auto", bot_alias: "remote" });
});

test("SSH key login clears passphrase after connecting", async () => {
  const client = new MockWebBotClient();
  const connect = vi.spyOn(client, "connectRemote").mockResolvedValue(remote);
  const done = vi.fn();
  render(<RemoteConnectionForm client={client} botAlias="remote" initial={{ ...windowsRemote, keyFilename: "C:/keys/id" }} onConnected={done} />);
  expect(screen.getByLabelText("目标系统")).toHaveValue("windows");
  expect(screen.getByLabelText("目标系统")).toBeDisabled();
  fireEvent.change(screen.getByLabelText("私钥口令（可选）"), { target: { value: "passphrase" } });
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(connect).toHaveBeenCalledWith(expect.objectContaining({ keyFilename: "C:/keys/id", passphrase: "passphrase" }), "remote");
  expect(screen.getByLabelText("私钥口令（可选）")).toHaveValue("");
});

test.each([true, false])("SSH saved password can reconnect without exposing it and remember=%s", async (remember) => {
  const client = new MockWebBotClient();
  const status = vi.spyOn(client, "getRemoteCredentialStatus").mockResolvedValue({ passwordSaved: true });
  const connect = vi.spyOn(client, "connectRemote").mockResolvedValue(remote);
  const done = vi.fn();
  render(<RemoteConnectionForm client={client} botAlias="remote" initial={remote} onConnected={done} />);
  await waitFor(() => expect(screen.getByRole("checkbox", { name: "记住密码" })).toBeChecked());
  expect(status).toHaveBeenCalledWith("remote");
  expect(screen.getByLabelText("SSH 密码")).toHaveValue("");
  expect(screen.getByLabelText("SSH 密码")).not.toBeRequired();
  if (!remember) fireEvent.click(screen.getByRole("checkbox", { name: "记住密码" }));
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(done).toHaveBeenCalledWith(remote));
  expect(connect).toHaveBeenCalledWith(expect.objectContaining({ rememberPassword: remember, useSavedPassword: true }), "remote");
  expect(connect.mock.calls[0][0]).not.toHaveProperty("password");
});

test("expired saved SSH password requires fresh input and changing auth omits password reuse", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "getRemoteCredentialStatus").mockResolvedValue({ passwordSaved: true });
  const connect = vi.spyOn(client, "connectRemote").mockRejectedValueOnce(new WebApiClientError("Expired", { status: 401, code: "remote_auth_required" })).mockResolvedValue(remote);
  render(<RemoteConnectionForm client={client} botAlias="remote" initial={remote} onConnected={vi.fn()} />);
  await waitFor(() => expect(screen.getByRole("checkbox", { name: "记住密码" })).toBeChecked());
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("请重新输入 SSH 密码");
  expect(screen.getByLabelText("SSH 密码")).toBeRequired();
  fireEvent.change(screen.getByLabelText("SSH 密码"), { target: { value: "fresh-password" } });
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(connect).toHaveBeenCalledTimes(2));
  expect(connect.mock.lastCall![0]).toMatchObject({ password: "fresh-password", rememberPassword: true });
  expect(connect.mock.lastCall![0]).not.toHaveProperty("useSavedPassword");
  await waitFor(() => expect(screen.getByLabelText("SSH 密码")).toHaveValue(""));
  fireEvent.change(screen.getByLabelText("认证方式"), { target: { value: "agent" } });
  expect(screen.queryByRole("checkbox", { name: "记住密码" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(connect).toHaveBeenCalledTimes(3));
  expect(connect.mock.lastCall![0]).toMatchObject({ rememberPassword: false });
  expect(connect.mock.lastCall![0]).not.toHaveProperty("useSavedPassword");
  expect(connect.mock.lastCall![0]).not.toHaveProperty("password");
});

test("SSH credential status and remember preferences use the authenticated connection API", async () => {
  const fetch = vi.fn().mockResolvedValue(ok({ password_saved: true }));
  vi.stubGlobal("fetch", fetch);
  const client = new RealWebBotClient();
  expect(await client.getRemoteCredentialStatus("remote/name")).toEqual({ passwordSaved: true });
  expect(fetch.mock.lastCall![0]).toBe("/api/bots/remote%2Fname/remote/credentials");
  fetch.mockResolvedValue(ok(wire));
  await client.connectRemote({ ...remote, rememberPassword: false, useSavedPassword: true }, "remote/name");
  expect(JSON.parse(fetch.mock.lastCall![1].body)).toEqual({ remember_password: false, use_saved_password: true, host_key_fingerprint: remote.hostKeyFingerprint });
  await client.connectRemote({ ...remote, password: "fresh", rememberPassword: true });
  expect(JSON.parse(fetch.mock.lastCall![1].body)).toMatchObject({ password: "fresh", remember_password: true });
});

test("compact SSH control shows the remote path and disconnects until re-login", async () => {
  const client = new MockWebBotClient();
  const disconnect = vi.spyOn(client, "disconnectRemote").mockResolvedValue();
  const connect = vi.spyOn(client, "connectRemote").mockResolvedValue(remote);
  const onConnected = vi.fn();
  render(<RemoteSshMenu client={client} botAlias="remote" remote={remote} compact onConnected={onConnected} />);
  fireEvent.click(screen.getByRole("button", { name: "SSH 连接" }));
  fireEvent.click(screen.getByRole("button", { name: "断开 SSH" }));
  await waitFor(() => expect(disconnect).toHaveBeenCalledWith("remote"));
  expect(screen.getByRole("status")).toHaveTextContent("SSH 已断开");
  expect(screen.getByRole("button", { name: "断开 SSH" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "SSH 重新登录" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "测试并连接 SSH" })).toBeEnabled());
  fireEvent.change(screen.getByLabelText("SSH 密码"), { target: { value: "fresh" } });
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(onConnected).toHaveBeenCalledOnce());
  expect(connect).toHaveBeenCalledWith(expect.objectContaining({ password: "fresh" }), "remote");
  fireEvent.click(screen.getByRole("button", { name: "SSH 连接" }));
  expect(screen.getByRole("button", { name: "断开 SSH" })).toBeEnabled();
});

function TerminalHarness() {
  const terminal = usePersistentTerminal();
  return <><button onClick={() => void terminal.createTab({ cwd: "/srv/project", botAlias: "remote", shell: "auto" })}>SSH tab</button><button onClick={() => void terminal.restartTab(terminal.activeTabId)}>Restart</button></>;
}

test("restored terminal tab reconnects with its remote alias, cwd and owner", async () => {
  const client = new MockWebBotClient();
  const create = vi.spyOn(client, "createTerminalSession");
  localStorage.setItem("web-terminal-tabs:v1", "[]");
  const view = render(<PersistentTerminalProvider client={client}><TerminalHarness /></PersistentTerminalProvider>);
  fireEvent.click(screen.getByText("SSH tab"));
  await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
  const tab = readTerminalTabs()[0];
  expect(tab).toMatchObject({ cwd: "/srv/project", botAlias: "remote" });
  view.unmount();
  render(<PersistentTerminalProvider client={client}><TerminalHarness /></PersistentTerminalProvider>);
  fireEvent.click(screen.getByText("Restart"));
  await waitFor(() => expect(create).toHaveBeenLastCalledWith(tab.ownerId, "/srv/project", "auto", "remote"));
  expect(create).toHaveBeenCalledTimes(2);
});

test("shared mobile files screen edits, downloads and deletes remote entries without local-only actions", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "listFiles").mockResolvedValue({ workingDir: remote.root, entries: [{ name: "build", isDir: true }, { name: "Case\\Name.txt", isDir: false }] });
  const read = vi.spyOn(client, "readFileFull").mockResolvedValue({ mode: "cat", content: "before", isFullContent: true, lastModifiedNs: "123", encoding: "utf-8" });
  const write = vi.spyOn(client, "writeFile").mockResolvedValue({ path: "", fileSizeBytes: 5, lastModifiedNs: "124" });
  const download = vi.spyOn(client, "downloadFile").mockResolvedValue(undefined);
  const remove = vi.spyOn(client, "deletePath").mockResolvedValue(undefined);
  const rename = vi.spyOn(client, "renamePath").mockResolvedValue({ oldPath: "/home/dev/build", path: "/home/dev/dist" });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<FilesScreen onRequestMobilePreview={vi.fn()} client={client} botAlias="remote" remoteWorkspace={remote} />);
  fireEvent.click(await screen.findByRole("button", { name: "更多操作 build" }));
  expect(screen.queryByRole("menuitem", { name: "压缩 build" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("menuitem", { name: "重命名 build" }));
  fireEvent.change(screen.getByRole("textbox", { name: "文件夹名" }), { target: { value: "dist" } });
  fireEvent.click(screen.getByRole("button", { name: "重命名" }));
  // The listed folder is named explicitly: the host's shared browse directory may have moved.
  await waitFor(() => expect(rename).toHaveBeenCalledWith("remote", "/home/dev/build", "dist"));
  fireEvent.click(await screen.findByRole("button", { name: "更多操作 build" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "删除 build" }));
  await waitFor(() => expect(remove).toHaveBeenCalledWith("remote", "/home/dev/build", undefined));
  fireEvent.click(screen.getByRole("button", { name: "更多操作 Case\\Name.txt" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "下载 Case\\Name.txt" }));
  await waitFor(() => expect(download).toHaveBeenCalledWith("remote", "Case\\Name.txt", expect.any(Function), expect.any(AbortSignal)));
  expect(screen.getByLabelText("上传文件")).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "更多操作 Case\\Name.txt" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "编辑 Case\\Name.txt" }));
  await waitFor(() => expect(read).toHaveBeenCalledWith("remote", "Case\\Name.txt"));
  expect(screen.getByText("before")).toBeInTheDocument();
  fireEvent.change(screen.getByRole("textbox", { name: "文件内容" }), { target: { value: "after" } });
  // The editor save path retains the remote file's concurrency token.
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => expect(write).toHaveBeenCalledWith("remote", "Case\\Name.txt", "after", "123", "utf-8"));
});

test("the preview editor saves the pinned copy of a filename after another browser changes directory", async () => {
  const client = new MockWebBotClient();
  const workspace = await client.getCurrentPath("main");
  const first = `${workspace.replace(/\/$/, "")}/first`;
  const second = `${workspace.replace(/\/$/, "")}/second`;
  const name = "config.json";
  await client.createTextFile("main", name, "first file", first);
  await client.createTextFile("main", name, "second file", second);
  await client.changeDirectory("main", first);
  const preview = vi.fn<(request: MobileFilePreviewRequest) => void>();
  const read = vi.spyOn(client, "readFileFull");
  const write = vi.spyOn(client, "writeFile");
  const props = { client, botAlias: "main", onRequestMobilePreview: preview };
  const view = render(<FilesScreen {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "打开 config.json" }));
  await client.changeDirectory("main", second);
  const options = { workspaceRelative: true };
  await act(async () => expect(await preview.mock.calls[0][0].onEdit!("first/config.json", () => true, options)).toBe(true));
  expect(read).toHaveBeenCalledWith("main", "first/config.json", options);
  expect(screen.getByRole("heading", { name })).toBeInTheDocument();
  const editor = screen.getByRole("textbox", { name: "文件内容" });
  expect(editor).toHaveValue("first file");
  fireEvent.change(editor, { target: { value: "saved to first" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await screen.findByText("已保存");
  expect(write).toHaveBeenLastCalledWith("main", "first/config.json", "saved to first", expect.any(String), undefined, options);
  expect((await client.readFileFull("main", "first/config.json", options)).content).toBe("saved to first");
  expect((await client.readFileFull("main", name)).content).toBe("second file");

  await client.changeDirectory("main", first);
  await client.createTextFile("main", "definition.py", "definition", first);
  const range = { start: { line: 1, column: 1 }, end: { line: 1, column: 2 } };
  vi.spyOn(client, "resolveCodeNavigation").mockResolvedValue({
    requestId: "definition", message: "",
    items: [{ targetType: "workspace", path: "definition.py", provider: "test", range, selectionRange: range }],
  });
  fireEvent.keyDown(editor, { key: "F12" });
  await screen.findByRole("heading", { name: "definition.py" });
  expect(read).toHaveBeenLastCalledWith("main", "definition.py", { expectedDirectory: first });
  fireEvent.change(screen.getByRole("textbox", { name: "文件内容" }), { target: { value: "new definition" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await screen.findByText("已保存");
  expect(write).toHaveBeenLastCalledWith("main", "definition.py", "new definition", expect.any(String), undefined, { expectedDirectory: first });
  expect((await client.readFileFull("main", "first/config.json", options)).content).toBe("saved to first");

  await client.changeDirectory("main", second);
  fireEvent.click(screen.getByRole("button", { name: "返回" }));
  view.rerender(<FilesScreen {...props} reconnectRevision={1} />);
  fireEvent.click(await screen.findByRole("button", { name: "更多操作 config.json" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "编辑 config.json" }));
  const nextEditor = await screen.findByRole("textbox", { name: "文件内容" });
  expect(nextEditor).toHaveValue("second file");
  fireEvent.change(nextEditor, { target: { value: "saved to second" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await screen.findByText("已保存");
  expect(write).toHaveBeenLastCalledWith("main", name, "saved to second", expect.any(String), undefined);
});

test("remote files upload into the browsed directory and refresh", async () => {
  const client = new MockWebBotClient();
  let currentPath = remote.root;
  let uploaded = false;
  vi.spyOn(client, "listFiles").mockImplementation(async () => ({
    workingDir: currentPath,
    entries: currentPath === remote.root
      ? [{ name: "uploads", isDir: true }]
      : uploaded ? [{ name: "report.txt", isDir: false }] : [],
  }));
  const changeDirectory = vi.spyOn(client, "changeDirectory").mockImplementation(async (_alias, name) => {
    currentPath = joinRemotePath(currentPath, name);
    return currentPath;
  });
  const upload = vi.spyOn(client, "uploadFile").mockImplementation(async () => { uploaded = true; });
  render(<FilesScreen onRequestMobilePreview={vi.fn()} client={client} botAlias="remote" remoteWorkspace={remote} />);
  fireEvent.click(await screen.findByRole("button", { name: "进入 uploads" }));
  await waitFor(() => expect(changeDirectory).toHaveBeenCalledWith("remote", "uploads"));
  await waitFor(() => expect(screen.queryByRole("button", { name: "进入 uploads" })).not.toBeInTheDocument());
  const file = new File(["remote upload"], "report.txt", { type: "text/plain" });
  fireEvent.change(screen.getByLabelText("上传文件"), { target: { files: [file] } });
  await waitFor(() => expect(upload).toHaveBeenCalledWith("remote", file, expect.any(Function), expect.any(AbortSignal)));
  expect(await screen.findByRole("button", { name: "打开 report.txt" })).toBeInTheDocument();
  expect(currentPath).toBe(`${remote.root}/uploads`);
});

test.each([{ structureOnly: true }, { canWriteFiles: false }])("remote upload and portrait preview respect browse permissions (%j)", async (props) => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "listFiles").mockResolvedValue({ workingDir: remote.root, entries: [{ name: "README.md", isDir: false }] });
  const request = vi.fn<(request: MobileFilePreviewRequest) => void>();
  render(<FilesScreen client={client} botAlias="remote" remoteWorkspace={remote} onRequestMobilePreview={request} {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "打开 README.md" }));
  expect(screen.queryByLabelText("上传文件")).not.toBeInTheDocument();
  if (props.structureOnly) {
    expect(request).not.toHaveBeenCalled();
  } else {
    expect(request).toHaveBeenCalledOnce();
    expect(request.mock.calls[0][0].onEdit).toBeUndefined();
  }
});

test.each(["close", "write permission revoked"])("drops a late portrait Files editor read after %s", async (change) => {
  const client = new MockWebBotClient();
  const directory = `${remote.root}/notes`;
  const name = "Case\\Name #1.txt";
  vi.spyOn(client, "listFiles").mockResolvedValue({ workingDir: directory, entries: [{ name, isDir: false }] });
  const read = vi.spyOn(client, "readFile");
  let finishRead!: () => void;
  const full = vi.spyOn(client, "readFileFull").mockImplementation(() => new Promise((resolve) => {
    finishRead = () => resolve({ mode: "cat", content: "stale", isFullContent: true });
  }));
  const request = vi.fn<(request: MobileFilePreviewRequest) => void>();
  const props = { client, botAlias: "remote", remoteWorkspace: remote, onRequestMobilePreview: request };
  const view = render(<FilesScreen {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: `打开 ${name}` }));
  expect(request).toHaveBeenCalledWith({
    origin: "files", botAlias: "remote", client, directory, path: name, onEdit: expect.any(Function),
  });
  expect(read).not.toHaveBeenCalled();
  expect(full).not.toHaveBeenCalled();

  const path = `${directory}/${name}`;
  let current = true;
  const edit = request.mock.calls[0][0].onEdit!;
  let opened: Promise<boolean>;
  act(() => { opened = edit(path, () => current); });
  expect(full).toHaveBeenCalledWith("remote", path);
  if (change === "close") current = false;
  else view.rerender(<FilesScreen {...props} canWriteFiles={false} />);
  await act(async () => {
    finishRead();
    expect(await opened).toBe(false);
    expect(await edit(path, () => current)).toBe(false);
  });
  expect(full).toHaveBeenCalledOnce();
  expect(screen.queryByRole("textbox", { name: "文件内容" })).not.toBeInTheDocument();
});

test("read-only remote browsing keeps backslashes inside POSIX directory names", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "getCurrentPath").mockResolvedValue(remote.root);
  const list = vi.spyOn(client, "listFiles").mockImplementation(async (_alias, path) => ({
    workingDir: path || remote.root,
    entries: path === remote.root ? [{ name: "dir\\name", isDir: true }] : [],
  }));
  render(<FilesScreen onRequestMobilePreview={vi.fn()} client={client} botAlias="remote" remoteWorkspace={remote} structureOnly />);
  fireEvent.click(await screen.findByRole("button", { name: "进入 dir\\name" }));
  await waitFor(() => expect(list).toHaveBeenCalledWith("remote", "/home/dev/dir\\name"));
  fireEvent.click(screen.getByRole("button", { name: "返回上级目录" }));
  await waitFor(() => expect(list).toHaveBeenLastCalledWith("remote", remote.root));
});

test("shared desktop workbench opens remote files without local-only APIs", async () => {
  const client = new MockWebBotClient();
  const entries = [{ name: "README.md", isDir: false }, { name: "Case\\Name.txt", isDir: false }];
  vi.spyOn(client, "listFiles").mockResolvedValue({ workingDir: remote.root, entries });
  vi.spyOn(client, "revealFileTreePath").mockResolvedValue({ rootPath: remote.root, highlightPath: "README.md", expandedPaths: [], branches: { "": entries } });
  const read = vi.spyOn(client, "readFileFull").mockResolvedValue({ mode: "cat", content: "remote text", isFullContent: true, lastModifiedNs: "123", encoding: "utf-8" });
  const create = vi.spyOn(client, "createTextFile").mockResolvedValue({ path: "/home/dev/new.txt", fileSizeBytes: 0, lastModifiedNs: "sha256:new" });
  const createDirectory = vi.spyOn(client, "createDirectory").mockResolvedValue(undefined);
  const resolve = vi.spyOn(client, "resolveFileOpenTarget");
  const git = vi.spyOn(client, "getGitOverview").mockResolvedValue({
    repoFound: true, canInit: false, workingDir: remote.root, repoPath: remote.root, repoName: "dev",
    currentBranch: "main", isClean: true, aheadCount: 0, behindCount: 0, changedFiles: [],
    changedFilesTruncated: false, changedFilesTotalEstimate: 0, statusTruncated: false,
    untrackedFilesTruncated: false, countLowerBound: 0, countExact: true, truncationReason: "", recentCommits: [],
  });
  const decorations = vi.spyOn(client, "getGitTreeStatus").mockResolvedValue({
    repoFound: true,
    workingDir: remote.root,
    repoPath: remote.root,
    items: { "README.md": "modified" },
  });
  const sync = vi.spyOn(client, "syncWorkspaceDocuments");
  render(<PersistentTerminalProvider client={client}><DesktopWorkbench botAlias="remote" client={client} remoteWorkspace={remote} chatPaneContent={<div>Remote chat</div>} /></PersistentTerminalProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "打开 README.md" }));
  await waitFor(() => expect(read).toHaveBeenCalledWith("remote", "README.md"));
  await waitFor(() => expect(decorations).toHaveBeenCalledWith("remote"));
  expect(screen.getByRole("button", { name: "打开 README.md" }).closest("[data-tree-path]")).toHaveAttribute("data-git-state", "modified");
  const posixFile = await screen.findByRole("button", { name: "打开 Case\\Name.txt" });
  expect(posixFile).toHaveAttribute("title", "/home/dev/Case\\Name.txt");
  fireEvent.click(posixFile);
  await waitFor(() => expect(read).toHaveBeenCalledWith("remote", "Case\\Name.txt"));
  expect(resolve).not.toHaveBeenCalled();
  expect(git).toHaveBeenCalledWith("remote");
  expect(sync).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "搜索" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "新建文件" }));
  fireEvent.change(screen.getByRole("textbox", { name: "文件名" }), { target: { value: "new.txt" } });
  fireEvent.click(screen.getByRole("button", { name: "创建" }));
  await waitFor(() => expect(create).toHaveBeenCalledWith("remote", "new.txt", "", remote.root));
  expect(await screen.findByRole("tab", { name: "new.txt" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "新建文件夹" }));
  const folderNameInput = screen.getByRole("textbox", { name: "文件夹名" });
  fireEvent.change(folderNameInput, { target: { value: "docs" } });
  fireEvent.keyDown(folderNameInput, { key: "Enter", code: "Enter" });
  await waitFor(() => expect(createDirectory).toHaveBeenCalledWith("remote", "docs", remote.root));
});

test("remote desktop sidebar opens settings and refreshes the workspace after SSH re-login", async () => {
  const client = new MockWebBotClient();
  const baseOverview = await client.getBotOverview("main");
  vi.spyOn(client, "getBotOverview").mockResolvedValue({ ...baseOverview, alias: "remote", remoteWorkspace: remote });
  const list = vi.spyOn(client, "listFiles").mockResolvedValue({ workingDir: remote.root, entries: [{ name: "README.md", isDir: false }] });
  vi.spyOn(client, "connectRemote").mockResolvedValue(remote);
  const onRemoteReconnect = vi.fn();
  render(<PersistentTerminalProvider client={client}><DesktopWorkbench botAlias="remote" client={client} remoteWorkspace={remote} sessionCapabilities={[]} onRemoteReconnect={onRemoteReconnect} /></PersistentTerminalProvider>);
  await screen.findByRole("button", { name: "打开 README.md" });
  const rail = screen.getByTestId("desktop-workbench-activity-rail");
  expect(within(rail).queryByRole("button", { name: "搜索" })).not.toBeInTheDocument();
  fireEvent.click(within(rail).getByRole("button", { name: "设置" }));
  const workdir = await screen.findByRole("textbox", { name: "工作目录" });
  expect(workdir).toHaveValue("dev@linux.test:/home/dev");
  expect(workdir).toHaveAttribute("readonly");
  list.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "SSH 重新登录" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "测试并连接 SSH" })).toBeEnabled());
  fireEvent.change(screen.getByLabelText("SSH 密码"), { target: { value: "fresh" } });
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(onRemoteReconnect).toHaveBeenCalledOnce());
  await waitFor(() => expect(list).toHaveBeenCalled());
});

test.each([
  ["picker", ""], ["drop", ""], ["picker", "uploads"], ["drop", "uploads"],
])("remote desktop file upload via %s into %s refreshes the file tree", async (entrypoint, parentPath) => {
  const client = new MockWebBotClient();
  let uploaded = false;
  const targetDirectory = parentPath ? `${remote.root}/${parentPath}` : remote.root;
  const list = vi.spyOn(client, "listFiles").mockImplementation(async (_alias, path) => ({
    workingDir: path || remote.root,
    entries: parentPath && path !== targetDirectory
      ? [{ name: parentPath, isDir: true }]
      : uploaded ? [{ name: "report.txt", isDir: false }] : [{ name: "README.md", isDir: false }],
  }));
  const upload = vi.spyOn(client, "uploadFile").mockImplementation(async () => { uploaded = true; });
  render(<PersistentTerminalProvider client={client}><DesktopWorkbench botAlias="remote" client={client} remoteWorkspace={remote} /></PersistentTerminalProvider>);
  if (parentPath) {
    fireEvent.click(await screen.findByRole("button", { name: `展开 ${parentPath}` }));
  }
  const prefix = parentPath ? `${parentPath}/` : "";
  await screen.findByRole("button", { name: `打开 ${prefix}README.md` });
  list.mockClear();
  const file = new File(["remote upload"], "report.txt", { type: "text/plain" });
  if (entrypoint === "picker") {
    fireEvent.click(screen.getByRole("button", { name: "更多文件操作" }));
    expect(screen.getByRole("menuitem", { name: "上传文件" })).toBeEnabled();
    fireEvent.change(screen.getByLabelText("上传文件"), { target: { files: [file] } });
  } else {
    fireEvent.drop(screen.getByTestId("desktop-file-tree-dropzone"), { dataTransfer: { files: [file], types: ["Files"] } });
  }
  await waitFor(() => expect(upload).toHaveBeenCalledWith("remote", file, expect.any(Function), expect.any(AbortSignal), targetDirectory));
  expect(await screen.findByRole("button", { name: `打开 ${prefix}report.txt` })).toBeInTheDocument();
  expect(list).toHaveBeenCalled();
});

test("remote desktop tree offers delete, rename and copy but keeps local-only folder actions hidden", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "listFiles").mockImplementation(async (_alias, path) => ({
    workingDir: path || remote.root,
    entries: path === `${remote.root}/docs` ? [] : [{ name: "docs", isDir: true }, { name: "notes.txt", isDir: false }],
  }));
  const remove = vi.spyOn(client, "deletePath").mockResolvedValue(undefined);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<PersistentTerminalProvider client={client}><DesktopWorkbench botAlias="remote" client={client} remoteWorkspace={remote} /></PersistentTerminalProvider>);
  fireEvent.contextMenu(await screen.findByRole("button", { name: "打开 notes.txt" }));
  const fileMenu = screen.getByRole("menu", { name: "文件树菜单" });
  for (const action of ["改名", "复制", "删除"]) {
    expect(within(fileMenu).getByRole("button", { name: action })).toBeInTheDocument();
  }
  fireEvent.contextMenu(screen.getByRole("button", { name: "展开 docs" }));
  const folderMenu = screen.getByRole("menu", { name: "文件树菜单" });
  expect(within(folderMenu).getByRole("button", { name: "改名" })).toBeInTheDocument();
  expect(within(folderMenu).queryByRole("button", { name: "压缩" })).not.toBeInTheDocument();
  expect(within(folderMenu).queryByRole("button", { name: "设为工作目录" })).not.toBeInTheDocument();
  fireEvent.click(within(folderMenu).getByRole("button", { name: "删除" }));
  await waitFor(() => expect(remove).toHaveBeenCalledWith("remote", "/home/dev/docs", undefined));
});

test.each([remote, windowsRemote])("remote tree mutations send absolute paths and return tree paths ($host)", async (workspace) => {
  const client = new MockWebBotClient();
  const root = workspace.root;
  vi.spyOn(client, "listFiles").mockImplementation(async (_alias, path) => ({
    workingDir: path || root,
    entries: path === `${root}/docs` ? [{ name: "a.txt", isDir: false }] : [{ name: "docs", isDir: true }, { name: "b.txt", isDir: false }],
  }));
  // The host answers absolute requests with canonical absolute paths.
  const rename = vi.spyOn(client, "renamePath").mockResolvedValue({ oldPath: `${root}/docs/a.txt`, path: `${root}/docs/c.txt` });
  const copy = vi.spyOn(client, "copyPath").mockResolvedValue({ sourcePath: `${root}/b.txt`, path: `${root}/b 副本.txt`, fileSizeBytes: 1, lastModifiedNs: "" });
  const move = vi.spyOn(client, "movePath").mockResolvedValue({ oldPath: `${root}/b.txt`, path: `${root}/docs/b.txt` });
  const remove = vi.spyOn(client, "deletePath").mockResolvedValue(undefined);
  const { result } = renderHook(() => useFileTree("remote", client, { remote: true, platform: workspace.platform }));
  await waitFor(() => expect(result.current.rootPath).toBe(root));
  await act(() => result.current.toggleDirectory("docs"));

  const results: unknown[] = [];
  await act(async () => { results.push(await result.current.renameFile("docs/a.txt", "c.txt")); });
  await act(async () => { results.push(await result.current.copyFile("b.txt")); });
  await act(async () => { results.push(await result.current.moveFile("b.txt", "docs")); });
  await act(async () => { results.push(await result.current.moveFile("docs/c.txt", "")); });
  await act(() => result.current.deletePath("docs", { confirmReadonly: true }));

  expect(rename).toHaveBeenCalledWith("remote", `${root}/docs/a.txt`, "c.txt");
  expect(copy).toHaveBeenCalledWith("remote", `${root}/b.txt`);
  expect(move.mock.calls).toEqual([["remote", `${root}/b.txt`, `${root}/docs`], ["remote", `${root}/docs/c.txt`, root]]);
  expect(remove).toHaveBeenCalledWith("remote", `${root}/docs`, { confirmReadonly: true });
  expect(results).toEqual([
    { oldPath: "docs/a.txt", path: "docs/c.txt" },
    { sourcePath: "b.txt", path: "b 副本.txt", fileSizeBytes: 1, lastModifiedNs: "" },
    { oldPath: "b.txt", path: "docs/b.txt" },
    { oldPath: "docs/c.txt", path: "c.txt" },
  ]);
});

test("Windows connection payload carries platform only on initial connection and maps returned config", async () => {
  const windowsWire = { ...wire, platform: "windows", root: "/C:/Users/dev" };
  const fetch = vi.fn().mockResolvedValue(ok(windowsWire));
  vi.stubGlobal("fetch", fetch);
  const client = new RealWebBotClient();
  const connected = await client.connectRemote({ host: "windows.test", port: 22, username: "dev", platform: "windows", password: "secret" });
  expect(JSON.parse(fetch.mock.lastCall![1].body)).toEqual({ host: "windows.test", port: 22, username: "dev", platform: "windows", password: "secret" });
  expect(connected).toMatchObject({ platform: "windows", root: windowsRemote.root });
});

test("Windows directory picker stops at drive roots and accepts a different drive", async () => {
  const client = new MockWebBotClient();
  vi.spyOn(client, "connectRemote").mockResolvedValue({ ...windowsRemote, root: "/C:/Users" });
  const browse = vi.spyOn(client, "listRemoteDirectories").mockImplementation(async (_id, path) => ({
    workingDir: path, entries: path === "/D:/" ? [{ name: "Project", isDir: true }] : [],
  }));
  const pick = vi.fn();
  render(<RemoteWorkspacePicker client={client} onPick={pick} />);
  fireEvent.change(screen.getByLabelText("目标系统"), { target: { value: "windows" } });
  fireEvent.change(screen.getByLabelText("SSH 主机"), { target: { value: windowsRemote.host } });
  fireEvent.change(screen.getByLabelText("SSH 用户名"), { target: { value: "dev" } });
  fireEvent.change(screen.getByLabelText("SSH 密码"), { target: { value: "secret" } });
  fireEvent.click(screen.getByRole("button", { name: "测试并连接 SSH" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "上级目录" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "上级目录" }));
  await waitFor(() => expect(screen.getByLabelText("远程目录路径")).toHaveValue("/C:/"));
  expect(screen.getByRole("button", { name: "上级目录" })).toBeDisabled();
  for (const path of ["c:", "//C:/Users"]) {
    browse.mockRejectedValueOnce(new Error("Invalid Windows path"));
    fireEvent.change(screen.getByLabelText("远程目录路径"), { target: { value: path } });
    fireEvent.click(screen.getByRole("button", { name: "打开" }));
    await screen.findByText("Invalid Windows path");
    expect(browse).toHaveBeenLastCalledWith("ssh-1", path);
    expect(screen.getByRole("button", { name: "选择此远程工作目录" })).toBeDisabled();
  }
  fireEvent.change(screen.getByLabelText("远程目录路径"), { target: { value: "d:\\" } });
  fireEvent.click(screen.getByRole("button", { name: "打开" }));
  fireEvent.click(await screen.findByRole("button", { name: "📁 Project" }));
  await waitFor(() => expect(screen.getByLabelText("远程目录路径")).toHaveValue("/D:/Project"));
  fireEvent.click(screen.getByRole("button", { name: "选择此远程工作目录" }));
  expect(pick).toHaveBeenCalledWith(expect.objectContaining({ platform: "windows", root: "/D:/Project" }));
  expect(browse.mock.calls.some(([, path]) => path === "/")).toBe(false);
});

test("remote path helpers normalize Windows separators and drive letters while preserving path casing", () => {
  for (const path of ["c:\\Users\\dev\\Code\\Main.ts", "c:/Users/dev/Code/Main.ts", "/c:/Users/dev/Code/Main.ts"]) {
    expect(normalizeRemotePath(path, "windows")).toBe("/C:/Users/dev/Code/Main.ts");
    expect(relativeRemotePath(path, windowsRemote.root, "windows")).toBe("Code/Main.ts");
    expect(relativeRemotePath(path, "/C:/users/DEV", "windows")).toBe("/C:/Users/dev/Code/Main.ts");
    expect(resolvePreviewFilePath(`${path}:12:3`, windowsRemote.root, "windows")).toBe("Code/Main.ts");
  }
  expect(parentRemotePath("c:\\", "windows")).toBe("/C:/");
  expect(parentRemotePath("/C:/Users", "windows")).toBe("/C:/");
  expect(joinRemotePath("/D:/", "Project\\Main.ts", "windows")).toBe("/D:/Project/Main.ts");
  expect(resolvePreviewFilePath("C:\\Main.ts:3", "/C:/", "windows")).toBe("Main.ts");
  expect(resolvePreviewFilePath("D:\\Elsewhere\\Main.ts", windowsRemote.root, "windows")).toBe("/D:/Elsewhere/Main.ts");
  expect(resolvePreviewFilePath("c:\\Users\\DEV\\Main.ts:3", windowsRemote.root, "windows")).toBe("/C:/Users/DEV/Main.ts");
  expect(resolveMarkdownImagePath(".\\Image.png", "C:\\Project\\Doc.md", "windows")).toBe("/C:/Project/./Image.png");
  expect(resolveMarkdownImagePath("d:\\Image.png", "Doc.md", "windows")).toBe("/D:/Image.png");
  expect(joinRemotePath("/home/dev\\", "Case\\Name.txt")).toBe("/home/dev\\/Case\\Name.txt");
  expect(parentRemotePath("/home/dev\\/Case\\Name.txt")).toBe("/home/dev\\");
  expect(resolvePreviewFilePath("/home/dev/Case\\Name.txt:3", remote.root, "posix")).toBe("Case\\Name.txt");
  expect(resolvePreviewFilePath("/HOME/dev/Case.txt", remote.root, "posix")).toBe("/HOME/dev/Case.txt");
  expect(resolveMarkdownImagePath("Image\\Name.png", "Docs\\Notes/Readme.md", "posix")).toBe("Docs\\Notes/Image\\Name.png");
});

test("Windows normalization preserves UNC, device and drive-relative input for backend rejection", () => {
  for (const path of ["C:", "c:Code\\Main.ts", "//C:/Users/dev", "//server/share", "\\\\server\\share", "\\\\?\\C:\\Users\\dev", "\\\\.\\C:\\Users\\dev", "\\??\\C:\\Users\\dev"]) {
    expect(normalizeRemotePath(path, "windows")).toBe(path);
  }
});

test("Windows editor shares slash/drive variants but keeps differently cased files independent", async () => {
  const client = new MockWebBotClient();
  const read = vi.spyOn(client, "readFileFull").mockResolvedValue({ mode: "cat", content: "before", isFullContent: true, lastModifiedNs: "123" });
  const write = vi.spyOn(client, "writeFile").mockResolvedValue({ path: "Code/Main.ts", fileSizeBytes: 5, lastModifiedNs: "124" });
  const { result } = renderHook(() => useEditorTabs({ botAlias: "remote", client, remoteWorkspace: windowsRemote, enableDocumentSync: false }));
  await act(() => result.current.openFile("c:\\Users\\dev\\Code\\Main.ts"));
  act(() => result.current.updateActiveContent("after"));
  await act(() => result.current.openFile("/c:/Users/dev/Code/Main.ts"));
  await act(() => result.current.openFile("Code/Main.ts"));
  expect(result.current.tabs).toHaveLength(1);
  expect(result.current.activeTab).toMatchObject({ path: "Code/Main.ts", content: "after", dirty: true });
  await act(() => result.current.saveActiveTab());
  expect(read).toHaveBeenCalledExactlyOnceWith("remote", "Code/Main.ts");
  expect(write).toHaveBeenCalledWith("remote", "Code/Main.ts", "after", "123", undefined);
  await act(() => result.current.openFile("/C:/Users/dev/Code/main.ts"));
  expect(result.current.tabs).toHaveLength(2);
  expect(result.current.activeTab).toMatchObject({ path: "Code/main.ts", content: "before", dirty: false });
  act(() => result.current.updateActiveContent("second file"));
  await act(() => result.current.saveActiveTab());
  expect(write).toHaveBeenLastCalledWith("remote", "Code/main.ts", "second file", "123", undefined);
  expect(result.current.tabs.find((tab) => tab.path === "Code/Main.ts")?.content).toBe("after");
});

test("Windows desktop tree joins drive roots and returns created files to workspace-relative paths", async () => {
  const client = new MockWebBotClient();
  const target = { ...windowsRemote, root: "/C:/" };
  const list = vi.spyOn(client, "listFiles").mockImplementation(async (_alias, path) => ({
    workingDir: path || target.root,
    entries: path === "/C:/Code" ? [] : [{ name: "Main.ts", isDir: false }, { name: "Code", isDir: true }],
  }));
  vi.spyOn(client, "createTextFile").mockResolvedValue({ path: "c:\\New.txt", fileSizeBytes: 0, lastModifiedNs: "123" });
  render(<PersistentTerminalProvider client={client}><DesktopWorkbench botAlias="remote" client={client} remoteWorkspace={target} /></PersistentTerminalProvider>);
  expect(await screen.findByRole("button", { name: "打开 Main.ts" })).toHaveAttribute("title", "/C:/Main.ts");
  fireEvent.click(await screen.findByRole("button", { name: "展开 Code" }));
  await waitFor(() => expect(list).toHaveBeenCalledWith("remote", "/C:/Code", expect.anything()));
  fireEvent.click(screen.getByRole("button", { name: "新建文件" }));
  fireEvent.change(screen.getByRole("textbox", { name: "文件名" }), { target: { value: "New.txt" } });
  fireEvent.click(screen.getByRole("button", { name: "创建" }));
  expect(await screen.findByRole("tab", { name: "New.txt" })).toBeInTheDocument();
});
