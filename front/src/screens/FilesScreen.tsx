import type { MobileFilePreviewRequest } from "../hooks/useMobileFilePreview";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { clsx } from "clsx";
import { ChevronLeft, FilePlus, FolderOpen, FolderPlus, House, Upload } from "lucide-react";
import { FileEditorSurface } from "../components/FileEditorSurface";
import { FileList } from "../components/FileList";
import { FileNameDialog } from "../components/FileNameDialog";
import { SurfacePanel } from "../components/SurfacePanel";
import { ToolbarButton } from "../components/ToolbarButton";
import { TransferProgressBar } from "../components/TransferProgressBar";
import type {
  CodeLocation,
  CodeNavigationIntent,
  FileDownloadProgress,
  DirectoryListing,
  FileEntry,
  FileReadOptions,
  FileUploadProgress,
  InlineCompletionConfig,
  RemoteWorkspace,
  WorkspaceDocumentCloseItem,
} from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { joinRemotePath, parentRemotePath } from "../services/remoteWorkspace";
import { inferFileEditorLanguageId } from "../utils/fileEditorLanguage";
import { isAbortError } from "../utils/errorMessage";
import { isAbsolutePathInput } from "../utils/pathInput";
import { deletePathWithReadonlyConfirmation } from "../utils/deletePath";
import { formatTransferDetail } from "../utils/transferProgress";
import { confirmLargeFileUpload } from "../utils/fileUploadConfirmation";
import { useLanguageServerStatus } from "../workbench/useLanguageServerStatus";

type Props = {
  botAlias: string;
  /** Shown instead of the alias when the Bot has a display name. */
  botName?: string;
  client: WebBotClient;
  structureOnly?: boolean;
  canWriteFiles?: boolean;
  canBrowseExternalPaths?: boolean;
  canOpenSystemFolder?: boolean;
  canUseInlineCompletion?: boolean;
  remoteWorkspace?: RemoteWorkspace;
  reconnectRevision?: number;
  onDirtyChange?: (dirty: boolean) => void;
  onRequestMobilePreview: (request: MobileFilePreviewRequest) => void;
};

type EditorDocumentSnapshot = {
  version: number;
  content: string;
};

type EditorFile = {
  name: string;
  filename: string;
  options?: FileReadOptions;
  directory?: string;
};

type ActiveEditorDocument = {
  snapshot: EditorDocumentSnapshot;
  activation: number;
};

type EditorDocumentScope = {
  history: Map<string, EditorDocumentSnapshot>;
  active: Map<string, ActiveEditorDocument>;
  pendingResolves: Set<Promise<unknown>>;
  closeBarrier: Promise<void> | null;
  nextActivation: number;
};

type EditorDocumentScopeBinding = {
  client: WebBotClient;
  botAlias: string;
  root: string;
  scope: EditorDocumentScope;
};

const WORKSPACE_DOCUMENT_CLOSE_BATCH_SIZE = 64;
const editorDocumentScopesByClient = new WeakMap<WebBotClient, Map<string, EditorDocumentScope>>();

function editorDocumentScopeKey(botAlias: string, root: string) {
  return `${botAlias}\n${root}`;
}

function getEditorDocumentScope(client: WebBotClient, botAlias: string, root: string) {
  let scopes = editorDocumentScopesByClient.get(client);
  if (!scopes) {
    scopes = new Map<string, EditorDocumentScope>();
    editorDocumentScopesByClient.set(client, scopes);
  }
  const key = editorDocumentScopeKey(botAlias, root);
  let scope = scopes.get(key);
  if (!scope) {
    scope = {
      history: new Map<string, EditorDocumentSnapshot>(),
      active: new Map<string, ActiveEditorDocument>(),
      pendingResolves: new Set<Promise<unknown>>(),
      closeBarrier: null,
      nextActivation: 0,
    };
    scopes.set(key, scope);
  }
  return scope;
}

function syncEditorDocumentSnapshot(scope: EditorDocumentScope, path: string, content: string) {
  const previous = scope.history.get(path);
  if (previous?.content === content) {
    return previous;
  }
  const next: EditorDocumentSnapshot = {
    version: previous ? previous.version + 1 : 1,
    content,
  };
  scope.history.set(path, next);
  return next;
}

function activateEditorDocument(scope: EditorDocumentScope, path: string, snapshot: EditorDocumentSnapshot) {
  scope.nextActivation += 1;
  scope.active.set(path, { snapshot, activation: scope.nextActivation });
}

function chunkWorkspaceDocumentCloseItems<T>(items: readonly T[]) {
  const chunks: T[][] = [];
  for (let index = 0; index < items.length; index += WORKSPACE_DOCUMENT_CLOSE_BATCH_SIZE) {
    chunks.push(items.slice(index, index + WORKSPACE_DOCUMENT_CLOSE_BATCH_SIZE));
  }
  return chunks;
}

export async function closeWorkspaceDocumentsInBatches(
  client: Pick<WebBotClient, "closeWorkspaceDocuments">,
  botAlias: string,
  documents: readonly WorkspaceDocumentCloseItem[],
) {
  for (const batch of chunkWorkspaceDocumentCloseItems(documents)) {
    await client.closeWorkspaceDocuments(botAlias, { documents: batch });
  }
}

async function waitForPendingCodeNavigation(scope: EditorDocumentScope) {
  while (scope.pendingResolves.size > 0) {
    await Promise.allSettled(Array.from(scope.pendingResolves));
  }
}

async function waitForCloseBarrier(scope: EditorDocumentScope) {
  while (true) {
    const barrier = scope.closeBarrier;
    if (!barrier) {
      return;
    }
    await barrier;
    if (barrier === scope.closeBarrier) {
      return;
    }
  }
}

function queueEditorDocumentClose(
  client: WebBotClient,
  botAlias: string,
  scope: EditorDocumentScope,
  paths?: readonly string[],
) {
  const previousBarrier = scope.closeBarrier || Promise.resolve();
  const requestedPaths = paths ? new Set(paths) : null;
  const task = previousBarrier.then(async () => {
    await waitForPendingCodeNavigation(scope);
    const entries = Array.from(scope.active.entries())
      .filter(([path]) => !requestedPaths || requestedPaths.has(path));
    for (const batch of chunkWorkspaceDocumentCloseItems(entries)) {
      await closeWorkspaceDocumentsInBatches(client, botAlias, batch.map(([path, active]) => ({
        path,
        version: active.snapshot.version,
      })));
      batch.forEach(([path, active]) => {
        if (scope.active.get(path) === active) {
          scope.active.delete(path);
        }
      });
    }
  });
  scope.closeBarrier = task.then(() => undefined, () => undefined);
  return task;
}

