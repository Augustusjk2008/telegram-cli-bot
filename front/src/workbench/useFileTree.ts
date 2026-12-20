import { useCallback, useEffect, useRef, useState } from "react";
import type { FileCompressResult, FileCopyResult, FileCreateResult, FileDeleteOptions, FileDownloadProgress, FileEntry, FileEntryChainLink, FileMoveResult, FileRenameResult, FileUploadProgress, RemoteWorkspace } from "../services/types";
import { joinRemotePath, relativeRemotePath } from "../services/remoteWorkspace";
import type { WebBotClient } from "../services/webBotClient";
import { getErrorMessage, isAbortError } from "../utils/errorMessage";
import { confirmLargeFileUploads } from "../utils/fileUploadConfirmation";
import { WORKBENCH_EXPANDED_PATH_RESTORE_LIMIT, WORKBENCH_HIGHLIGHT_DURATION_MS } from "./workbenchTypes";

export type FileTreeNode = {
  path: string;
  name: string;
  isDir: boolean;
  childCount?: number;
  /** Listing hint: the directories below this one that are its only descendants. */
  compactChain?: FileEntryChainLink[];
  size?: number;
  updatedAt?: string;
};

/** Longest run of single-child directories followed when expanding or merging rows. */
export const FILE_TREE_COMPACT_CHAIN_LIMIT = 12;

export type ToggleDirectoryOptions = {
  /** After expanding, keep expanding while a directory holds nothing but one directory. */
  followSingleChildDirectories?: boolean;
};

type FileTreeBranchState = {
  entries: FileTreeNode[];
  loading: boolean;
  loaded: boolean;
  error: string;
};

type BranchLoadOptions = {
  force?: boolean;
  generation?: number;
};

type InFlightBranchLoad = {
  generation: number;
  promise: Promise<FileTreeBranchState>;
};

export type FileTreeDownloadProgress = FileDownloadProgress & {
  path: string;
};

export type FileTreeUploadProgress = FileUploadProgress & {
  filename: string;
  fileIndex: number;
  fileCount: number;
};

const FILE_TREE_UPLOAD_BUSY_MESSAGE = "已有文件正在上传，请等待完成或取消后再试";

export type UseFileTreeResult = {
  rootPath: string;
  loading: boolean;
  error: string;
  rootEntries: FileTreeNode[];
  branches: Record<string, FileTreeBranchState>;
  expandedPaths: string[];
  highlightedPath: string;
  selectedPath: string;
  downloadProgress: FileTreeDownloadProgress | null;
  uploadProgress: FileTreeUploadProgress | null;
  selectPath: (path: string) => void;
  clearSelection: () => void;
  isExpanded: (path: string) => boolean;
  toggleDirectory: (path: string, options?: ToggleDirectoryOptions) => Promise<void>;
  refreshRoot: (options?: { preserveExpandedPaths?: boolean; rootPath?: string }) => Promise<void>;
  refreshTreeAndRoot: (options?: { preserveExpandedPaths?: boolean; rootPath?: string }) => Promise<string>;
  restoreExpandedPaths: (paths: string[]) => Promise<void>;
  revealPath: (path: string) => Promise<void>;
  highlightPath: (path: string) => void;
  createDirectory: (name: string, parentPath?: string) => Promise<void>;
  createFile: (filename: string, content?: string, parentPath?: string) => Promise<FileCreateResult>;
  renameFile: (path: string, newName: string) => Promise<FileRenameResult>;
  copyFile: (path: string) => Promise<FileCopyResult>;
  compressDirectory: (path: string) => Promise<FileCompressResult>;
  moveFile: (path: string, targetParentPath: string) => Promise<FileMoveResult>;
  deletePath: (path: string, options?: FileDeleteOptions) => Promise<void>;
  downloadFile: (path: string) => Promise<void>;
  cancelDownload: () => void;
  /** Resolves false when the batch stopped being tracked because the bot or client changed. */
  uploadFiles: (files: File[], parentPath?: string) => Promise<boolean>;
  cancelUpload: () => void;
};

function joinTreePath(parent: string, name: string) {
  return parent ? `${parent}/${name}` : name;
}

