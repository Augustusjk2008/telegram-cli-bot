import { lazy, Suspense } from "react";
import { buildFileDownloadUrl } from "../../utils/fileLinks";
import type { PluginRenderResult } from "../../services/types";

const MidiPlayer = lazy(() => import("./MidiPlayer"));

type Props = {
  botAlias: string;
  view: Extract<PluginRenderResult, { renderer: "media" }>;
  inputPayload?: Record<string, unknown>;
  mediaUrl?: string;
};

export function MediaView({ botAlias, view, mediaUrl, inputPayload = {} }: Props) {
  const { path, mediaType } = view.payload;
  const sourcePath = typeof inputPayload.path === "string" && inputPayload.path.trim()
    ? inputPayload.path
    : path;
  const src = mediaUrl ?? buildFileDownloadUrl(botAlias, sourcePath, true);

  return (
    <div data-testid="plugin-media-view" className="flex h-full min-h-0 flex-col gap-4 overflow-auto p-4">
      <div className="min-w-0">
        <div className="truncate text-sm font-medium text-[var(--text)]">{view.title}</div>
        <div className="truncate text-xs text-[var(--muted)]" title={path}>{path}</div>
      </div>
      {mediaType === "video" ? (
        <video
          data-testid="plugin-video"
          className="max-h-full w-full rounded-lg bg-[var(--media-background)] object-contain"
          controls
          playsInline
          preload="metadata"
          src={src}
        >
          当前浏览器不支持视频播放。
        </video>
      ) : mediaType === "midi" ? (
        <div className="flex min-h-32 items-center justify-center rounded-lg bg-[var(--surface-strong)] p-6">
          <Suspense fallback={<p role="status" className="text-xs text-[var(--muted)]">正在加载 MIDI 播放器…</p>}>
            <MidiPlayer src={src} fileName={view.title} />
          </Suspense>
        </div>
      ) : (
        <div className="flex min-h-32 items-center justify-center rounded-lg bg-[var(--surface-strong)] p-6">
          <audio data-testid="plugin-audio" className="w-full" controls preload="metadata" src={src}>
            当前浏览器不支持音频播放。
          </audio>
        </div>
      )}
    </div>
  );
}