function joinBrowserPath(basePath: string, name: string) {
  if (!basePath || basePath === "/") {
    return `/${name}`;
  }
  if (/^[A-Za-z]:[\\/]?$/.test(basePath)) {
    return `${basePath.replace(/[\\/]+$/, "\\")}${name}`;
  }
  const separator = basePath.includes("\\") ? "\\" : "/";
  return `${basePath.replace(/[\\/]+$/, "")}${separator}${name}`;
}

function getParentBrowserPath(path: string) {
  const normalized = path.replace(/[\\/]+$/, "");
  if (!normalized || normalized === "/") {
    return normalized || "/";
  }
  const parts = normalized.split(/[\\/]+/);
  if (parts.length <= 1) {
    return normalized;
  }
  if (/^[A-Za-z]:$/.test(parts[0])) {
    return parts.length <= 2 ? `${parts[0]}\\` : `${parts[0]}\\${parts.slice(1, -1).join("\\")}`;
  }
  if (normalized.startsWith("/")) {
    return `/${parts.slice(1, -1).join("/")}` || "/";
  }
  return parts.slice(0, -1).join("/");
}

type ActiveDownload = FileDownloadProgress & {
  filename: string;
};

type ActiveUpload = FileUploadProgress & {
  filename: string;
};

type TransferProgressPanelProps = {
  verb: "上传" | "下载";
  filename: string;
  transferredBytes: number;
  totalBytes?: number;
  percent?: number;
  awaitingServer?: boolean;
  onCancel: () => void;
};

function TransferProgressPanel({
  verb,
  filename,
  transferredBytes,
  totalBytes,
  percent,
  awaitingServer = false,
  onCancel,
}: TransferProgressPanelProps) {
  const detail = formatTransferDetail(transferredBytes, totalBytes);
  return (
    <SurfacePanel
      role="status"
      aria-label={`${verb}进度`}
      className="px-2.5 py-2 text-sm"
    >
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <span className="min-w-0 truncate font-medium">正在{verb} {filename}</span>
        <div className="flex shrink-0 items-center gap-3">
          <span className="font-mono text-xs text-[var(--muted)]">
            {typeof percent === "number" ? `${percent}%` : detail}
          </span>
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-[var(--workbench-hairline)] px-3 py-1.5 text-xs text-[var(--danger)] hover:bg-[var(--workbench-hover-bg)]"
          >
            取消{verb}
          </button>
        </div>
      </div>
      <TransferProgressBar label={`${filename} ${verb}进度`} percent={percent} className="h-2" />
      <div className="mt-1 text-xs text-[var(--muted)]">
        {awaitingServer ? `${detail} · 等待服务器处理` : detail}
      </div>
    </SurfacePanel>
  );
}