function joinAbsoluteTreePath(rootPath: string, path: string, remote = false, platform?: RemoteWorkspace["platform"]) {
  if (!path) {
    return rootPath;
  }
  return remote ? joinRemotePath(rootPath, path, platform) : `${rootPath.replace(/[\\/]+$/, "")}/${path}`;
}

function parentTreePath(path: string) {
  const lastSlash = path.lastIndexOf("/");
  return lastSlash >= 0 ? path.slice(0, lastSlash) : "";
}

function isSameOrDescendantPath(path: string, parentPath: string) {
  return path === parentPath || path.startsWith(`${parentPath}/`);
}

function branchEntriesForPath(
  branchMap: Record<string, FileTreeBranchState>,
  parentPath: string,
) {
  return branchMap[parentPath]?.entries || [];
}

function branchMapConfirmsMissingPath(
  branchMap: Record<string, FileTreeBranchState>,
  path: string,
) {
  if (!path) {
    return false;
  }
  const parentPath = parentTreePath(path);
  const parentBranch = branchMap[parentPath];
  if (!parentBranch?.loaded) {
    return false;
  }
  return !parentBranch.entries.some((entry) => entry.path === path);
}

function mapBranchEntries(parentPath: string, entries: FileEntry[]): FileTreeNode[] {
  return entries.map((entry) => ({
    path: joinTreePath(parentPath, entry.name),
    name: entry.name,
    isDir: entry.isDir,
    childCount: entry.childCount,
    ...(entry.compactChain?.length ? { compactChain: entry.compactChain } : {}),
    size: entry.size,
    updatedAt: entry.updatedAt,
  }));
}

function uniqueExpandedPaths(paths: string[]) {
  const seen = new Set<string>();
  return paths
    .map((item) => item.trim())
    .filter((item) => item.length > 0)
    .filter((item) => {
      if (seen.has(item)) {
        return false;
      }
      seen.add(item);
      return true;
    })
    .sort((left, right) => left.split("/").length - right.split("/").length)
    .slice(0, WORKBENCH_EXPANDED_PATH_RESTORE_LIMIT);
}

function ancestorPathsForPath(path: string) {
  const ancestors: string[] = [];
  let current = parentTreePath(path);
  while (current) {
    ancestors.unshift(current);
    current = parentTreePath(current);
  }
  return ancestors;
}

