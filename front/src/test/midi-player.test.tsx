import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { MediaView } from "../components/plugin-renderers/MediaView";
import type { MidiEngine } from "../components/plugin-renderers/midiEngine";

const synth = vi.hoisted(() => ({
  readMidiDuration: vi.fn(),
  createMidiEngine: vi.fn(),
}));

vi.mock("../components/plugin-renderers/midiEngine", () => synth);

const view = {
  pluginId: "media-player",
  viewId: "player",
  title: "theme.mid",
  renderer: "media",
  mode: "snapshot",
  payload: { path: "songs/theme.mid", mediaType: "midi" },
} as const;

function fakeEngine() {
  return {
    currentTime: vi.fn<() => number>(() => 0),
    isPlaying: vi.fn<() => boolean>(() => false),
    play: vi.fn<(fromSeconds?: number) => void>(),
    pause: vi.fn<() => void>(),
    seek: vi.fn<(seconds: number) => void>(),
    dispose: vi.fn<() => void>(),
  } satisfies MidiEngine;
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn(async () => ({ ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(4) }));
  vi.stubGlobal("fetch", fetchMock);
  synth.readMidiDuration.mockReturnValue(125);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

test("plays a MIDI file with one synthesizer, seeks, restarts after the end and releases it", async () => {
  const engine = fakeEngine();
  let ended = () => {};
  synth.createMidiEngine.mockImplementation(async (_bytes: ArrayBuffer, _name: string, onEnded: () => void) => {
    ended = onEnded;
    return engine;
  });

  const { unmount } = render(<MediaView botAlias="main" view={view} mediaUrl="/files/theme.mid" />);

  expect(await screen.findByText("2:05")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith("/files/theme.mid", expect.objectContaining({ credentials: "same-origin" }));

  fireEvent.click(screen.getByRole("button", { name: "播放" }));
  expect(await screen.findByRole("button", { name: "暂停" })).toBeEnabled();
  expect(synth.createMidiEngine).toHaveBeenCalledWith(expect.any(ArrayBuffer), "theme.mid", expect.any(Function));
  expect(engine.play).toHaveBeenLastCalledWith(0);

  fireEvent.change(screen.getByRole("slider", { name: "播放进度" }), { target: { value: "60" } });
  expect(engine.seek).toHaveBeenLastCalledWith(60);

  act(() => ended());
  fireEvent.click(await screen.findByRole("button", { name: "播放" }));
  expect(engine.play).toHaveBeenLastCalledWith(0);
  expect(synth.createMidiEngine).toHaveBeenCalledTimes(1);

  unmount();
  expect(engine.dispose).toHaveBeenCalledTimes(1);
});

test("shows a synthesizer start failure and lets the user retry", async () => {
  synth.createMidiEngine.mockRejectedValueOnce(new Error("音色库加载失败（HTTP 404）"));
  synth.createMidiEngine.mockResolvedValueOnce(fakeEngine());

  render(<MediaView botAlias="main" view={view} mediaUrl="/files/theme.mid" />);
  fireEvent.click(await screen.findByRole("button", { name: "播放" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("MIDI 合成器启动失败：音色库加载失败（HTTP 404）");
  fireEvent.click(screen.getByRole("button", { name: "播放" }));
  expect(await screen.findByRole("button", { name: "暂停" })).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
