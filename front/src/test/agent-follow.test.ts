import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatTranscript } from "../chat/chatHost";
import { useTurnTrace } from "../chat/useTurnTrace";
import { readSteps } from "../chat/workSteps";
import type { ChatMessage, ChatTraceEvent, FileReadResult } from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { toolCallView } from "../utils/toolCallView";
import { compareTexts, findChange, findTexts, hasTexts } from "../workbench/follow/changedLines";
import { readFollowedFile, resolveFollowPath, type FollowWorkspace } from "../workbench/follow/followFiles";
import { placesOf } from "../workbench/follow/followMoves";
import { FollowPlayer, type FollowedPlace } from "../workbench/follow/followPlayer";

const call = (id: string, toolName: string, payload: Record<string, unknown>, more: Partial<ChatTraceEvent> = {}): ChatTraceEvent => (
  { kind: "tool_call", callId: id, toolName, rawType: "tool_use", summary: toolName, payload, ...more }
);
const result = (id: string, content = "ok", failed = false): ChatTraceEvent => (
  { kind: "tool_result", callId: id, summary: content, payload: { content, ...(failed ? { is_error: true } : {}) } }
);
const read = (id: string, path: string, offset: number, limit: number) => call(id, "Read", { file_path: path, offset, limit });
const edit = (id: string, path: string, before: string, after: string) => call(id, "Edit", { file_path: path, old_string: before, new_string: after });
const run = (id: string, command: string) => call(id, "Bash", { command });

const numbered = (count: number, changes: Record<number, string> = {}) => (
  `${Array.from({ length: count }, (_, index) => changes[index + 1] ?? `line ${index + 1}`).join("\n")}\n`
);

describe("changed lines", () => {
  it("are found by comparing the file with what it was", () => {
    expect(compareTexts("a\nb\nc\n", "a\nb\nc\n")).toBeNull();
    expect(compareTexts("a\nb\nc\n", "a\nx\ny\nb\nc\n")).toEqual({ added: [{ from: 2, to: 3 }], cuts: [], removed: 0 });
    expect(compareTexts("a\nb\nc\nd\n", "a\nB\nd\n")).toEqual({ added: [{ from: 2, to: 2 }], cuts: [], removed: 2 });
    expect(compareTexts("a\nb\nc\n", "a\nc\n")).toEqual({ added: [], cuts: [2], removed: 1 });
    expect(compareTexts("a\nb\nc\nd\ne\n", "x\na\nb\nd\ne\n")).toEqual({ added: [{ from: 1, to: 1 }], cuts: [4], removed: 1 });
    expect(compareTexts("a\r\nb\r\n", "a\nb\n")).toBeNull();
  });

  it("are found by the text of the edit, the place closest to the named line first", () => {
    const [change] = (toolCallView(edit("1", "a.ts", "line 5\nline 6", "line 5\nnew\nline 6")) as { files: Parameters<typeof findChange>[1][] }).files;
    expect(findChange("line 1\nline 5\nnew\nline 6\n", change)).toEqual({ added: [{ from: 3, to: 3 }], cuts: [] });
    expect(findChange("line 1\nline 5\nline 6\n", change)).toBeNull();
    expect(findChange("same\n".repeat(9), {
      path: "a.ts", action: "update", added: 1, removed: 0,
      runs: [{ kind: "note", text: "@@ -6,1 +6,2 @@" }, { kind: "add", text: "+same" }],
    })).toEqual({ added: [{ from: 6, to: 6 }], cuts: [] });
  });

  it("are found by the strings of a script that replaced them", () => {
    const old = "export const first = 1;";
    const now = "export const first = 1;\nexport const second = 2;";
    expect(findTexts(`// file\n${now}\n`, [old, now])).toEqual({ added: [{ from: 3, to: 3 }], cuts: [] });
    expect(findTexts(`// file\n${old}\n`, [old])).toBeNull();
    expect(hasTexts(`// file\n${now}\n`, [old, now])).toBe(true);
    expect(hasTexts(`// file\n${old}\n`, [old, now])).toBe(false);
    expect(hasTexts("const second = 2;\n", ["const first = 1;", "const second = 2;"])).toBe(true);
  });
});

