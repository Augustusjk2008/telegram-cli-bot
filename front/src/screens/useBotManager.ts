import { useEffect, useRef, useState } from "react";
import { watchChatActivity } from "../services/watchChatActivity";
import { WebApiClientError } from "../services/types";
import type {
  BotClusterConfig,
  BotSummary,
  CliType,
  CreateBotInput,
  RemoveBotOptions,
  UpdateBotWorkdirOptions,
  WorkdirChangeConflict,
} from "../services/types";
import type { WebBotClient } from "../services/webBotClient";
import { normalizePathInput } from "../utils/pathInput";
import { defaultCliPathForType, suggestCliPath } from "../utils/cliType";
export { defaultCliPathForType } from "../utils/cliType";
import {
  getErrorMessage,
  isBotOffline,
  isMainBot,
  type EditDraft,
} from "./botManagerModel";

export type CreateDraft = CreateBotInput & {
  workingDir: string;
};
export type { EditDraft } from "./botManagerModel";

export const EMPTY_CREATE_DRAFT: CreateDraft = {
  alias: "",
  displayName: "",
  cliType: "codex",
  cliPath: "",
  workingDir: "",
  bypassApprovalAndSandbox: false,
};

export function resolveDefaultCliPath(cliType: CliType, bots: BotSummary[]) {
  return suggestCliPath(cliType, bots);
}

export function buildCreateDraft(cliType: CliType = "codex", bots: BotSummary[] = []): CreateDraft {
  return {
    ...EMPTY_CREATE_DRAFT,
    cliType,
    cliPath: resolveDefaultCliPath(cliType, bots),
  };
}

export function asWebApiClientError(error: unknown): WebApiClientError | null {
  return error instanceof WebApiClientError ? error : null;
}

type SaveBotEditsResult =
  | { ok: true; bot: BotSummary }
  | { ok: false; conflict?: WorkdirChangeConflict };

type UseBotManagerArgs = {
  client?: WebBotClient;
  onBotsChange?: (bots: BotSummary[]) => void;
  includeArchived?: boolean;
};