export function useFileTree(botAlias: string, client: WebBotClient, options?: {
  structureOnly?: boolean;
  remote?: boolean;
  platform?: RemoteWorkspace["platform"];
  deferInitialLoad?: boolean;
}): UseFileTreeResult {
  const remote = options?.remote === true;
  const platform = options?.platform;
  const deferInitialLoad = options?.deferInitialLoad === true;
  const [loadedRoot, setLoadedRoot] = useState<{ botAlias: string; client: WebBotClient; path: string } | null>(null);
  const rootPath = loadedRoot?.botAlias === botAlias && loadedRoot.client === client ? loadedRoot.path : "";
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [expandedPaths, setExpandedPaths] = useState<string[]>([]);
  const [branches, setBranches] = useState<Record<string, FileTreeBranchState>>({});
  const [highlightedPath, setHighlightedPath] = useState("");
  const [selectedPath, setSelectedPath] = useState("");
  const [downloadProgress, setDownloadProgress] = useState<FileTreeDownloadProgress | null>(null);
  const [uploadProgress, setUploadProgress] = useState<FileTreeUploadProgress | null>(null);
  const expandedPathsRef = useRef<string[]>([]);
  const branchesRef = useRef<Record<string, FileTreeBranchState>>({});
  const selectedPathRef = useRef("");
  const highlightTimerRef = useRef<number | null>(null);
  const loadGenerationRef = useRef(0);
  const branchRequestSeqRef = useRef<Map<string, number>>(new Map());
  const inFlightBranchLoadsRef = useRef<Map<string, InFlightBranchLoad>>(new Map());
  const backgroundRestoreIdRef = useRef(0);
  const downloadAbortControllerRef = useRef<AbortController | null>(null);
  const uploadAbortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    expandedPathsRef.current = expandedPaths;
  }, [expandedPaths]);

  useEffect(() => {
    branchesRef.current = branches;
  }, [branches]);

  useEffect(() => {
    selectedPathRef.current = selectedPath;
  }, [selectedPath]);

  function setExpandedPathsSynced(nextPaths: string[]) {
    expandedPathsRef.current = nextPaths;
    setExpandedPaths(nextPaths);
  }

  function updateExpandedPathsSynced(updater: (current: string[]) => string[]) {
    const nextPaths = updater(expandedPathsRef.current);
    setExpandedPathsSynced(nextPaths);
    return nextPaths;
  }

  function setBranchesSynced(
    nextBranches: Record<string, FileTreeBranchState> | ((current: Record<string, FileTreeBranchState>) => Record<string, FileTreeBranchState>),
  ) {
    const resolvedBranches = typeof nextBranches === "function" ? nextBranches(branchesRef.current) : nextBranches;
    branchesRef.current = resolvedBranches;
    setBranches(resolvedBranches);
    return resolvedBranches;
  }

  function clearSelectionIfConfirmedMissing(branchMap: Record<string, FileTreeBranchState>, path: string) {
    if (branchMapConfirmsMissingPath(branchMap, path)) {
      clearSelection();
    }
  }

  function branchLoadKey(currentRootPath: string, branchPath: string) {
    return `${currentRootPath}\0${branchPath}`;
  }

  const loadBranch = useCallback(async (currentRootPath: string, branchPath: string, options?: BranchLoadOptions) => {
    const generation = options?.generation ?? loadGenerationRef.current;
    const key = branchLoadKey(currentRootPath, branchPath);
    const force = options?.force === true;
    const currentBranch = branchesRef.current[branchPath];
    if (!force && currentBranch?.loaded) {
      return currentBranch;
    }

    const inFlight = inFlightBranchLoadsRef.current.get(key);
    if (!force && inFlight?.generation === generation) {
      return inFlight.promise;
    }

    const previousSeq = branchRequestSeqRef.current.get(key) ?? 0;
    const requestSeq = force ? previousSeq + 1 : previousSeq;
    if (force) {
      branchRequestSeqRef.current.set(key, requestSeq);
    }

    if (loadGenerationRef.current === generation) {
      setBranchesSynced((current) => ({
        ...current,
        [branchPath]: {
          entries: current[branchPath]?.entries || [],
          loading: true,
          loaded: current[branchPath]?.loaded || false,
          error: "",
        },
      }));
    }

    const promise = (async () => {
      try {
        const listing = await client.listFiles(
          botAlias,
          joinAbsoluteTreePath(currentRootPath, branchPath, remote, platform),
          { includeChildCounts: true },
        );
        const branchState = {
          entries: mapBranchEntries(branchPath, listing.entries),
          loading: false,
          loaded: true,
          error: "",
        };
        if (
          loadGenerationRef.current === generation
          && (branchRequestSeqRef.current.get(key) ?? 0) === requestSeq
        ) {
          const nextBranches = setBranchesSynced((current) => ({
            ...current,
            [branchPath]: branchState,
          }));
          clearSelectionIfConfirmedMissing(nextBranches, selectedPathRef.current);
        }
        return branchState;
      } catch (nextError) {
        if (
          loadGenerationRef.current === generation
          && (branchRequestSeqRef.current.get(key) ?? 0) === requestSeq
        ) {
          setBranchesSynced((current) => ({
            ...current,
            [branchPath]: {
              entries: current[branchPath]?.entries || [],
              loading: false,
              loaded: false,
              error: getErrorMessage(nextError, "加载目录失败"),
            },
          }));
        }
        throw nextError;
      } finally {
        const currentInFlight = inFlightBranchLoadsRef.current.get(key);
        if (currentInFlight?.promise === promise) {
          inFlightBranchLoadsRef.current.delete(key);
        }
      }
    })();

    inFlightBranchLoadsRef.current.set(key, { generation, promise });
    return promise;
  }, [botAlias, client, remote, platform]);

  const startBackgroundRestoreExpandedPaths = useCallback((currentRootPath: string, paths: string[], generation: number) => {
    const normalizedPaths = uniqueExpandedPaths(paths);
    const restoreId = backgroundRestoreIdRef.current + 1;
    backgroundRestoreIdRef.current = restoreId;
    setExpandedPathsSynced(normalizedPaths);

    if (normalizedPaths.length === 0) {
      return;
    }

    setBranchesSynced((current) => {
      if (loadGenerationRef.current !== generation) {
        return current;
      }
      const nextBranches = { ...current };
      for (const path of normalizedPaths) {
        const existing = nextBranches[path];
        if (existing?.loaded) {
          continue;
        }
        nextBranches[path] = {
          entries: existing?.entries || [],
          loading: true,
          loaded: false,
          error: "",
        };
      }
      return nextBranches;
    });

    let nextIndex = 0;
    const runWorker = async () => {
      while (nextIndex < normalizedPaths.length) {
        const path = normalizedPaths[nextIndex];
        nextIndex += 1;
        if (loadGenerationRef.current !== generation || backgroundRestoreIdRef.current !== restoreId) {
          return;
        }
        if (!expandedPathsRef.current.includes(path)) {
          continue;
        }
        if (branchesRef.current[path]?.loaded) {
          continue;
        }
        const key = branchLoadKey(currentRootPath, path);
        if (inFlightBranchLoadsRef.current.get(key)?.generation === generation) {
          continue;
        }
        try {
          await loadBranch(currentRootPath, path, { generation });
        } catch {
          // Branch state already captures the error.
        }
      }
    };

    void Promise.all([runWorker(), runWorker()]);
  }, [loadBranch]);

  const refreshRoot = useCallback(async (options?: { preserveExpandedPaths?: boolean; rootPath?: string }) => {
    const generation = loadGenerationRef.current + 1;
    loadGenerationRef.current = generation;
    backgroundRestoreIdRef.current += 1;
    inFlightBranchLoadsRef.current.clear();
    const preserveExpandedPaths = options?.preserveExpandedPaths === true;
    setLoading(true);
    setError("");
    try {
      const listing = await client.listFiles(botAlias, options?.rootPath, { includeChildCounts: true });
      if (loadGenerationRef.current !== generation) {
        return;
      }
      const nextRootPath = listing.workingDir;
      const nextExpandedPaths = preserveExpandedPaths ? expandedPathsRef.current : [];
      const normalizedExpandedPaths = uniqueExpandedPaths(nextExpandedPaths);
      const rootBranch = {
        entries: mapBranchEntries("", listing.entries),
        loading: false,
        loaded: true,
        error: "",
      };
      const nextBranches: Record<string, FileTreeBranchState> = {
        "": rootBranch,
      };

      setLoadedRoot({ botAlias, client, path: nextRootPath });
      setBranchesSynced(nextBranches);
      setExpandedPathsSynced([]);

      if (normalizedExpandedPaths.length > 0) {
        startBackgroundRestoreExpandedPaths(nextRootPath, normalizedExpandedPaths, generation);
      }

      clearSelectionIfConfirmedMissing(nextBranches, selectedPathRef.current);
    } catch (nextError) {
      if (loadGenerationRef.current === generation) {
        setError(getErrorMessage(nextError, "加载文件树失败"));
        setBranchesSynced({});
        clearSelection();
      }
    } finally {
      if (loadGenerationRef.current === generation) {
        setLoading(false);
      }
    }
  }, [botAlias, client, startBackgroundRestoreExpandedPaths]);

  const refreshTreeAndRoot = useCallback(async (options?: { preserveExpandedPaths?: boolean; rootPath?: string }) => {
    const generation = loadGenerationRef.current + 1;
    loadGenerationRef.current = generation;
    backgroundRestoreIdRef.current += 1;
    inFlightBranchLoadsRef.current.clear();
    const preserveExpandedPaths = options?.preserveExpandedPaths === true;
    setLoading(true);
    setError("");
    try {
      const listing = await client.listFiles(botAlias, options?.rootPath, { includeChildCounts: true });
      if (loadGenerationRef.current !== generation) {
        return listing.workingDir;
      }
      const nextRootPath = listing.workingDir;
      const nextExpandedPaths = preserveExpandedPaths ? expandedPathsRef.current : [];
      const normalizedExpandedPaths = uniqueExpandedPaths(nextExpandedPaths);
      const rootBranch = {
        entries: mapBranchEntries("", listing.entries),
        loading: false,
        loaded: true,
        error: "",
      };
      const nextBranches: Record<string, FileTreeBranchState> = {
        "": rootBranch,
      };

      setLoadedRoot({ botAlias, client, path: nextRootPath });
      setBranchesSynced(nextBranches);
      setExpandedPathsSynced([]);

      if (normalizedExpandedPaths.length > 0) {
        startBackgroundRestoreExpandedPaths(nextRootPath, normalizedExpandedPaths, generation);
      }

      clearSelectionIfConfirmedMissing(nextBranches, selectedPathRef.current);
      return nextRootPath;
    } catch (nextError) {
      if (loadGenerationRef.current === generation) {
        setError(getErrorMessage(nextError, "加载文件树失败"));
        setBranchesSynced({});
        clearSelection();
      }
      throw nextError;
    } finally {
      if (loadGenerationRef.current === generation) {
        setLoading(false);
      }
    }
  }, [botAlias, client, startBackgroundRestoreExpandedPaths]);

  useEffect(() => {
    if (deferInitialLoad) {
      setLoadedRoot(null);
      setLoading(true);
    } else {
      void refreshRoot();
    }
    return () => {
      // Discard the old Bot's pending listing even while the next Bot is waiting for chat.
      loadGenerationRef.current += 1;
    };
  }, [deferInitialLoad, refreshRoot]);

  useEffect(() => {
    return () => {
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
    };
  }, []);

  useEffect(() => () => {
    downloadAbortControllerRef.current?.abort();
    downloadAbortControllerRef.current = null;
    // Switching away must not silently drop an upload; it keeps running, only untracked.
    uploadAbortControllerRef.current = null;
    setUploadProgress(null);
  }, [botAlias, client]);

  function selectPath(path: string) {
    const nextPath = path.trim();
    selectedPathRef.current = nextPath;
    setSelectedPath(nextPath);
  }

  function clearSelection() {
    selectedPathRef.current = "";
    setSelectedPath("");
  }

  function highlightPath(path: string) {
    setHighlightedPath(path);
    if (highlightTimerRef.current !== null) {
      window.clearTimeout(highlightTimerRef.current);
    }
    highlightTimerRef.current = window.setTimeout(() => {
      setHighlightedPath((current) => current === path ? "" : current);
      highlightTimerRef.current = null;
    }, WORKBENCH_HIGHLIGHT_DURATION_MS);
  }

  async function refreshBranch(branchPath: string) {
    if (!rootPath) {
      return;
    }
    if (!branchPath) {
      await refreshRoot({ preserveExpandedPaths: true });
      return;
    }
    await loadBranch(rootPath, branchPath, { force: true });
  }

  async function restoreExpandedPaths(paths: string[]) {
    if (!rootPath) {
      return;
    }
    startBackgroundRestoreExpandedPaths(rootPath, paths, loadGenerationRef.current);
  }

  async function revealPath(path: string) {
    if (!rootPath) {
      return;
    }
    const generation = loadGenerationRef.current;
    const result = await client.revealFileTreePath(botAlias, path);
    if (loadGenerationRef.current !== generation) {
      return;
    }
    const nextBranches = Object.fromEntries(
      Object.entries(result.branches).map(([branchPath, entries]) => [
        branchPath,
        {
          entries: mapBranchEntries(branchPath, entries),
          loading: false,
          loaded: true,
          error: "",
        },
      ]),
    );
    const nextExpandedPaths = uniqueExpandedPaths([
      ...expandedPathsRef.current,
      ...result.expandedPaths,
      ...ancestorPathsForPath(result.highlightPath || path),
    ]);
    setExpandedPathsSynced(nextExpandedPaths);
    setBranchesSynced((current) => ({
      ...current,
      ...nextBranches,
    }));
    const nextSelectedPath = result.highlightPath || path;
    selectPath(nextSelectedPath);
    highlightPath(nextSelectedPath);
  }

  async function toggleDirectory(path: string, options?: ToggleDirectoryOptions) {
    const isExpanded = expandedPathsRef.current.includes(path);
    if (isExpanded) {
      updateExpandedPathsSynced((current) => current.filter((item) => item !== path));
      return;
    }

    const generation = loadGenerationRef.current;
    let current = path;
    for (let followed = 0; followed <= FILE_TREE_COMPACT_CHAIN_LIMIT; followed += 1) {
      const expanding = current;
      updateExpandedPathsSynced((paths) => uniqueExpandedPaths([...paths, expanding]));
      if (!branchesRef.current[current]?.loaded) {
        try {
          await loadBranch(rootPath, current, { generation });
        } catch {
          // Branch state already captures the error.
          return;
        }
      }
      if (
        !options?.followSingleChildDirectories
        || loadGenerationRef.current !== generation
        || !expandedPathsRef.current.includes(path)
      ) {
        return;
      }
      const entries = branchesRef.current[current]?.entries || [];
      if (entries.length !== 1 || !entries[0].isDir) {
        return;
      }
      // The two directories now share one row, so a selection made by the click moves with it.
      if (selectedPathRef.current === current) {
        selectPath(entries[0].path);
      }
      current = entries[0].path;
    }
  }

  async function createDirectory(name: string, parentPath = "") {
    await client.createDirectory(
      botAlias,
      name,
      joinAbsoluteTreePath(rootPath, parentPath, remote, platform),
    );
    await refreshBranch(parentPath);
    const nextPath = parentPath ? `${parentPath}/${name}` : name;
    selectPath(nextPath);
    highlightPath(nextPath);
  }

  async function createFile(filename: string, content = "", parentPath = "") {
    const result = await client.createTextFile(
      botAlias,
      filename,
      content,
      joinAbsoluteTreePath(rootPath, parentPath, remote, platform),
    );
    await refreshBranch(parentPath);
    const path = remote ? relativeRemotePath(result.path, rootPath, platform) : result.path;
    selectPath(path);
    highlightPath(path);
    return { ...result, path };
  }

  /**
   * Remote requests name absolute paths: relative ones resolve against the
   * host's shared browse directory, which another page may have moved away
   * from this tree's root. Results then come back as tree paths.
   */
  function entryRequestPath(path: string) {
    return remote ? joinAbsoluteTreePath(rootPath, path, true, platform) : path;
  }

  async function renameFile(path: string, newName: string) {
    const result = await client.renamePath(botAlias, entryRequestPath(path), newName);
    const renamed = remote ? { oldPath: path, path: joinTreePath(parentTreePath(path), newName) } : result;
    await refreshBranch(parentTreePath(path));
    selectPath(renamed.path);
    highlightPath(renamed.path);
    return renamed;
  }

  async function copyFile(path: string) {
    const result = await client.copyPath(botAlias, entryRequestPath(path));
    const copied = remote ? { ...result, sourcePath: path, path: relativeRemotePath(result.path, rootPath, platform) } : result;
    await refreshBranch(parentTreePath(path));
    selectPath(copied.path);
    highlightPath(copied.path);
    return copied;
  }

  async function compressDirectory(path: string) {
    const generation = loadGenerationRef.current;
    const result = await client.compressDirectory(botAlias, path);
    if (loadGenerationRef.current === generation) {
      await loadBranch(rootPath, parentTreePath(path), { force: true, generation });
      if (loadGenerationRef.current === generation) {
        selectPath(result.path);
        highlightPath(result.path);
      }
    }
    return result;
  }

  async function moveFile(path: string, targetParentPath: string) {
    const response = await client.movePath(botAlias, entryRequestPath(path), entryRequestPath(targetParentPath));
    const result = remote
      ? { oldPath: path, path: joinTreePath(targetParentPath, path.slice(path.lastIndexOf("/") + 1)) }
      : response;
    const sourceParentPath = parentTreePath(path);
    const targetExpandedPaths = uniqueExpandedPaths([...expandedPathsRef.current, ...ancestorPathsForPath(result.path)]);
    setExpandedPathsSynced(targetExpandedPaths);
    if (sourceParentPath !== targetParentPath) {
      await refreshBranch(sourceParentPath);
    }
    await refreshBranch(targetParentPath);
    selectPath(result.path);
    highlightPath(result.path);
    return result;
  }

  function resolveSelectionAfterDelete(path: string) {
    const parentPath = parentTreePath(path);
    const siblings = branchEntriesForPath(branchesRef.current, parentPath);
    const index = siblings.findIndex((entry) => entry.path === path);
    if (index >= 0) {
      const nextSibling = siblings[index + 1] || siblings[index - 1];
      if (nextSibling) {
        return nextSibling.path;
      }
    }
    return parentPath;
  }

  async function deletePath(path: string, options?: FileDeleteOptions) {
    const selectedBeforeDelete = selectedPathRef.current;
    const shouldMoveSelection = selectedBeforeDelete
      ? isSameOrDescendantPath(selectedBeforeDelete, path)
      : false;
    const nextSelectedPath = shouldMoveSelection ? resolveSelectionAfterDelete(path) : selectedBeforeDelete;

    await client.deletePath(botAlias, entryRequestPath(path), options);
    updateExpandedPathsSynced((current) => current.filter((item) => item !== path && !item.startsWith(`${path}/`)));
    setBranchesSynced((current) => Object.fromEntries(
      Object.entries(current).filter(([key]) => key !== path && !key.startsWith(`${path}/`)),
    ));
    if (shouldMoveSelection) {
      selectPath(nextSelectedPath);
    }
    await refreshBranch(parentTreePath(path));
  }

  async function downloadFile(path: string) {
    const controller = new AbortController();
    downloadAbortControllerRef.current?.abort();
    downloadAbortControllerRef.current = controller;
    setError("");
    setDownloadProgress({ path, downloadedBytes: 0 });
    try {
      await client.downloadFile(botAlias, path, (progress) => {
        if (downloadAbortControllerRef.current === controller && !controller.signal.aborted) {
          setDownloadProgress({ path, ...progress });
        }
      }, controller.signal);
    } catch (nextError) {
      if (!isAbortError(nextError)) {
        if (downloadAbortControllerRef.current === controller) {
          setError(getErrorMessage(nextError, "下载文件失败"));
        }
        throw nextError;
      }
    } finally {
      if (downloadAbortControllerRef.current === controller) {
        downloadAbortControllerRef.current = null;
        setDownloadProgress(null);
      }
    }
  }

  function cancelDownload() {
    const controller = downloadAbortControllerRef.current;
    if (!controller) {
      return;
    }
    controller.abort();
    setDownloadProgress(null);
  }

  async function uploadFiles(files: File[], parentPath = "") {
    if (files.length === 0) {
      return false;
    }
    if (uploadAbortControllerRef.current) {
      throw new Error(FILE_TREE_UPLOAD_BUSY_MESSAGE);
    }
    if (!confirmLargeFileUploads(files)) {
      return false;
    }
    const targetDirectory = joinAbsoluteTreePath(rootPath, parentPath, remote, platform);
    const controller = new AbortController();
    uploadAbortControllerRef.current = controller;
    const isTracked = () => uploadAbortControllerRef.current === controller;
    let failure: unknown = null;
    try {
      for (const [index, file] of files.entries()) {
        if (controller.signal.aborted) {
          break;
        }
        const batch = { filename: file.name, fileIndex: index + 1, fileCount: files.length };
        if (isTracked()) {
          setUploadProgress({ ...batch, uploadedBytes: 0, totalBytes: file.size, percent: 0 });
        }
        await client.uploadFile(botAlias, file, (progress) => {
          if (isTracked() && !controller.signal.aborted) {
            setUploadProgress({ ...batch, ...progress });
          }
        }, controller.signal, targetDirectory);
        if (isTracked()) {
          const path = joinTreePath(parentPath, file.name);
          updateExpandedPathsSynced((current) => uniqueExpandedPaths([...current, ...ancestorPathsForPath(path)]));
          highlightPath(path);
        }
      }
    } catch (nextError) {
      if (!isAbortError(nextError)) {
        failure = nextError;
      }
    }
    if (!isTracked()) {
      return false;
    }
    uploadAbortControllerRef.current = null;
    setUploadProgress(null);
    if (failure) {
      throw failure;
    }
    return true;
  }

  function cancelUpload() {
    const controller = uploadAbortControllerRef.current;
    if (!controller) {
      return;
    }
    controller.abort();
    setUploadProgress(null);
  }

  return {
    rootPath,
    loading: loading || (deferInitialLoad && !rootPath),
    error,
    rootEntries: branches[""]?.entries || [],
    branches,
    expandedPaths,
    highlightedPath,
    selectedPath,
    downloadProgress,
    uploadProgress,
    selectPath,
    clearSelection,
    isExpanded: (path: string) => expandedPaths.includes(path),
    toggleDirectory,
    refreshRoot,
    refreshTreeAndRoot,
    restoreExpandedPaths,
    revealPath,
    highlightPath,
    createDirectory,
    createFile,
    renameFile,
    copyFile,
    compressDirectory,
    moveFile,
    deletePath,
    downloadFile,
    cancelDownload,
    uploadFiles,
    cancelUpload,
  };
}