describe("the places of a step", () => {
  const places = (...events: ChatTraceEvent[]) => placesOf(readSteps(events)[0]).moves.map(({ kind, path, lines, done }) => ({ kind, path, lines, done }));

  it("are known at once when the call names its lines, and only with its answer otherwise", () => {
    expect(places(read("1", "src/a.ts", 40, 20))).toEqual([{ kind: "read", path: "src/a.ts", lines: { from: 40, to: 59 }, done: false }]);
    expect(places(run("1", "grep -n first src/a.ts"))).toEqual([]);
    expect(places(run("1", "grep -n first src/a.ts"), result("1", "3:first"))).toEqual([{ kind: "read", path: "src/a.ts", lines: undefined, done: true }]);
  });

  it("leave out what cannot be shown", () => {
    expect(places(read("1", "src/a.ts", 40, 20), result("1", "File does not exist.", true))).toEqual([]);
    expect(places(run("1", "npm test"))).toEqual([]);
    expect(places(call("1", "apply_patch", {
      input: "*** Begin Patch\n*** Update File: a.ts\n@@\n-old\n+new\n*** Delete File: b.ts\n*** Add File: c.ts\n+first\n*** End Patch",
    }))).toEqual([
      { kind: "edit", path: "a.ts", lines: undefined, done: false },
      { kind: "edit", path: "c.ts", lines: undefined, done: false },
    ]);
  });
});

