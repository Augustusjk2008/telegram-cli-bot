import type { ChatAttachmentUploadResult } from "./types";

// The raster formats and content types the host serves from /chat/attachments/image
// (`_CHAT_ATTACHMENT_IMAGE_CONTENT_TYPES` in bot/web/files_service.py). SVG stays a plain attachment.
const CHAT_ATTACHMENT_IMAGE_TYPES = new Map([
  [".png", "image/png"],
  [".jpg", "image/jpeg"],
  [".jpeg", "image/jpeg"],
  [".gif", "image/gif"],
  [".webp", "image/webp"],
  [".avif", "image/avif"],
  [".bmp", "image/bmp"],
]);

/** The host refuses to serve larger images (`CHAT_ATTACHMENT_IMAGE_MAX_BYTES`), which then stay chips. */
const CHAT_ATTACHMENT_IMAGE_MAX_BYTES = 25 * 1024 * 1024;

const UPLOADED_CHAT_IMAGES_MAX_BYTES = 64 * 1024 * 1024;

function chatAttachmentImageType(path: string) {
  const extension = /\.[^.\\/]+$/.exec(path.trim())?.[0].toLowerCase();
  return extension ? CHAT_ATTACHMENT_IMAGE_TYPES.get(extension) : undefined;
}

export function isChatAttachmentImagePath(path: string) {
  return chatAttachmentImageType(path) !== undefined;
}

/**
 * Copies of the images a client uploaded, so their thumbnails do not download them back from the host.
 * Least recently shown copies are dropped beyond the byte budget; the host still serves those.
 */
export class UploadedChatImages {
  private readonly images = new Map<string, Blob>();
  private totalBytes = 0;

  constructor(private readonly maxBytes = UPLOADED_CHAT_IMAGES_MAX_BYTES) {}

  /** Keeps an image the host previews and stored with the same size; anything else is ignored. */
  async remember(botAlias: string, upload: ChatAttachmentUploadResult, file: Blob): Promise<void> {
    const type = chatAttachmentImageType(upload.savedPath);
    const maxImageBytes = Math.min(CHAT_ATTACHMENT_IMAGE_MAX_BYTES, this.maxBytes);
    if (!type || upload.size <= 0 || upload.size > maxImageBytes || file.size !== upload.size) {
      return;
    }
    let bytes: ArrayBuffer;
    try {
      // A copy in memory still shows after the picked file changes or disappears on disk.
      bytes = await file.arrayBuffer();
    } catch {
      return;
    }
    if (bytes.byteLength !== upload.size) {
      return;
    }
    const key = imageKey(botAlias, upload.savedPath);
    const image = new Blob([bytes], { type });
    this.drop(key);
    this.images.set(key, image);
    this.totalBytes += image.size;
    for (const [oldestKey] of this.images) {
      if (this.totalBytes <= this.maxBytes) {
        break;
      }
      this.drop(oldestKey);
    }
  }

  get(botAlias: string, savedPath: string): Blob | undefined {
    const key = imageKey(botAlias, savedPath);
    const image = this.images.get(key);
    if (image) {
      this.images.delete(key);
      this.images.set(key, image);
    }
    return image;
  }

  forget(botAlias: string, savedPath: string) {
    this.drop(imageKey(botAlias, savedPath));
  }

  clear() {
    this.images.clear();
    this.totalBytes = 0;
  }

  private drop(key: string) {
    const image = this.images.get(key);
    if (image) {
      this.images.delete(key);
      this.totalBytes -= image.size;
    }
  }
}

function imageKey(botAlias: string, savedPath: string) {
  return JSON.stringify([botAlias, savedPath]);
}
