import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ImageIcon, X } from "lucide-react";
import clsx from "clsx";

/** Loads an uploaded chat attachment image; `null` when the host cannot serve thumbnails. */
export type ChatAttachmentImageLoader = (savedPath: string, signal: AbortSignal) => Promise<Blob>;

export const ChatAttachmentImageContext = createContext<ChatAttachmentImageLoader | null>(null);

// Matches the raster formats the host serves from /chat/attachments/image.
const CHAT_ATTACHMENT_IMAGE_RE = /\.(?:png|jpe?g|gif|webp|bmp|avif)$/i;

export function isChatAttachmentImagePath(path: string) {
  return CHAT_ATTACHMENT_IMAGE_RE.test(path.trim());
}

type ImageState = { status: "loading" | "failed"; url?: undefined } | { status: "ready"; url: string };

function useChatAttachmentImageUrl(loader: ChatAttachmentImageLoader | null, savedPath: string): ImageState {
  const [state, setState] = useState<ImageState>({ status: "loading" });

  useEffect(() => {
    if (!loader) return undefined;
    const controller = new AbortController();
    let objectUrl = "";
    setState({ status: "loading" });
    loader(savedPath, controller.signal)
      .then((blob) => {
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setState({ status: "ready", url: objectUrl });
      })
      .catch(() => {
        if (!controller.signal.aborted) setState({ status: "failed" });
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [loader, savedPath]);

  return loader ? state : { status: "failed" };
}

type TileProps = {
  savedPath: string;
  filename: string;
  variant: "composer" | "bubble";
  /** Rendered instead of the thumbnail when the image cannot be shown. */
  fallback: ReactNode;
  /** Optional corner control, such as remove or delete. */
  action?: ReactNode;
};

/** Square thumbnail of an image attachment; tapping it opens the enlarged view. */
export function ChatAttachmentImageTile({ savedPath, filename, variant, fallback, action }: TileProps) {
  const loader = useContext(ChatAttachmentImageContext);
  const image = useChatAttachmentImageUrl(loader, savedPath);
  const [enlarged, setEnlarged] = useState(false);

  if (image.status === "failed") return <>{fallback}</>;

  const sizeClassName = variant === "composer" ? "h-14 w-14" : "h-32 w-32";
  return (
    <span className={clsx("chat-attachment-image group relative inline-flex shrink-0", sizeClassName)} title={savedPath}>
      <button
        type="button"
        aria-label={`查看图片 ${filename}`}
        disabled={image.status !== "ready"}
        onClick={() => setEnlarged(true)}
        className={clsx(
          "block h-full w-full overflow-hidden rounded-lg border bg-[var(--workbench-panel-elevated-bg)]",
          variant === "composer" ? "border-[var(--workbench-hairline)]" : "border-[var(--border)]",
          image.status === "ready" ? "cursor-zoom-in" : "animate-pulse",
        )}
      >
        {image.status === "ready" ? (
          <img src={image.url} alt={filename} draggable={false} className="h-full w-full object-cover" />
        ) : (
          <span className="flex h-full w-full items-center justify-center text-[var(--muted)]">
            <ImageIcon className="h-5 w-5" aria-hidden="true" />
          </span>
        )}
      </button>
      {action ? <span className="absolute right-1 top-1 flex">{action}</span> : null}
      {enlarged && image.status === "ready" ? (
        <ChatImageLightbox url={image.url} filename={filename} onClose={() => setEnlarged(false)} />
      ) : null}
    </span>
  );
}

type LightboxProps = {
  url: string;
  filename: string;
  onClose: () => void;
};

/** Full-window image view, portalled to body so panel backdrops and chat zoom cannot confine it. */
export function ChatImageLightbox({ url, filename, onClose }: LightboxProps) {
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeButtonRef.current?.focus();
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      onCloseRef.current();
    };
    document.addEventListener("keydown", closeOnEscape, true);
    return () => {
      document.removeEventListener("keydown", closeOnEscape, true);
      if (previousFocus?.isConnected) previousFocus.focus();
    };
  }, []);

  const lightbox = (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`图片预览 ${filename}`}
      className="fixed inset-0 z-[1000] flex flex-col items-center justify-center gap-3 bg-black/85 p-4"
      onClick={(event) => {
        // React events bubble through portals; keep clicks away from the chat row underneath.
        event.stopPropagation();
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <button
        ref={closeButtonRef}
        type="button"
        aria-label="关闭图片预览"
        onClick={onClose}
        className="absolute right-3 top-3 inline-flex h-9 w-9 items-center justify-center rounded-full bg-white/10 text-white hover:bg-white/20"
      >
        <X className="h-5 w-5" />
      </button>
      <img
        src={url}
        alt={filename}
        className="max-h-[calc(100%-3rem)] max-w-full rounded-md object-contain shadow-2xl"
      />
      <p className="max-w-full truncate text-sm text-white/80">{filename}</p>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(lightbox, document.body) : lightbox;
}