describe("following a turn", () => {
  let files: Record<string, string>;
  let shown: string[];
  let places: FollowedPlace[];
  let readCall: ReturnType<typeof vi.fn<(event: ChatTraceEvent) => Promise<ChatTraceEvent | null>>>;
  let player: FollowPlayer;

  beforeEach(() => {
    vi.useFakeTimers();
    files = { "a.ts": numbered(200), "b.ts": numbered(200) };
    shown = [];
    places = [];
    readCall = vi.fn(async () => null);
    player = new FollowPlayer({
      resolve: (path) => path,
      read: async (path) => path in files ? { path, text: files[path] } : null,
      readCall,
      show: (place) => {
        places.push(place);
        shown.push(`${place.file.path}:${place.mark.from} ${place.note}`);
      },
    });
  });

  afterEach(() => {
    player.stop();
    vi.useRealTimers();
  });

  const follow = (turn: string, trace: ChatTraceEvent[], running = true) => {
    player.update(turn, readSteps(trace), running);
    return vi.advanceTimersByTimeAsync(0);
  };

  it("shows every edit in its order and of the reads only the newest", async () => {
    const trace = [read("1", "a.ts", 10, 5)];
    await follow("t", trace);
    expect(shown).toEqual(["a.ts:10 查看 10–14 行"]);

    trace.push(result("1"), read("2", "a.ts", 50, 5), result("2"), read("3", "b.ts", 90, 5), result("3"));
    await follow("t", trace);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(shown.slice(1)).toEqual(["b.ts:90 查看 90–94 行"]);

    shown.length = 0;
    files["a.ts"] = numbered(200, { 20: "new 20", 120: "new 120" });
    files["b.ts"] = numbered(200, { 7: "new 7" });
    trace.push(edit("4", "a.ts", "line 20", "new 20"), result("4"), edit("5", "b.ts", "line 7", "new 7"), result("5"), read("6", "b.ts", 1, 3), result("6"));
    await follow("t", trace);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(shown).toEqual(["a.ts:20 修改 +1 −1", "b.ts:7 修改 +1 −1", "b.ts:1 查看 1–3 行"]);
  });

  it("goes to the place of an edit before it is made and marks the lines after it", async () => {
    const trace = [edit("1", "a.ts", "line 20\nline 21", "line 20\nnew\nline 21")];
    await follow("t", trace);
    files["a.ts"] = numbered(200, { 20: "line 20\nnew" });
    trace.push(result("1"));
    await follow("t", trace);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(shown).toEqual(["a.ts:21 正在修改", "a.ts:21 修改 +1"]);
    expect(places[1].mark.lines).toEqual([{ from: 21, to: 21 }]);
  });

  it("shows what a command has written while the command still runs, and only once", async () => {
    files["run.mjs"] = "const a = 1;\nconsole.log(a);\n";
    files["a.ts"] = numbered(200, { 9: "const later = 9;" });
    const trace = [
      run("1", "cat > run.mjs <<'EOF'\nconst a = 1;\nconsole.log(a);\nEOF\nnode run.mjs"),
      run("2", "python3 - <<'EOF'\np = 'a.ts'\ns = open(p).read()\nopen(p, 'w').write(s.replace('const first = 1;', 'const later = 9;'))\nEOF\nnpm test"),
    ];
    await follow("t", trace.slice(0, 1));
    await follow("t", trace);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(shown).toEqual(["run.mjs:1 修改 +2", "a.ts:9 修改 +1"]);

    trace.push(result("1"), result("2"));
    await follow("t", trace);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(shown).toHaveLength(2);
  });

  it("finds the lines of a script whose file was first seen after it had changed", async () => {
    const trace = [run("1", "python3 - <<'EOF'\np = 'a.ts'\nt = open(p).read().replace('line 30', 'line thirty')\nopen(p, 'w').write(t)\nEOF")];
    await follow("t", trace);
    files["a.ts"] = numbered(200, { 30: "line thirty" });
    trace.push(result("1"));
    await follow("t", trace);
    await vi.advanceTimersByTimeAsync(9_000);
    expect(shown).toEqual(["a.ts:0 正在修改", "a.ts:30 修改 +1 −1"]);
  });

  it("starts at the last place of a turn it finds running and never replays a finished one", async () => {
    const trace = [read("1", "a.ts", 10, 5), result("1"), read("2", "b.ts", 90, 5), result("2")];
    await follow("old", trace, false);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(shown).toEqual([]);
    await follow("new", trace);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(shown).toEqual(["b.ts:90 查看 90–94 行"]);
  });

  it("never goes back to an older step, whatever else the turn is made of", async () => {
    const say = (id: string): ChatTraceEvent => ({ id, kind: "commentary", summary: `remark ${id}` });
    const older = [
      say("s1"), run("1", "sleep 900"), say("s2"),
      Object.assign(edit("2", "a.ts", "li…", "ne…"), { payloadChars: 9_000 }), result("2"),
      ...["3", "4", "5", "6", "7", "8"].flatMap((id) => [say(`s${id}`), read(id, "b.ts", Number(id), 1), result(id)]),
    ];
    const newer = [say("s9"), read("9", "a.ts", 70, 5), result("9")];
    // A turn that runs elsewhere is read as a whole again and again, so none of its events stay the same.
    const copy = (trace: ChatTraceEvent[]) => trace.map((event) => ({ ...event }));
    await follow("t", copy(older));
    await vi.advanceTimersByTimeAsync(5_000);
    await follow("t", copy([...older, ...newer]));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(shown).toEqual(["b.ts:8 查看第 8 行", "a.ts:70 查看 70–74 行"]);
    expect(readCall).not.toHaveBeenCalled();
  });

  it("knows a call by its turn, because Codex counts them from the start each time", async () => {
    await follow("one", [read("item_0", "a.ts", 10, 5), result("item_0")]);
    await vi.advanceTimersByTimeAsync(5_000);
    await follow("two", []);
    await follow("two", [read("item_0", "b.ts", 30, 5), result("item_0")]);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(shown).toEqual(["a.ts:10 查看 10–14 行", "b.ts:30 查看 30–34 行"]);
  });

  it("asks for the full text of a shortened edit and keeps later steps waiting for it", async () => {
    const full = edit("1", "a.ts", "line 150", "new 150");
    let answer: (event: ChatTraceEvent) => void = () => {};
    readCall.mockImplementation(() => new Promise((resolve) => { answer = resolve; }));
    files["a.ts"] = numbered(200, { 150: "new 150" });
    const trace = [read("0", "b.ts", 1, 2), result("0"), edit("1", "a.ts", "li…", "ne…"), result("1"), read("2", "b.ts", 60, 5), result("2")];
    Object.assign(trace[2], { payloadChars: 9_000 });
    await follow("t", trace.slice(0, 2));
    await follow("t", trace);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(shown).toEqual(["b.ts:1 查看 1–2 行"]);
    answer(full);
    await vi.advanceTimersByTimeAsync(4_000);
    expect(shown.slice(1)).toEqual(["a.ts:150 修改 +1 −1", "b.ts:60 查看 60–64 行"]);
    expect(readCall).toHaveBeenCalledOnce();
  });

  it("stays while someone looks around", async () => {
    await follow("t", [read("1", "a.ts", 10, 5), result("1")]);
    player.hold(5_000);
    await follow("t", [read("1", "a.ts", 10, 5), result("1"), read("2", "b.ts", 30, 5), result("2")]);
    await vi.advanceTimersByTimeAsync(4_900);
    expect(shown).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(200);
    expect(shown[1]).toBe("b.ts:30 查看 30–34 行");
  });
});

