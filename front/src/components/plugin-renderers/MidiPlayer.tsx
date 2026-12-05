import { useEffect, useRef, useState } from "react";
import { LoaderCircle, Pause, Play } from "lucide-react";
import { createMidiEngine, readMidiDuration, type MidiEngine } from "./midiEngine";

type Props = {
  src: string;
  fileName: string;
};

type Phase = "reading" | "idle" | "starting" | "playing" | "paused" | "ended" | "error";

const PROGRESS_INTERVAL_MS = 200;

function formatTime(seconds: number) {
  const total = Math.max(0, Math.floor(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

function errorText(error: unknown, fallback: string) {
  return error instanceof Error && error.message ? `${fallback}：${error.message}` : fallback;
}

export default function MidiPlayer({ src, fileName }: Props) {
  const [phase, setPhase] = useState<Phase>("reading");
  const [duration, setDuration] = useState(0);
  const [position, setPosition] = useState(0);
  const [synthLoaded, setSynthLoaded] = useState(false);
  const [error, setError] = useState("");
  const midiBytesRef = useRef<ArrayBuffer | null>(null);
  const engineRef = useRef<MidiEngine | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await fetch(src, { credentials: "same-origin", signal: controller.signal });
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        const bytes = await response.arrayBuffer();
        const seconds = readMidiDuration(bytes, fileName);
        if (controller.signal.aborted) {
          return;
        }
        midiBytesRef.current = bytes;
        setDuration(seconds);
        setPhase("idle");
      } catch (caught) {
        if (controller.signal.aborted) {
          return;
        }
        setError(errorText(caught, "无法读取 MIDI 文件"));
        setPhase("error");
      }
    })();
    return () => {
      controller.abort();
      midiBytesRef.current = null;
      engineRef.current?.dispose();
      engineRef.current = null;
      setPhase("reading");
      setPosition(0);
      setDuration(0);
      setSynthLoaded(false);
      setError("");
    };
  }, [fileName, src]);

  useEffect(() => {
    if (phase !== "playing") {
      return;
    }
    const timer = window.setInterval(() => {
      const engine = engineRef.current;
      if (engine) {
        setPosition(Math.min(duration, Math.max(0, engine.currentTime())));
      }
    }, PROGRESS_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [duration, phase]);

  const togglePlayback = () => {
    const engine = engineRef.current;
    if (phase === "playing" && engine) {
      engine.pause();
      setPosition(Math.min(duration, engine.currentTime()));
      setPhase("paused");
      return;
    }
    const startAt = phase === "ended" || position >= duration ? 0 : position;
    if (engine) {
      engine.play(startAt);
      setPosition(startAt);
      setPhase("playing");
      return;
    }
    const bytes = midiBytesRef.current;
    if (!bytes || phase === "starting") {
      return;
    }
    setPhase("starting");
    setError("");
    const isCurrent = () => midiBytesRef.current === bytes;
    const handleEnded = () => {
      if (isCurrent()) {
        setPhase("ended");
      }
    };
    // Called synchronously from the click so the AudioContext is created inside the user gesture.
    createMidiEngine(bytes, fileName, handleEnded).then(
      (created) => {
        if (!isCurrent()) {
          created.dispose();
          return;
        }
        engineRef.current = created;
        created.play(startAt);
        setSynthLoaded(true);
        setPosition(startAt);
        setPhase("playing");
      },
      (caught: unknown) => {
        if (!isCurrent()) {
          return;
        }
        setError(errorText(caught, "MIDI 合成器启动失败"));
        setPhase("idle");
      },
    );
  };

  const seek = (seconds: number) => {
    setPosition(seconds);
    if (phase === "ended") {
      setPhase("paused");
    }
    engineRef.current?.seek(seconds);
  };

  const playing = phase === "playing";
  const ready = phase === "idle" || phase === "paused" || phase === "ended" || playing;
  const shownPosition = phase === "ended" ? duration : Math.min(position, duration);
  let status = "MIDI 由浏览器使用 GeneralUser GS 音色库合成，首次播放需加载约 8 MB 音色数据。";
  if (phase === "reading") {
    status = "正在读取 MIDI 文件…";
  } else if (phase === "starting") {
    status = "正在加载音色库…";
  } else if (synthLoaded) {
    status = "MIDI 由浏览器使用 GeneralUser GS 音色库合成。";
  }

  return (
    <div data-testid="plugin-midi" className="flex w-full flex-col gap-3">
      <div className="flex items-center gap-3">
        <button
          type="button"
          aria-label={playing ? "暂停" : "播放"}
          disabled={!ready}
          onClick={togglePlayback}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] disabled:opacity-40"
        >
          {phase === "starting" || phase === "reading" ? (
            <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />
          ) : playing ? (
            <Pause className="h-4 w-4" aria-hidden="true" />
          ) : (
            <Play className="h-4 w-4" aria-hidden="true" />
          )}
        </button>
        <span className="min-w-9 text-right text-xs tabular-nums text-[var(--muted)]">{formatTime(shownPosition)}</span>
        <input
          type="range"
          aria-label="播放进度"
          aria-valuetext={`${formatTime(shownPosition)} / ${formatTime(duration)}`}
          min={0}
          max={duration}
          step={0.1}
          value={shownPosition}
          disabled={!ready || duration <= 0}
          onChange={(event) => seek(Number(event.target.value))}
          className="h-1.5 min-w-0 flex-1 cursor-pointer accent-[var(--accent)] disabled:cursor-default"
        />
        <span className="min-w-9 text-xs tabular-nums text-[var(--muted)]">{formatTime(duration)}</span>
      </div>
      {error ? (
        <p role="alert" className="text-xs text-[var(--status-danger)]">{error}</p>
      ) : (
        <p role="status" className="text-xs text-[var(--muted)]">{status}</p>
      )}
    </div>
  );
}