export function useBotManager({
  client: suppliedClient,
  onBotsChange,
  includeArchived = true,
}: UseBotManagerArgs = {}) {
  // The client stays optional for callers whose own prop is optional; the app always passes one.
  if (!suppliedClient) {
    throw new Error("useBotManager 需要 WebBotClient");
  }
  const client = suppliedClient;
  const [bots, setBots] = useState<BotSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [savingAction, setSavingAction] = useState("");
  const botsRef = useRef<BotSummary[]>([]);
  const listRequest = useRef(0);

  function replaceBots(next: BotSummary[]) {
    botsRef.current = next;
    setBots(next);
    onBotsChange?.(next.filter((bot) => !bot.archived));
  }

  async function loadBots(quiet = false) {
    const request = ++listRequest.current;
    if (!quiet) {
      setLoading(true);
      setError("");
    }
    try {
      const data = await client.listBots({ includeArchived });
      if (request === listRequest.current) replaceBots(data);
      return data;
    } catch (err) {
      if (!quiet && request === listRequest.current) setError(getErrorMessage(err, "加载智能体失败"));
      return [];
    } finally {
      if (request === listRequest.current) setLoading(false);
    }
  }

  function updateBotCluster(botAlias: string, cluster: BotClusterConfig) {
    listRequest.current++;
    const next = botsRef.current.map((bot) => (
      bot.alias === botAlias ? { ...bot, cluster } : bot
    ));
    replaceBots(next);
  }

  useEffect(() => {
    const stop = watchChatActivity(client, (initial) => loadBots(!initial));
    return () => { listRequest.current++; stop(); };
  }, [client, includeArchived]);

  async function createBot(draft: CreateDraft) {
    if (!draft.alias.trim()) {
      setError("别名不能为空");
      return null;
    }

    setSavingAction("create");
    setError("");
    setNotice("");
    try {
      const created = await client.addBot({
        ...draft,
        alias: draft.alias.trim(),
        displayName: draft.displayName?.trim() || undefined,
        cliPath: normalizePathInput(draft.cliPath),
        workingDir: draft.remoteWorkspace ? undefined : normalizePathInput(draft.workingDir),
        bypassApprovalAndSandbox: Boolean(draft.bypassApprovalAndSandbox),
      });
      setNotice("智能体已创建");
      await loadBots();
      return created;
    } catch (err) {
      const clientError = asWebApiClientError(err);
      if (clientError?.code === "bot_quota_exceeded") {
        setError(clientError.message || "普通用户最多只能创建 10 个 Bot");
        return null;
      }
      setError(getErrorMessage(err, "创建智能体失败"));
      return null;
    } finally {
      setSavingAction("");
    }
  }

  async function toggleBot(bot: BotSummary) {
    if (isMainBot(bot) || bot.archived) {
      return null;
    }

    setSavingAction(`${bot.alias}:toggle`);
    setError("");
    setNotice("");
    try {
      const nextBot = isBotOffline(bot)
        ? await client.startBot(bot.alias)
        : await client.stopBot(bot.alias);
      setNotice(isBotOffline(bot) ? `已启动 ${bot.alias}` : `已停止 ${bot.alias}`);
      await loadBots();
      return nextBot;
    } catch (err) {
      setError(getErrorMessage(err, "更新智能体状态失败"));
      return null;
    } finally {
      setSavingAction("");
    }
  }

  async function runBatchToggle(botsToUpdate: BotSummary[], target: "start" | "stop") {
    const candidates = botsToUpdate.filter((bot) => !isMainBot(bot) && !bot.archived);
    if (candidates.length === 0) return false;
    setSavingAction(`batch:${target}`);
    setError("");
    setNotice("");
    try {
      if (target === "start") {
        await Promise.all(candidates.filter(isBotOffline).map((bot) => client.startBot(bot.alias)));
      } else {
        await Promise.all(candidates.filter((bot) => !isBotOffline(bot)).map((bot) => client.stopBot(bot.alias)));
      }
      setNotice(target === "start" ? `已批量启动 ${candidates.length} 个智能体` : `已批量停止 ${candidates.length} 个智能体`);
      await loadBots();
      return true;
    } catch (err) {
      setError(getErrorMessage(err, target === "start" ? "批量启动智能体失败" : "批量停止智能体失败"));
      return false;
    } finally {
      setSavingAction("");
    }
  }

  async function archiveBot(bot: BotSummary) {
    if (isMainBot(bot) || bot.archived) {
      return null;
    }

    setSavingAction(`${bot.alias}:archive`);
    setError("");
    setNotice("");
    try {
      const archived = await client.archiveBot(bot.alias);
      setNotice(`已归档 ${bot.alias}`);
      await loadBots();
      return archived;
    } catch (err) {
      setError(getErrorMessage(err, "归档智能体失败"));
      return null;
    } finally {
      setSavingAction("");
    }
  }

  async function unarchiveBot(bot: BotSummary) {
    if (isMainBot(bot) || !bot.archived) {
      return null;
    }

    setSavingAction(`${bot.alias}:archive`);
    setError("");
    setNotice("");
    try {
      const unarchived = await client.unarchiveBot(bot.alias);
      setNotice(`已取消归档 ${bot.alias}`);
      await loadBots();
      return unarchived;
    } catch (err) {
      setError(getErrorMessage(err, "取消归档智能体失败"));
      return null;
    } finally {
      setSavingAction("");
    }
  }

  async function renameBot(bot: BotSummary, nextAlias: string) {
    const normalizedAlias = nextAlias.trim();
    if (!normalizedAlias) {
      setError("新别名不能为空");
      return null;
    }

    if (normalizedAlias === bot.alias) {
      return bot;
    }

    setSavingAction(`${bot.alias}:rename`);
    setError("");
    setNotice("");
    try {
      const renamed = await client.renameBot(bot.alias, normalizedAlias);
      setNotice(`已将 ${bot.alias} 改名为 ${normalizedAlias}`);
      await loadBots();
      return renamed;
    } catch (err) {
      setError(getErrorMessage(err, "智能体改名失败"));
      return null;
    } finally {
      setSavingAction("");
    }
  }

  async function updateBotDisplayName(bot: BotSummary, nextName: string) {
    const normalizedName = nextName.trim();
    if (normalizedName === (bot.displayName || "")) {
      return bot;
    }

    setSavingAction(`${bot.alias}:display-name`);
    setError("");
    setNotice("");
    try {
      const updated = await client.updateBotDisplayName(bot.alias, normalizedName);
      setNotice(normalizedName ? `名称已更新为 ${normalizedName}` : "名称已清空，将显示别名");
      await loadBots();
      return updated;
    } catch (err) {
      setError(getErrorMessage(err, "更新智能体名称失败"));
      return null;
    } finally {
      setSavingAction("");
    }
  }

  async function deleteBot(bot: BotSummary, options: RemoveBotOptions = {}) {
    if (isMainBot(bot)) {
      return false;
    }

    setSavingAction(`${bot.alias}:delete`);
    setError("");
    setNotice("");
    try {
      const result = await client.removeBot(bot.alias, options);
      if (options.deleteWorkspace) {
        const workspaceText = result.workspaceDeleted ? "，工作区已删除" : result.workspaceMissing ? "，工作区不存在" : "";
        setNotice(`已彻底删除 ${bot.alias}${workspaceText}`);
      } else {
        setNotice(options.deleteHistory ? `已删除 ${bot.alias} 和历史记录` : `已删除 ${bot.alias}`);
      }
      await loadBots();
      return true;
    } catch (err) {
      setError(getErrorMessage(err, "删除智能体失败"));
      return false;
    } finally {
      setSavingAction("");
    }
  }

  async function updateBotCli(bot: BotSummary, cliType: CliType, cliPath: string) {
    const nextCliPath = normalizePathInput(cliPath);
    if (!nextCliPath) {
      setError("CLI 路径不能为空");
      return null;
    }
    if (bot.cliType === cliType && (bot.cliPath || defaultCliPathForType(bot.cliType)) === nextCliPath) {
      return bot;
    }

    setSavingAction(`${bot.alias}:cli`);
    setError("");
    setNotice("");
    try {
      const updated = await client.updateBotCli(bot.alias, cliType, nextCliPath);
      setNotice("CLI 配置已更新");
      await loadBots();
      return updated;
    } catch (err) {
      setError(getErrorMessage(err, "更新 CLI 配置失败"));
      return null;
    } finally {
      setSavingAction("");
    }
  }

  async function updateBotWorkdir(
    bot: BotSummary,
    workingDir: string,
    options: UpdateBotWorkdirOptions = {},
  ) {
    const remote = options.remoteWorkspace;
    if (bot.remoteWorkspace && !remote) {
      setError("请选择远程工作目录");
      return { ok: false } as const;
    }
    const nextWorkdir = remote ? remote.root : normalizePathInput(workingDir);
    if (!nextWorkdir) {
      setError("工作目录不能为空");
      return { ok: false } as const;
    }
    if (remote
      ? bot.remoteWorkspace?.connectionId === remote.connectionId && bot.remoteWorkspace.root === remote.root
      : bot.workingDir === nextWorkdir) {
      return { ok: true, bot } as const;
    }

    setSavingAction(`${bot.alias}:workdir`);
    setError("");
    setNotice("");
    try {
      const updated = await client.updateBotWorkdir(bot.alias, remote ? workingDir : nextWorkdir, options);
      setNotice("工作目录已更新");
      await loadBots();
      return { ok: true, bot: updated } as const;
    } catch (err) {
      const clientError = asWebApiClientError(err);
      if (clientError?.code === "workdir_change_requires_reset" && clientError.data) {
        return {
          ok: false,
          conflict: clientError.data as WorkdirChangeConflict,
        } as const;
      }
      if (clientError?.code === "workdir_change_blocked_processing") {
        setError("当前仍有任务运行，请先停止任务再切换工作目录");
        return { ok: false } as const;
      }
      setError(getErrorMessage(err, "更新工作目录失败"));
      return { ok: false } as const;
    } finally {
      setSavingAction("");
    }
  }

  async function saveBotEdits(
    bot: BotSummary,
    draft: EditDraft,
    options: UpdateBotWorkdirOptions = {},
  ): Promise<SaveBotEditsResult> {
    let nextBot = bot;

    if (!isMainBot(bot) && draft.alias.trim() !== bot.alias) {
      const renamed = await renameBot(bot, draft.alias);
      if (!renamed) {
        return { ok: false };
      }
      nextBot = renamed;
    }

    if (draft.displayName.trim() !== (nextBot.displayName || "")) {
      const named = await updateBotDisplayName(nextBot, draft.displayName);
      if (!named) {
        return { ok: false };
      }
      nextBot = named;
    }

      const cliUpdated = await updateBotCli(nextBot, draft.cliType, draft.cliPath);
      if (!cliUpdated) {
        return { ok: false };
      }
      nextBot = cliUpdated;

    const workdirResult = await updateBotWorkdir(nextBot, draft.workingDir, {
      ...options,
      ...(draft.remoteWorkspace ? { remoteWorkspace: draft.remoteWorkspace } : {}),
    });
    if (!workdirResult.ok) {
      return {
        ok: false,
        conflict: workdirResult.conflict,
      };
    }
    nextBot = workdirResult.bot;

    return { ok: true, bot: nextBot };
  }

  return {
    client,
    bots,
    loading,
    error,
    notice,
    savingAction,
    setError,
    setNotice,
    loadBots,
    updateBotCluster,
    createBot,
    toggleBot,
    runBatchToggle,
    archiveBot,
    unarchiveBot,
    renameBot,
    updateBotDisplayName,
    deleteBot,
    updateBotCli,
    updateBotWorkdir,
    saveBotEdits,
  };
}