it("a turn that runs elsewhere is read again and again, however fast its events come", async () => {
  vi.useFakeTimers();
  try {
    const events = Array.from({ length: 40 }, (_, index) => read(String(index), "a.ts", index + 1, 1));
    let count = 1;
    const getMessageTrace = vi.fn(async () => ({ trace: events.slice(0, count) }));
    const transcript = { client: { getMessageTrace }, sessionId: "", agentId: "main" } as unknown as ChatTranscript;
    const answer = (): ChatMessage => ({ id: "answer", role: "assistant", text: "", createdAt: "", state: "streaming", meta: { traceCount: count } });
    const { result, rerender } = renderHook(() => useTurnTrace("main", transcript, answer(), true));
    for (; count < 11; count += 1) {
      rerender();
      await act(() => vi.advanceTimersByTimeAsync(1_000));
    }
    expect(getMessageTrace.mock.calls.length).toBeGreaterThanOrEqual(3);
    expect(getMessageTrace.mock.calls.length).toBeLessThanOrEqual(4);
    expect(result.current.trace.length).toBeGreaterThanOrEqual(8);
  } finally {
    vi.useRealTimers();
  }
});

describe("files of the agent", () => {
  const workspace: FollowWorkspace = {
    alias: "main", root: "/repo", start: "/repo/front", windows: false, remote: false, external: false, openPaths: [],
  };

  it("are named the way the editor names them", () => {
    expect(resolveFollowPath(workspace, "/repo/front/src/a.ts", "")).toBe("front/src/a.ts");
    expect(resolveFollowPath(workspace, "src/a.ts", "")).toBe("front/src/a.ts");
    expect(resolveFollowPath(workspace, "a.py", "/repo/bot")).toBe("bot/a.py");
    expect(resolveFollowPath(workspace, "../../etc/hosts", "")).toBeNull();
    expect(resolveFollowPath({ ...workspace, external: true }, "/tmp/a.log", "")).toBe("/tmp/a.log");
    const windows = { ...workspace, root: "C:\\Repo", start: "C:\\Repo", windows: true, openPaths: ["src/Main.ts"] };
    expect(resolveFollowPath(windows, "c:\\repo\\SRC\\main.ts", "")).toBe("src/Main.ts");
  });

  it("are read as a whole, and not at all when they are too long, no text or gone", async () => {
    const answer = (content: string, fileSizeBytes: number): FileReadResult => ({
      content, fileSizeBytes, mode: "cat", isFullContent: true, lastModifiedNs: "7",
    });
    const readFile = vi.fn(async (_alias: string, path: string) => {
      if (path === "gone.ts") throw new Error("404");
      return answer("a\nb", path === "long.log" ? 5_000_000 : 6);
    });
    const readFileFull = vi.fn(async () => answer("a\r\nb\r\n", 6));
    const client = { readFile, readFileFull } as unknown as WebBotClient;

    // The start of a file comes with other line ends, so it is only a first look.
    expect(await readFollowedFile(client, workspace, "a.ts", false)).toMatchObject({ text: "a\r\nb\r\n", lastModifiedNs: "7" });
    expect(readFileFull).toHaveBeenCalledWith("main", "a.ts", { workspaceRelative: true });
    expect(await readFollowedFile(client, workspace, "a.ts", true)).toMatchObject({ text: "a\r\nb\r\n" });
    expect(readFile).toHaveBeenCalledOnce();
    readFileFull.mockClear();
    for (const path of ["long.log", "gone.ts", "logo.png"]) expect(await readFollowedFile(client, workspace, path, false)).toBeNull();
    expect(readFileFull).not.toHaveBeenCalled();
  });
});