export function FilesScreen({
  botAlias,
  botName,
  client,
  structureOnly = false,
  canWriteFiles = true,
  canBrowseExternalPaths = false,
  canOpenSystemFolder = false,
  canUseInlineCompletion = false,
  remoteWorkspace,
  reconnectRevision = 0,
  onDirtyChange,
  onRequestMobilePreview,
}: Props) {
  const [listing, setListing] = useState<DirectoryListing>({ workingDir: "", entries: [] });
  const { workingDir: currentPath, entries: files, isVirtualRoot = false } = listing;
  const [externalPath, setExternalPath] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editorFile, setEditorFile] = useState<EditorFile | null>(null);
  const editorPath = editorFile?.name || "";
  const [editorContent, setEditorContent] = useState("");
  const [savedContent, setSavedContent] = useState("");
  const [editorLoading, setEditorLoading] = useState(false);
  const [editorSaving, setEditorSaving] = useState(false);
  const [editorError, setEditorError] = useState("");
  const [editorStatusText, setEditorStatusText] = useState("");
  const [editorLastModifiedNs, setEditorLastModifiedNs] = useState<string | undefined>(undefined);
  const [editorEncoding, setEditorEncoding] = useState<string | undefined>(undefined);
  const [editorReveal, setEditorReveal] = useState<{ line: number; column: number; requestId: string } | null>(null);
  const [codeNavigationCandidates, setCodeNavigationCandidates] = useState<CodeLocation[]>([]);
  const [codeNavigationMessage, setCodeNavigationMessage] = useState("");
  const [codeNavigationSource, setCodeNavigationSource] = useState("");
  const [createKind, setCreateKind] = useState<"file" | "directory" | null>(null);
  const [pendingName, setPendingName] = useState("");
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState("");
  const [showRenameDialog, setShowRenameDialog] = useState(false);
  const [renameTargetPath, setRenameTargetPath] = useState("");
  const [renameTargetIsDir, setRenameTargetIsDir] = useState(false);
  const [renameValue, setRenameValue] = useState("");
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState("");
  const [downloadProgress, setDownloadProgress] = useState<ActiveDownload | null>(null);
  const [uploadProgress, setUploadProgress] = useState<ActiveUpload | null>(null);
  const [statusText, setStatusText] = useState("");
  const [compressingName, setCompressingName] = useState("");
  const [inlineCompletionConfig, setInlineCompletionConfig] = useState<InlineCompletionConfig | null>(null);
  const listingRequestSeqRef = useRef(0);
  const codeNavigationRequestSeqRef = useRef(0);
  const codeNavigationHoverRequestSeqRef = useRef(0);
  const codeNavigationAbortControllerRef = useRef<AbortController | null>(null);
  const downloadAbortControllerRef = useRef<AbortController | null>(null);
  const uploadAbortControllerRef = useRef<AbortController | null>(null);
  const editorDocumentScopeRef = useRef<EditorDocumentScopeBinding | null>(null);
  const canPreviewFiles = !structureOnly;
  const canMutateFiles = canPreviewFiles && canWriteFiles;
  // Folder compression acts on local folders only.
  const canCompressFiles = canMutateFiles && !remoteWorkspace;
  const languageService = useLanguageServerStatus(client, botAlias, remoteWorkspace ? "" : editorPath);
  const canNavigateImplementation = languageService.status?.implementationSupported === true;

  const abortExplicitCodeNavigation = () => {
    codeNavigationRequestSeqRef.current += 1;
    codeNavigationAbortControllerRef.current?.abort();
    codeNavigationAbortControllerRef.current = null;
  };

  const bindEditorDocumentScope = (root: string) => {
    const current = editorDocumentScopeRef.current;
    if (current?.client === client && current.botAlias === botAlias && current.root === root) {
      return current;
    }
    const binding: EditorDocumentScopeBinding = {
      client,
      botAlias,
      root,
      scope: getEditorDocumentScope(client, botAlias, root),
    };
    editorDocumentScopeRef.current = binding;
    return binding;
  };

  const getCurrentEditorDocumentScope = () => {
    if (remoteWorkspace) return null;
    const current = editorDocumentScopeRef.current;
    if (current?.client === client && current.botAlias === botAlias) {
      return current;
    }
    return currentPath ? bindEditorDocumentScope(currentPath) : null;
  };

  const syncCurrentEditorDocumentSnapshot = (path: string, content: string, binding = getCurrentEditorDocumentScope()) => {
    if (!binding) {
      return { version: 1, content };
    }
    return syncEditorDocumentSnapshot(binding.scope, path, content);
  };

  useEffect(() => {
    setDownloadProgress(null);
    setUploadProgress(null);
    return () => {
      listingRequestSeqRef.current += 1;
      abortExplicitCodeNavigation();
      downloadAbortControllerRef.current?.abort();
      downloadAbortControllerRef.current = null;
      // Leaving the screen must not silently drop an upload; it keeps running, only untracked.
      uploadAbortControllerRef.current = null;
      const binding = editorDocumentScopeRef.current;
      if (binding?.client === client && binding.botAlias === botAlias) {
        void queueEditorDocumentClose(client, botAlias, binding.scope).catch(() => {});
        editorDocumentScopeRef.current = null;
      }
    };
  }, [botAlias, client]);

  useEffect(() => {
    let cancelled = false;
    if (!canUseInlineCompletion) {
      setInlineCompletionConfig(null);
      return () => {
        cancelled = true;
      };
    }
    void client.getInlineCompletionRuntimeConfig(botAlias)
      .then((config) => {
        if (!cancelled) {
          setInlineCompletionConfig(config);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setInlineCompletionConfig(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [botAlias, canUseInlineCompletion, client]);

  const inlineCompletion = useMemo(() => {
    if (!canUseInlineCompletion || !editorPath || !inlineCompletionConfig?.configured) {
      return undefined;
    }
    return {
      editorId: `files:${botAlias}:${editorPath}`,
      path: editorPath,
      languageId: inferFileEditorLanguageId(editorPath),
      lastModifiedNs: editorLastModifiedNs,
      disabled: editorLoading || editorSaving,
      autoTriggerEnabled: inlineCompletionConfig.autoTriggerEnabled,
      manualTriggerEnabled: inlineCompletionConfig.manualTriggerEnabled,
      autoTriggerDelayMs: Math.max(700, inlineCompletionConfig.autoTriggerDelayMs),
      request: (input, signal) => client.requestInlineCompletion(botAlias, input, signal),
    };
  }, [botAlias, canUseInlineCompletion, client, editorLastModifiedNs, editorLoading, editorPath, editorSaving, inlineCompletionConfig]);

  const codeNavigationHover = useMemo(() => {
    if (!editorPath || remoteWorkspace) {
      return undefined;
    }
    return {
      request: async (input: CodeNavigationIntent, signal: AbortSignal) => {
        if (input.path !== editorPath) {
          return false;
        }
        const binding = getCurrentEditorDocumentScope();
        if (binding) {
          await waitForCloseBarrier(binding.scope);
        }
        if (signal.aborted) {
          return false;
        }
        const document = syncCurrentEditorDocumentSnapshot(editorPath, editorContent, binding);
        if (binding) {
          activateEditorDocument(binding.scope, editorPath, document);
        }
        const requestId = `mobile-code-navigation-hover-${Date.now()}-${++codeNavigationHoverRequestSeqRef.current}`;
        const request = client.resolveCodeNavigation(botAlias, {
          kind: "definition",
          requestId,
          document: {
            path: editorPath,
            languageId: inferFileEditorLanguageId(editorPath),
            version: document.version,
            content: document.content,
          },
          position: { line: input.line, column: input.column },
        }, signal);
        binding?.scope.pendingResolves.add(request);
        try {
          const result = await request;
          return !signal.aborted && result.items.some((item) => item.targetType === "workspace" && Boolean(item.path));
        } finally {
          binding?.scope.pendingResolves.delete(request);
        }
      },
    };
  }, [botAlias, client, editorContent, editorPath, remoteWorkspace]);

  async function loadListing(targetPath?: string) {
    const requestSeq = listingRequestSeqRef.current + 1;
    listingRequestSeqRef.current = requestSeq;
    setLoading(true);
    setError("");
    setStatusText("");
    try {
      const nextListing = structureOnly
        ? await client.listFiles(botAlias, targetPath || currentPath || await client.getCurrentPath(botAlias))
        : await client.listFiles(botAlias);
      if (requestSeq !== listingRequestSeqRef.current) {
        return;
      }
      bindEditorDocumentScope(nextListing.workingDir);
      setListing(nextListing);
    } catch (err) {
      if (requestSeq === listingRequestSeqRef.current) {
        setError(err instanceof Error ? err.message : "加载目录失败");
      }
    } finally {
      if (requestSeq === listingRequestSeqRef.current) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    void loadListing();
  }, [botAlias, client, structureOnly, reconnectRevision]);

  const isEditorOpen = Boolean(editorPath);
  const isDirty = isEditorOpen && editorContent !== savedContent;
  // The preview can retain its edit callback across permission changes and editor reads.
  const editorStateRef = useRef({ canMutateFiles, editorFile, isDirty });
  useLayoutEffect(() => {
    editorStateRef.current = { canMutateFiles, editorFile, isDirty };
  }, [canMutateFiles, editorFile, isDirty]);
  useEffect(() => { onDirtyChange?.(isDirty); return () => onDirtyChange?.(false); }, [isDirty, onDirtyChange]);
  useEffect(() => {
    if (!remoteWorkspace || !isDirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [isDirty, remoteWorkspace]);

  const closeCurrentEditorDocumentScope = async (action: string) => {
    abortExplicitCodeNavigation();
    const binding = getCurrentEditorDocumentScope();
    if (!binding) {
      return true;
    }
    try {
      await queueEditorDocumentClose(client, botAlias, binding.scope);
      return true;
    } catch (err) {
      const message = err instanceof Error ? err.message : "关闭请求失败";
      setError(`关闭代码导航文档失败，未${action}：${message}`);
      setStatusText("");
      return false;
    }
  };

  const handleDirClick = async (name: string) => {
    try {
      if (!await closeCurrentEditorDocumentScope("切换目录")) {
        return;
      }
      if (structureOnly) {
        await loadListing(remoteWorkspace ? joinRemotePath(currentPath, name, remoteWorkspace.platform) : joinBrowserPath(currentPath, name));
        return;
      }
      await client.changeDirectory(botAlias, name);
      await loadListing();
    } catch (err) {
      setError(err instanceof Error ? err.message : "切换目录失败");
      setStatusText("");
    }
  };

  const handleBack = async () => {
    try {
      if (!await closeCurrentEditorDocumentScope("返回上级目录")) {
        return;
      }
      if (structureOnly) {
        await loadListing(remoteWorkspace ? parentRemotePath(currentPath, remoteWorkspace.platform) : getParentBrowserPath(currentPath));
        return;
      }
      await client.changeDirectory(botAlias, "..");
      await loadListing();
    } catch (err) {
      setError(err instanceof Error ? err.message : "返回上级目录失败");
      setStatusText("");
    }
  };

  const handleHome = async () => {
    try {
      setError("");
      setStatusText("");
      const workingDir = await client.getCurrentPath(botAlias);
      if (!await closeCurrentEditorDocumentScope("返回工作目录")) {
        return;
      }
      if (structureOnly) {
        await loadListing(workingDir);
        return;
      }
      await client.changeDirectory(botAlias, workingDir);
      await loadListing();
    } catch (err) {
      setError(err instanceof Error ? err.message : "返回工作目录失败");
      setStatusText("");
    }
  };

  const handleNavigateExternalPath = async () => {
    const path = externalPath.trim();
    if (!path || !isAbsolutePathInput(path)) {
      setError("请输入绝对目录路径");
      setStatusText("");
      return;
    }
    try {
      setError("");
      setStatusText("");
      if (!await closeCurrentEditorDocumentScope("切换目录")) {
        return;
      }
      if (structureOnly) {
        await loadListing(path);
      } else {
        await client.changeDirectory(botAlias, path);
        await loadListing();
      }
      setExternalPath("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "跳转目录失败");
      setStatusText("");
    }
  };

  const handleDeleteEntry = async (file: FileEntry) => {
    if (!canMutateFiles) {
      setError("无文件写入权限");
      setStatusText("");
      return;
    }
    const message = file.isDir
      ? `确定删除文件夹 ${file.name} 吗？此操作会递归删除其中的所有内容。`
      : `确定删除文件 ${file.name} 吗？`;
    if (!window.confirm(message)) {
      return;
    }

    setError("");
    setStatusText("");
    try {
      // A remote name resolves against the host's shared browse directory, which another
      // page may have changed since this listing loaded, so name the listed folder.
      const target = remoteWorkspace ? joinRemotePath(currentPath, file.name, remoteWorkspace.platform) : file.name;
      if (!await deletePathWithReadonlyConfirmation((options) => client.deletePath(botAlias, target, options))) {
        return;
      }
      await loadListing();
    } catch (err) {
      setError(err instanceof Error ? err.message : file.isDir ? "删除文件夹失败" : "删除文件失败");
      setStatusText("");
    }
  };

  const handleCompressEntry = async (file: FileEntry) => {
    if (!canCompressFiles || !file.isDir || isVirtualRoot || compressingName) {
      return;
    }
    const requestSeq = listingRequestSeqRef.current;
    setCompressingName(file.name);
    setError("");
    setStatusText("");
    try {
      const result = await client.compressDirectory(botAlias, file.name);
      if (requestSeq !== listingRequestSeqRef.current) {
        return;
      }
      await loadListing();
      if (listingRequestSeqRef.current === requestSeq + 1) {
        setStatusText(`已生成 ${result.path}`);
      }
    } catch (err) {
      if (requestSeq === listingRequestSeqRef.current) {
        setError(err instanceof Error ? err.message : "压缩文件夹失败");
      }
    } finally {
      setCompressingName("");
    }
  };

  const handleDownloadEntry = async (file: FileEntry) => {
    if (!canPreviewFiles) {
      return;
    }
    const controller = new AbortController();
    downloadAbortControllerRef.current?.abort();
    downloadAbortControllerRef.current = controller;
    try {
      setError("");
      setStatusText("");
      setDownloadProgress({
        filename: file.name,
        downloadedBytes: 0,
        ...(typeof file.size === "number" ? { totalBytes: file.size, percent: 0 } : {}),
      });
      await client.downloadFile(botAlias, file.name, (progress) => {
        if (downloadAbortControllerRef.current === controller && !controller.signal.aborted) {
          setDownloadProgress({
            filename: file.name,
            ...progress,
          });
        }
      }, controller.signal);
    } catch (err) {
      if (!isAbortError(err) && downloadAbortControllerRef.current === controller) {
        setError(err instanceof Error ? err.message : "下载文件失败");
        setStatusText("");
      }
    } finally {
      if (downloadAbortControllerRef.current === controller) {
        downloadAbortControllerRef.current = null;
        setDownloadProgress(null);
      }
    }
  };

  const handleCancelDownload = () => {
    const controller = downloadAbortControllerRef.current;
    if (!controller) {
      return;
    }
    controller.abort();
    setDownloadProgress(null);
  };

  const handleUploadEntry = async (file: File) => {
    if (!canMutateFiles || uploadAbortControllerRef.current) {
      return;
    }
    if (!confirmLargeFileUpload(file)) {
      return;
    }
    const controller = new AbortController();
    uploadAbortControllerRef.current = controller;
    setError("");
    setStatusText("");
    setUploadProgress({ filename: file.name, uploadedBytes: 0, totalBytes: file.size, percent: 0 });
    let uploaded = false;
    try {
      await client.uploadFile(botAlias, file, (progress) => {
        if (uploadAbortControllerRef.current === controller && !controller.signal.aborted) {
          setUploadProgress({ filename: file.name, ...progress });
        }
      }, controller.signal);
      uploaded = true;
    } catch (err) {
      if (!isAbortError(err) && uploadAbortControllerRef.current === controller) {
        setError(err instanceof Error && err.message ? err.message : "上传失败");
        setStatusText("");
      }
    }
    if (uploadAbortControllerRef.current !== controller) {
      return;
    }
    uploadAbortControllerRef.current = null;
    setUploadProgress(null);
    if (uploaded) {
      await loadListing();
    }
  };

  const handleCancelUpload = () => {
    const controller = uploadAbortControllerRef.current;
    if (!controller) {
      return;
    }
    controller.abort();
    setUploadProgress(null);
  };

  const handleFileClick = (name: string) => {
    if (!canPreviewFiles) return;
    onRequestMobilePreview({
      origin: "files", botAlias, client, path: name, directory: currentPath,
      ...(!remoteWorkspace ? { supportsWorkspaceFileBase: listing.supportsWorkspaceFileBase === true } : {}),
      onEdit: canMutateFiles ? (filename, isCurrent, options) => handleOpenEditor(name, {
        target: { name, filename, options, directory: currentPath }, isPreviewCurrent: isCurrent,
      }) : undefined,
    });
  };

  const handleOpenWorkdir = async () => {
    setError("");
    setStatusText("");
    try {
      await client.openBotWorkdir(botAlias);
      setStatusText("已请求系统打开工作目录");
    } catch (err) {
      setError(err instanceof Error ? err.message : "系统文件夹打开失败");
    }
  };

  const clearEditor = () => {
    abortExplicitCodeNavigation();
    setEditorFile(null);
    setEditorContent("");
    setSavedContent("");
    setEditorLoading(false);
    setEditorSaving(false);
    setEditorError("");
    setEditorStatusText("");
    setEditorLastModifiedNs(undefined);
    setEditorEncoding(undefined);
    setEditorReveal(null);
    setCodeNavigationCandidates([]);
    setCodeNavigationMessage("");
    setCodeNavigationSource("");
  };

  const handleOpenEditor = async (
    name: string,
    { reveal, navigationSequence, isPreviewCurrent, target = { name, filename: name } }: {
      reveal?: { line: number; column: number; requestId: string };
      navigationSequence?: number;
      isPreviewCurrent?: () => boolean;
      target?: EditorFile;
    } = {},
  ) => {
    if (isPreviewCurrent && !isPreviewCurrent()) return false;
    const editor = editorStateRef.current;
    if (!editor.canMutateFiles) {
      setError("无文件写入权限");
      setStatusText("");
      return false;
    }
    if (editor.editorFile?.name === name && editor.editorFile.directory === target.directory && (reveal || editor.isDirty)) {
      if (reveal) setEditorReveal(reveal);
      return true;
    }
    if (editor.isDirty) {
      setEditorError("当前文件有未保存修改，请先保存后再跳转到其他文件");
      return false;
    }
    setError("");
    setStatusText("");
    setEditorError("");
    setEditorStatusText("");
    if (!isPreviewCurrent) setEditorLoading(true);
    const binding = getCurrentEditorDocumentScope();
    const canApplyRead = () => (
      (!isPreviewCurrent || isPreviewCurrent())
      && editorStateRef.current.canMutateFiles
      && !editorStateRef.current.isDirty
      && (navigationSequence === undefined || codeNavigationRequestSeqRef.current === navigationSequence)
      && (!binding || editorDocumentScopeRef.current === binding)
    );
    try {
      const result = target.options
        ? await client.readFileFull(botAlias, target.filename, target.options)
        : await client.readFileFull(botAlias, target.filename);
      if (!canApplyRead()) return false;
      const content = result.content || "";
      syncCurrentEditorDocumentSnapshot(name, content, binding);
      setEditorFile(target);
      setEditorSaving(false);
      setEditorContent(content);
      setSavedContent(content);
      setEditorLastModifiedNs(result.lastModifiedNs);
      setEditorEncoding(result.encoding);
      setEditorReveal(reveal || null);
      return true;
    } catch (err) {
      if (!canApplyRead()) return false;
      const message = err instanceof Error ? err.message : "读取文件失败";
      setEditorError(message);
      setError(message);
      setStatusText("");
      return false;
    } finally {
      if (!isPreviewCurrent) setEditorLoading(false);
    }
  };

  const clearCodeNavigationOverlay = () => {
    setCodeNavigationCandidates([]);
    setCodeNavigationMessage("");
    setCodeNavigationSource("");
  };

  const openCodeNavigationLocation = async (location: CodeLocation, requestId: string, navigationSequence?: number) => {
    if (location.targetType !== "workspace" || !location.path) {
      return false;
    }
    return handleOpenEditor(location.path, {
      target: editorFile?.directory ? {
        name: location.path, filename: location.path, directory: editorFile.directory,
        options: { expectedDirectory: editorFile.directory },
      } : undefined,
      reveal: { line: location.selectionRange.start.line, column: location.selectionRange.start.column, requestId },
      navigationSequence,
    });
  };

  const handleResolveCodeNavigation = async (input: CodeNavigationIntent) => {
    if (
      !editorPath
      || input.path !== editorPath
      // The mobile editor has no references list.
      || input.kind === "references"
      || (input.kind === "implementation" && !canNavigateImplementation)
    ) {
      return;
    }
    codeNavigationAbortControllerRef.current?.abort();
    const sequence = codeNavigationRequestSeqRef.current + 1;
    codeNavigationRequestSeqRef.current = sequence;
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    codeNavigationAbortControllerRef.current = controller;
    const requestId = `mobile-code-navigation-${Date.now()}-${sequence}`;
    const binding = getCurrentEditorDocumentScope();
    let request: ReturnType<WebBotClient["resolveCodeNavigation"]> | null = null;
    try {
      if (binding) {
        await waitForCloseBarrier(binding.scope);
      }
      if (controller?.signal.aborted || codeNavigationRequestSeqRef.current !== sequence) {
        return;
      }
      const document = syncCurrentEditorDocumentSnapshot(editorPath, editorContent, binding);
      if (binding) {
        activateEditorDocument(binding.scope, editorPath, document);
      }
      request = client.resolveCodeNavigation(botAlias, {
        kind: input.kind,
        requestId,
        document: {
          path: editorPath,
          languageId: inferFileEditorLanguageId(editorPath),
          version: document.version,
          content: document.content,
        },
        position: { line: input.line, column: input.column },
      }, controller?.signal);
      binding?.scope.pendingResolves.add(request);
      const result = await request;
      if (controller?.signal.aborted || codeNavigationRequestSeqRef.current !== sequence) {
        return;
      }
      const semanticItems = result.items.filter((item) => item.targetType === "workspace" && item.path);
      if (semanticItems.length === 1) {
        if (await openCodeNavigationLocation(semanticItems[0], result.requestId || requestId, sequence)) {
          if (controller?.signal.aborted || codeNavigationRequestSeqRef.current !== sequence) {
            return;
          }
          clearCodeNavigationOverlay();
        }
        return;
      }
      if (semanticItems.length > 1) {
        setCodeNavigationCandidates(semanticItems);
        setCodeNavigationMessage("");
        setCodeNavigationSource(input.symbol || `${input.path}:${input.line}:${input.column}`);
        return;
      }
      setCodeNavigationCandidates([]);
      setCodeNavigationMessage(
        result.message || (input.kind === "implementation" ? "未找到语义实现" : "未找到语义定义"),
      );
      setCodeNavigationSource(input.symbol || `${input.path}:${input.line}:${input.column}`);
    } catch (err) {
      if (
        controller?.signal.aborted
        || codeNavigationRequestSeqRef.current !== sequence
        || (err as { name?: string })?.name === "AbortError"
      ) {
        return;
      }
      setCodeNavigationCandidates([]);
      setCodeNavigationMessage(err instanceof Error ? err.message : "代码导航失败");
      setCodeNavigationSource(input.symbol || `${input.path}:${input.line}:${input.column}`);
    } finally {
      if (binding && request) {
        binding.scope.pendingResolves.delete(request);
      }
      if (codeNavigationAbortControllerRef.current === controller) {
        codeNavigationAbortControllerRef.current = null;
      }
    }
  };

  const handleEditorChange = (value: string) => {
    if (!canMutateFiles || value === editorContent) {
      return;
    }
    if (editorPath) {
      syncCurrentEditorDocumentSnapshot(editorPath, value);
    }
    setEditorContent(value);
    setEditorStatusText("");
  };

  const handleCloseEditor = () => {
    if (isDirty && !window.confirm("文件尚未保存，确定放弃修改吗？")) {
      return;
    }
    clearEditor();
  };

  const handleSaveEditor = async () => {
    if (!editorFile) {
      return;
    }
    if (!canMutateFiles) {
      setEditorError("无文件写入权限");
      setEditorSaving(false);
      return;
    }

    setEditorSaving(true);
    setEditorError("");
    try {
      const result = await client.writeFile(
        botAlias, editorFile.filename, editorContent, editorLastModifiedNs, editorEncoding,
        ...(editorFile.options ? [editorFile.options] : []),
      );
      if (editorStateRef.current.editorFile !== editorFile) return;
      setSavedContent(editorContent);
      setEditorLastModifiedNs(result.lastModifiedNs);
      setEditorEncoding(result.encoding || editorEncoding);
      setEditorStatusText("已保存");
      await loadListing();
    } catch (err) {
      if (editorStateRef.current.editorFile === editorFile) setEditorError(err instanceof Error ? err.message : "保存失败");
    } finally {
      if (editorStateRef.current.editorFile === editorFile) setEditorSaving(false);
    }
  };

  const handleOpenCreateDialog = (kind: "file" | "directory") => {
    if (!canMutateFiles) {
      setError("无文件写入权限");
      setStatusText("");
      return;
    }
    setPendingName("");
    setCreateError("");
    setCreateKind(kind);
  };

  const handleCloseCreateDialog = () => {
    if (createBusy) {
      return;
    }
    setCreateKind(null);
    setPendingName("");
    setCreateError("");
  };

  const handleCreateEntry = async () => {
    if (!canMutateFiles) {
      setCreateError("无文件写入权限");
      return;
    }
    setCreateBusy(true);
    setCreateError("");
    setError("");
    setStatusText("");
    try {
      if (createKind === "directory") {
        await client.createDirectory(botAlias, pendingName.trim());
      } else {
        const result = await client.createTextFile(botAlias, pendingName.trim(), "");
        syncCurrentEditorDocumentSnapshot(result.path, "");
        setEditorFile({ name: result.path, filename: result.path });
        setEditorContent("");
        setSavedContent("");
        setEditorError("");
        setEditorStatusText("");
        setEditorLastModifiedNs(result.lastModifiedNs);
      }
      setCreateKind(null);
      setPendingName("");
      await loadListing();
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : createKind === "directory" ? "新建文件夹失败" : "新建文件失败");
    } finally {
      setCreateBusy(false);
    }
  };

  const handleOpenRenameDialog = (path: string, isDir: boolean) => {
    if (!canMutateFiles) {
      setError("无文件写入权限");
      setStatusText("");
      return;
    }
    setRenameTargetPath(path);
    setRenameTargetIsDir(isDir);
    setRenameValue(path);
    setRenameError("");
    setShowRenameDialog(true);
  };

  const handleCloseRenameDialog = () => {
    if (renameBusy) {
      return;
    }
    setShowRenameDialog(false);
    setRenameTargetPath("");
    setRenameTargetIsDir(false);
    setRenameValue("");
    setRenameError("");
  };

  const handleRenameFile = async () => {
    if (!canMutateFiles) {
      setRenameError("无文件写入权限");
      return;
    }
    setRenameBusy(true);
    setRenameError("");
    const oldPath = renameTargetPath;
    const newName = renameValue.trim();
    const binding = getCurrentEditorDocumentScope();
    const oldSnapshot = binding?.scope.history.get(oldPath);
    let oldPathClosed = false;
    abortExplicitCodeNavigation();
    try {
      if (binding && oldSnapshot) {
        activateEditorDocument(binding.scope, oldPath, oldSnapshot);
        try {
          await queueEditorDocumentClose(client, botAlias, binding.scope, [oldPath]);
          oldPathClosed = true;
        } catch (err) {
          const message = err instanceof Error ? err.message : "关闭请求失败";
          setRenameError(`关闭重命名前的代码导航文档失败，未重命名：${message}`);
          return;
        }
      }
      const renamed = await client.renamePath(
        botAlias, remoteWorkspace ? joinRemotePath(currentPath, oldPath, remoteWorkspace.platform) : oldPath, newName,
      );
      // Remote requests name the listed folder (see handleDeleteEntry); keep the listing's relative names.
      const result = remoteWorkspace ? { oldPath, path: newName } : renamed;
      if (binding) {
        binding.scope.history.delete(result.oldPath);
        binding.scope.active.delete(result.oldPath);
        binding.scope.history.delete(result.path);
        binding.scope.active.delete(result.path);
      }
      setShowRenameDialog(false);
      setRenameTargetPath("");
      setRenameTargetIsDir(false);
      setRenameValue("");
      if (editorPath === result.oldPath) {
        syncCurrentEditorDocumentSnapshot(result.path, editorContent, binding);
        setEditorFile({ name: result.path, filename: result.path });
      }
      await loadListing();
    } catch (err) {
      if (oldPathClosed && binding && oldSnapshot) {
        activateEditorDocument(binding.scope, oldPath, oldSnapshot);
      }
      setRenameError(err instanceof Error ? err.message : "重命名失败");
    } finally {
      setRenameBusy(false);
    }
  };

  return (
    <main data-ui-density="compact" className="flex h-full flex-col bg-[var(--workbench-titlebar-bg)]">
      <header className="flex items-center justify-between gap-1 border-b border-[var(--workbench-hairline)] bg-[var(--workbench-titlebar-bg)] px-2 py-1.5">
        <div className="flex min-w-0 items-center gap-1 overflow-hidden">
          {currentPath !== "/" && currentPath !== "." && currentPath !== remoteWorkspace?.root && (!remoteWorkspace || parentRemotePath(currentPath, remoteWorkspace.platform) !== currentPath) && !isVirtualRoot && !isEditorOpen ? (
            <ToolbarButton type="button" size="icon" variant="ghost" onClick={() => void handleBack()} aria-label="返回上级目录">
              <ChevronLeft className="w-5 h-5" />
            </ToolbarButton>
          ) : null}
          <div className="min-w-0">
            <h1 className="truncate text-base leading-5 font-semibold">{botName || botAlias}</h1>
            <p className="truncate text-xs text-[var(--muted)]">{currentPath || "加载中..."}</p>
          </div>
        </div>
        {!isEditorOpen ? (
          <div className="flex shrink-0 items-center gap-1">
            <ToolbarButton
              type="button"
              aria-label="Home"
              title="回到工作目录"
              onClick={() => void handleHome()}
              size="icon"
              variant="plain"
            >
              <House className="w-5 h-5" />
            </ToolbarButton>
            {canMutateFiles && canOpenSystemFolder ? (
              <ToolbarButton
                type="button"
                aria-label="在系统文件夹中打开"
                title="在系统文件夹中打开"
                onClick={() => void handleOpenWorkdir()}
                size="icon"
                variant="plain"
              >
                <FolderOpen className="w-5 h-5" />
              </ToolbarButton>
            ) : null}
            {canMutateFiles && !isVirtualRoot ? (
              <ToolbarButton
                type="button"
                aria-label="新建文件"
                title="新建文件"
                onClick={() => handleOpenCreateDialog("file")}
                size="icon"
                variant="plain"
              >
                <FilePlus className="w-5 h-5" />
              </ToolbarButton>
            ) : null}
            {canMutateFiles && !isVirtualRoot ? (
              <ToolbarButton
                type="button"
                aria-label="新建文件夹"
                title="新建文件夹"
                onClick={() => handleOpenCreateDialog("directory")}
                size="icon"
                variant="plain"
              >
                <FolderPlus className="w-5 h-5" />
              </ToolbarButton>
            ) : null}
            {canMutateFiles && !isVirtualRoot ? (
              <label
                title={uploadProgress ? "正在上传文件" : "上传文件"}
                className={clsx(
                  "inline-flex h-8 w-8 items-center justify-center rounded-md border border-[var(--workbench-hairline)] bg-[var(--workbench-panel-elevated-bg)] text-[var(--text)] transition-colors",
                  uploadProgress
                    ? "cursor-not-allowed opacity-50"
                    : "cursor-pointer hover:border-[var(--workbench-hover-border)] hover:bg-[var(--workbench-hover-bg)]",
                )}
              >
                <Upload className="w-5 h-5" />
                <input
                  aria-label="上传文件"
                  type="file"
                  className="hidden"
                  disabled={Boolean(uploadProgress)}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.currentTarget.value = "";
                    if (file) {
                      void handleUploadEntry(file);
                    }
                  }}
                />
              </label>
            ) : null}
          </div>
        ) : null}
      </header>

      {canBrowseExternalPaths && !structureOnly && !isEditorOpen ? (
        <form
          className="flex items-center gap-1.5 border-b border-[var(--workbench-hairline)] bg-[var(--workbench-titlebar-bg)] px-2 py-1"
          onSubmit={(event) => {
            event.preventDefault();
            void handleNavigateExternalPath();
          }}
        >
          <input
            aria-label="跳转到绝对目录"
            value={externalPath}
            onChange={(event) => setExternalPath(event.target.value)}
            placeholder="输入绝对目录路径"
            className="min-w-0 flex-1 rounded border border-[var(--workbench-hairline)] bg-[var(--surface)] px-3 py-1.5 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
          />
          <button
            type="submit"
            className="rounded border border-[var(--workbench-hairline)] px-3 py-1.5 text-sm text-[var(--text)] hover:bg-[var(--workbench-hover-bg)]"
          >
            跳转
          </button>
        </form>
      ) : null}

      {isEditorOpen ? (
        <FileEditorSurface
          path={editorPath}
          value={editorContent}
          loading={editorLoading}
          saving={editorSaving}
          dirty={isDirty}
          canSave={isDirty}
          statusText={editorStatusText}
          error={editorError}
          inlineCompletion={inlineCompletion}
          codeNavigationHover={codeNavigationHover}
          reveal={editorReveal}
          canNavigateImplementation={canNavigateImplementation}
          onResolveCodeNavigation={remoteWorkspace ? undefined : (input) => void handleResolveCodeNavigation(input)}
          onChange={handleEditorChange}
          onSave={() => void handleSaveEditor()}
          onClose={handleCloseEditor}
        />
      ) : (
        <section className="flex-1 space-y-2 overflow-y-auto p-1.5">
          {error ? (
            <SurfacePanel className="border-[var(--feedback-error-border-light)] bg-[var(--feedback-error-background-subtle)] px-2.5 py-2 text-sm text-[var(--feedback-error-text-deep)] shadow-none">
              {error}
            </SurfacePanel>
          ) : null}
          {compressingName ? (
            <div role="status" className="text-sm text-[var(--muted)]">
              正在压缩 {compressingName}…
            </div>
          ) : null}
          {statusText ? (
            <SurfacePanel role="status" className="border-[var(--feedback-success-border-light)] bg-[var(--feedback-success-background-subtle)] px-2.5 py-2 text-sm text-[var(--feedback-success-text-deep)] shadow-none">
              {statusText}
            </SurfacePanel>
          ) : null}
          {uploadProgress ? (
            <TransferProgressPanel
              verb="上传"
              filename={uploadProgress.filename}
              transferredBytes={uploadProgress.uploadedBytes}
              totalBytes={uploadProgress.totalBytes}
              percent={uploadProgress.percent}
              awaitingServer={uploadProgress.percent === 100}
              onCancel={handleCancelUpload}
            />
          ) : null}
          {downloadProgress ? (
            <TransferProgressPanel
              verb="下载"
              filename={downloadProgress.filename}
              transferredBytes={downloadProgress.downloadedBytes}
              totalBytes={downloadProgress.totalBytes}
              percent={downloadProgress.percent}
              onCancel={handleCancelDownload}
            />
          ) : null}
          {loading ? (
            <div className="py-4 text-center text-[var(--muted)]">加载中...</div>
          ) : (
            <FileList
              files={files}
              onDirClick={(name) => void handleDirClick(name)}
              onFileClick={handleFileClick}
              onEdit={canMutateFiles ? (file) => void handleOpenEditor(file.name) : undefined}
              onRename={canMutateFiles ? (file) => void handleOpenRenameDialog(file.name, file.isDir) : undefined}
              onCompress={canCompressFiles && !isVirtualRoot ? (file) => void handleCompressEntry(file) : undefined}
              compressing={Boolean(compressingName)}
              onDownload={canPreviewFiles ? (file) => void handleDownloadEntry(file) : undefined}
              onDelete={canMutateFiles ? (file) => void handleDeleteEntry(file) : undefined}
              allowDelete={canMutateFiles && !isVirtualRoot}
            />
          )}
        </section>
      )}

      {codeNavigationCandidates.length > 0 || codeNavigationMessage ? (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-[var(--overlay-backdrop-45)] p-0 sm:items-center sm:p-4">
          <section
            role="dialog"
            aria-label="代码跳转"
            className="max-h-[70dvh] w-full overflow-hidden rounded-t-xl border border-[var(--border)] bg-[var(--surface)] shadow-2xl sm:max-w-2xl sm:rounded-xl"
          >
            <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-4 py-3">
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-[var(--text)]">代码跳转</h2>
                <p className="truncate text-xs text-[var(--muted)]">{codeNavigationSource || "当前位置"}</p>
              </div>
              <button
                type="button"
                aria-label="关闭代码跳转"
                onClick={clearCodeNavigationOverlay}
                className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs text-[var(--muted)]"
              >
                关闭
              </button>
            </div>
            {codeNavigationMessage ? (
              <div className="px-4 py-4 text-sm text-[var(--muted)]">{codeNavigationMessage}</div>
            ) : (
              <div className="max-h-[55dvh] overflow-y-auto">
                {codeNavigationCandidates.map((item, index) => (
                  <button
                    key={`${item.path || item.sourceId || "unknown"}:${item.selectionRange.start.line}:${item.selectionRange.start.column}:${item.provider}:${index}`}
                    type="button"
                    onClick={() => {
                      void openCodeNavigationLocation(item, `mobile-candidate-${Date.now()}-${index}`).then((opened) => {
                        if (opened) {
                          clearCodeNavigationOverlay();
                        }
                      });
                    }}
                    className="flex w-full items-start justify-between gap-3 border-b border-[var(--border)] px-4 py-3 text-left"
                  >
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium text-[var(--text)]">{item.path}</span>
                      <span className="mt-1 block text-xs text-[var(--muted)]">
                        第 {item.selectionRange.start.line} 行，列 {item.selectionRange.start.column}
                      </span>
                    </span>
                    <span className="shrink-0 text-xs text-[var(--muted)]">提供者：{item.provider}</span>
                  </button>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : null}

      {canMutateFiles && createKind ? (
        <FileNameDialog
          title={createKind === "directory" ? "新建文件夹" : "新建文件"}
          label={createKind === "directory" ? "文件夹名" : "文件名"}
          value={pendingName}
          confirmText="创建"
          busy={createBusy}
          error={createError}
          onChange={setPendingName}
          onConfirm={() => void handleCreateEntry()}
          onClose={handleCloseCreateDialog}
        />
      ) : null}
      {canMutateFiles && showRenameDialog ? (
        <FileNameDialog
          title={renameTargetIsDir ? "重命名文件夹" : "重命名文件"}
          label={renameTargetIsDir ? "文件夹名" : "文件名"}
          value={renameValue}
          confirmText="重命名"
          busy={renameBusy}
          error={renameError}
          onChange={setRenameValue}
          onConfirm={() => void handleRenameFile()}
          onClose={handleCloseRenameDialog}
        />
      ) : null}
    </main>
  );
}
