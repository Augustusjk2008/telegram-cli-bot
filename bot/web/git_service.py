"""Web Git 工作台服务。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, NoReturn, Optional

from aiohttp import ClientError

from bot.cli import (
    build_cli_command,
    parse_claude_stream_json_output,
    parse_codex_json_output,
    parse_codex_json_output_result,
    parse_opencode_json_output,
    resolve_cli_executable,
)
from bot import config
from bot.agent_providers.choices import look_up_services, set_cli_param
from bot.agent_providers.store import saves_choice
from bot.cli_params import CliParamsConfig, coerce_param_value, with_global_extra_args
from bot.opencode_cli import ORBIT_OPENCODE_ARCHIVED_FLAG, ORBIT_OPENCODE_NO_SNAPSHOTS_FLAG
from bot.codex_usage import (
    record_codex_rate_limit_capture,
    start_codex_rate_limit_capture,
)
from bot.git_shared import (
    GIT_OVERVIEW_CHANGED_FILES_LIMIT,
    GIT_COMMIT_GRAPH_DEFAULT_LIMIT,
    GIT_COMMIT_GRAPH_MAX_LIMIT,
    GitGraphInputError,
    _decode_git_graph_cursor,
    _encode_git_graph_cursor,
    _git_graph_ref_kind,
    _layout_git_graph_nodes,
    _normalize_git_graph_limit,
    _normalize_git_graph_scope,
    _parse_tree_status_kind,
    _parse_changed_files,
    _format_porcelain_entries,
    _parse_porcelain_entry,
    _parse_porcelain_v1_z,
    _parse_porcelain_v2_z,
    _parse_status_header,
    _zero_changed_file_stats,
    GitRemoteInputError,
    build_git_remote_entry,
    normalize_existing_git_remote_name,
    normalize_git_remote_name,
    normalize_git_remote_url,
    parse_git_remote_verbose,
    redact_git_secret_text,
)
from bot.git_contract import build_git_capabilities
from bot.git_runtime import append_git_config_env, apply_git_fsmonitor_disabled_env
from bot.manager import MultiBotManager
from bot.platform.processes import attach_process_tree_job, build_hidden_process_kwargs, terminate_process_tree_sync
from bot.platform.subprocess_streams import close_process_streams
from .api_common import WebApiError, get_profile_or_raise
from .git_commit_message import (
    DIFF_CHAR_LIMIT,
    CommitMessageFormatError,
    build_commit_message_prompt,
    build_git_commit_cli_config,
    parse_commit_message_reply,
    run_llm_commit_message,
    truncate_diff_text,
)
from .openai_compatible_client import OpenAICompatibleClientError

GIT_COMMIT_MESSAGE_DIFF_SAMPLE_MAX_FILES = 32
GIT_SMART_COMMIT_UNTRACKED_PREVIEW_LIMIT = 4096
GIT_OVERVIEW_UNTRACKED_STATS_MAX_BYTES = 512 * 1024
# Command time limits live in bot.config (TCB_GIT_LOCAL/INDEX_WRITE/REMOTE_TIMEOUT_SECONDS) and are
# read per command, so Admin Center edits apply without a restart.
GIT_STDOUT_MAX_BYTES = max(1024, int(os.environ.get("TCB_GIT_STDOUT_MAX_BYTES", str(2 * 1024 * 1024))))
GIT_STDERR_MAX_BYTES = max(1024, int(os.environ.get("TCB_GIT_STDERR_MAX_BYTES", str(64 * 1024))))
GIT_UNTRACKED_MAX_BYTES = max(1024, int(os.environ.get("TCB_GIT_UNTRACKED_MAX_BYTES", str(2 * 1024 * 1024))))
# Windows CreateProcess 的命令行上限是 32767 个字符；超长时 Popen 抛
# FileNotFoundError(WinError 206)，因此带路径的 Git 命令必须分块执行。
GIT_ARGV_PATH_BUDGET_CHARS = max(4096, int(os.environ.get("TCB_GIT_ARGV_PATH_BUDGET_CHARS", "24000")))
_GIT_STATUS_CACHE_TTL_SECONDS = 0.75
_GIT_STATUS_RETRY_DELAY_SECONDS = 0.15
_GIT_STATUS_CACHE_LOCK = threading.Lock()
_GIT_STATUS_CACHE: dict[str, dict[str, Any]] = {}
_GIT_REPO_LOCKS: dict[str, Any] = {}
_GIT_STATUS_BUILD_LOCKS: dict[str, Any] = {}
_GIT_RECENT_COMMITS_CACHE: dict[tuple[str, int], dict[str, Any]] = {}
_GIT_DIAGNOSTICS_LOCK = threading.Lock()
_GIT_DIAGNOSTICS = {
    "active_processes": 0,
    "command_count": 0,
    "timeout_count": 0,
    "output_budget_count": 0,
    "stdout_bytes": 0,
    "stderr_bytes": 0,
    "cache_hits": 0,
    "cache_misses": 0,
    "stale_index_lock_cleanup_count": 0,
    "stale_index_lock_cleanup_failure_count": 0,
}
_GIT_INDEX_WRITE_COMMANDS = frozenset(
    {
        "add",
        "am",
        "apply",
        "checkout",
        "cherry-pick",
        "commit",
        "merge",
        "pull",
        "read-tree",
        "rebase",
        "reset",
        "restore",
        "rm",
        "stash",
        "switch",
        "update-index",
    }
)
_GIT_READ_ONLY_COMMANDS = frozenset(
    {
        "--version",
        "cat-file",
        "check-ref-format",
        "diff",
        "for-each-ref",
        "log",
        "ls-files",
        "merge-base",
        "rev-list",
        "rev-parse",
        "show",
        "show-ref",
        "status",
    }
)
_GIT_CONFIG_READ_FLAGS = frozenset({"--get", "--get-all", "--get-regexp", "--list", "-l"})
_GIT_TRANSIENT_INDEX_ERROR_RE = re.compile(
    r"(index file open failed|Permission denied|unable to create .*index\.lock|File exists)",
    re.IGNORECASE,
)
_SSH_STRICT_HOST_KEY_OPTION_RE = re.compile(
    r"(?:^|\s)-o\s*['\"]?stricthostkeychecking(?:\s*=|\s|=|$)",
    re.IGNORECASE,
)


class GitCommandError(RuntimeError):
    """Git 命令执行失败。"""


@dataclass(frozen=True)
class _GitCommandProfile:
    timeout_seconds: float
    stdout_max_bytes: int = GIT_STDOUT_MAX_BYTES
    stderr_max_bytes: int = GIT_STDERR_MAX_BYTES


def git_service_diagnostics() -> dict[str, int]:
    with _GIT_DIAGNOSTICS_LOCK:
        return dict(_GIT_DIAGNOSTICS)


def _git_diag_add(**values: int) -> None:
    with _GIT_DIAGNOSTICS_LOCK:
        for key, value in values.items():
            _GIT_DIAGNOSTICS[key] = int(_GIT_DIAGNOSTICS.get(key, 0)) + int(value)


def _run_bounded_process(
    command: list[str],
    *,
    cwd: str,
    env: dict[str, str] | None,
    profile: _GitCommandProfile,
    input_text: str | None = None,
    on_budget_exceeded: Callable[[], None] | None = None,
    digest_stdout: bool = False,
    capture_full_stdout: bool = False,
) -> subprocess.CompletedProcess[str]:
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **build_hidden_process_kwargs(),
    )
    process_job = attach_process_tree_job(process)
    _git_diag_add(active_processes=1, command_count=1)
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    limits = {"stdout": profile.stdout_max_bytes, "stderr": profile.stderr_max_bytes}
    stdout_digest = hashlib.sha256() if digest_stdout else None
    stdout_byte_count = [0]
    exceeded = threading.Event()
    exceeded_lock = threading.Lock()
    exceeded_streams: set[str] = set()
    closing = threading.Event()
    deadline = time.monotonic() + profile.timeout_seconds

    def reader(name: str, stream) -> None:
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    return
                if name == "stdout":
                    if stdout_digest is not None:
                        stdout_digest.update(chunk)
                        stdout_byte_count[0] += len(chunk)
                        continue
                    if capture_full_stdout:
                        buffers[name].extend(chunk)
                        continue
                remaining = max(0, limits[name] - len(buffers[name]))
                if remaining:
                    buffers[name].extend(chunk[:remaining])
                if len(chunk) > remaining:
                    with exceeded_lock:
                        exceeded_streams.add(name)
                    exceeded.set()
                    return
        except (OSError, ValueError):
            if not closing.is_set():
                raise

    stdout_thread = threading.Thread(target=reader, args=("stdout", process.stdout), daemon=True)
    stderr_thread = threading.Thread(target=reader, args=("stderr", process.stderr), daemon=True)
    stdin_thread: threading.Thread | None = None
    stdout_thread.start()
    stderr_thread.start()
    if process.stdin is not None:
        def writer() -> None:
            try:
                process.stdin.write(str(input_text or "").encode("utf-8"))
                process.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass

        stdin_thread = threading.Thread(target=writer, daemon=True)
        stdin_thread.start()

    budget_reason = ""

    def output_budget_reason() -> str:
        with exceeded_lock:
            if "stderr" in exceeded_streams:
                return "stderr_bytes"
            if "stdout" in exceeded_streams:
                return "stdout_bytes"
        return ""

    while process.poll() is None:
        if exceeded.is_set():
            budget_reason = output_budget_reason()
            if budget_reason == "stdout_bytes":
                stderr_thread.join(timeout=0.05)
                budget_reason = output_budget_reason()
            break
        if time.monotonic() >= deadline:
            budget_reason = "timeout"
            break
        time.sleep(0.01)

    if budget_reason:
        if on_budget_exceeded is not None:
            try:
                on_budget_exceeded()
            except Exception:
                pass
        if process_job is not None:
            process_job.terminate()
        else:
            terminate_process_tree_sync(process)

    if process.poll() is None:
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass
    else:
        process.wait()

    if process_job is not None:
        process_job.close()
    drain_deadline = time.monotonic() + 1.0
    for thread in (stdout_thread, stderr_thread):
        thread.join(timeout=max(0.0, drain_deadline - time.monotonic()))
    closing.set()
    close_process_streams(process)
    close_deadline = time.monotonic() + 0.2
    for thread in (stdout_thread, stderr_thread, stdin_thread):
        if thread is not None:
            thread.join(timeout=max(0.0, close_deadline - time.monotonic()))
    stdout = bytes(buffers["stdout"]).decode("utf-8", errors="replace")
    stderr = bytes(buffers["stderr"]).decode("utf-8", errors="replace")
    with exceeded_lock:
        final_exceeded_streams = tuple(
            name for name in ("stdout", "stderr") if name in exceeded_streams
        )
    if "stderr" in final_exceeded_streams:
        budget_reason = "stderr_bytes"
    elif not budget_reason and "stdout" in final_exceeded_streams:
        budget_reason = "stdout_bytes"
    _git_diag_add(
        active_processes=-1,
        timeout_count=int(budget_reason == "timeout"),
        output_budget_count=int(bool(budget_reason and budget_reason != "timeout")),
        stdout_bytes=(
            stdout_byte_count[0] if stdout_digest is not None else len(buffers["stdout"])
        ),
        stderr_bytes=len(buffers["stderr"]),
    )
    returncode = process.returncode if isinstance(process.returncode, int) else -1
    result = subprocess.CompletedProcess(command, returncode, stdout, stderr)
    result.budget_reason = budget_reason  # type: ignore[attr-defined]
    result.budget_exceeded_streams = final_exceeded_streams  # type: ignore[attr-defined]
    result.stdout_digest = (  # type: ignore[attr-defined]
        stdout_digest.hexdigest() if stdout_digest is not None else ""
    )
    return result


def _raise(status: int, code: str, message: str):
    raise WebApiError(status=status, code=code, message=message)


def _normalize_repo_relative_path(path: str) -> str:
    if not isinstance(path, str) or not path:
        _raise(400, "missing_git_path", "缺少 Git 文件路径")
    path_obj = Path(path)
    if path_obj.anchor or ".." in path_obj.parts or "\x00" in path:
        _raise(400, "unsafe_git_path", "Git 文件路径不安全")

    return path.replace(os.sep, "/")


def _normalize_branch_name(name: str) -> str:
    value = (name or "").strip()
    if not value:
        _raise(400, "invalid_git_branch", "分支名不能为空")
    if len(value) > 120 or value.startswith("-") or any(ch.isspace() for ch in value):
        _raise(400, "invalid_git_branch", "分支名不合法")
    if "\\" in value or value.endswith("/") or value.endswith("."):
        _raise(400, "invalid_git_branch", "分支名不合法")
    return value


def _assert_valid_branch_name(repo_root: str, name: str) -> str:
    branch_name = _normalize_branch_name(name)
    result = _run_git(repo_root, ["check-ref-format", "--branch", branch_name], check=False)
    if result.returncode != 0:
        _raise(400, "invalid_git_branch", "分支名不合法")
    return branch_name


_STASH_REF_RE = re.compile(r"^stash@\{\d+\}$")
_COMMIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def _resolve_commit_ref(repo_root: str, ref: str) -> str:
    value = (ref or "").strip()
    if not _COMMIT_SHA_RE.match(value):
        _raise(400, "invalid_git_commit", "提交引用不合法")

    result = _run_git(repo_root, ["rev-parse", "--verify", f"{value}^{{commit}}"], check=False)
    if result.returncode != 0:
        _raise(400, "invalid_git_commit", "提交不存在")

    full_sha = (result.stdout or "").strip()
    if not full_sha:
        _raise(400, "invalid_git_commit", "提交不存在")
    return full_sha


def _normalize_stash_ref(ref: str) -> str:
    value = (ref or "").strip()
    if not _STASH_REF_RE.match(value):
        _raise(400, "invalid_git_stash_ref", "stash 引用不合法")
    return value


def _normalize_identity_scope(scope: str) -> str:
    value = (scope or "").strip().lower()
    if value not in {"global", "local"}:
        _raise(400, "invalid_git_identity_scope", "Git 用户配置范围不合法")
    return value


def _normalize_git_identity_value(value: Any, *, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        _raise(400, f"empty_git_{field}", "Git 用户名和邮箱不能为空")
    if len(text) > 200 or "\x00" in text or "\n" in text or "\r" in text:
        _raise(400, f"invalid_git_{field}", "Git 用户名或邮箱不合法")
    if field == "email" and ("@" not in text or any(ch.isspace() for ch in text)):
        _raise(400, "invalid_git_email", "Git 邮箱不合法")
    return text


_GIT_BASE_COMMAND = ("git", "--literal-pathspecs", "-c", "core.fsmonitor=false")


def _build_git_command(args: list[str]) -> list[str]:
    # H:/ 等非系统盘上的 fsmonitor 可能让 status/diff 长时间卡住，Web Git 统一禁用。
    return [*_GIT_BASE_COMMAND, *args]


def _git_path_chunks(
    prefix: list[str],
    paths: list[str],
    *,
    budget: int | None = None,
) -> list[list[str]]:
    """Split ``paths`` so every ``git <prefix> -- <paths>`` fits the command line.

    Windows rejects a command line longer than 32767 characters with
    ERROR_FILENAME_EXCED_RANGE, which Python raises as ``FileNotFoundError``
    (WinError 206). Batching keeps large Godot change sets from being reported
    as a missing Git executable.
    """
    limit = GIT_ARGV_PATH_BUDGET_CHARS if budget is None else budget
    if not paths:
        return []
    base_size = len(subprocess.list2cmdline([*_GIT_BASE_COMMAND, *prefix, "--"]))
    chunks: list[list[str]] = []
    current: list[str] = []
    size = base_size
    for path in paths:
        cost = len(subprocess.list2cmdline([path])) + 1
        if current and size + cost > limit:
            chunks.append(current)
            current = []
            size = base_size
        current.append(path)
        size += cost
    if current:
        chunks.append(current)
    return chunks


def _run_git_paths_in_batches(repo_root: str, prefix: list[str], paths: list[str]) -> None:
    for chunk in _git_path_chunks(prefix, paths):
        _run_git(repo_root, [*prefix, "--", *chunk])


def _raise_git_spawn_error(exc: OSError) -> NoReturn:
    """Report why Git could not start instead of always claiming it is missing."""
    if getattr(exc, "winerror", None) == 206:  # ERROR_FILENAME_EXCED_RANGE
        _raise(400, "git_argv_too_long", "Git 命令参数过多，超过 Windows 命令行长度限制")
    _raise(500, "git_not_found", f"未找到 git 可执行文件: {exc}")


def _git_command_name(args: list[str]) -> str:
    return str(args[0] if args else "").strip().lower()


def _git_command_writes_index(args: list[str]) -> bool:
    return _git_command_name(args) in _GIT_INDEX_WRITE_COMMANDS


def _git_command_is_read_only(args: list[str]) -> bool:
    """Whether the command only reads the repository.

    Reads skip the per-repo mutation lock so a long fetch/pull/push never
    blocks the Git page; they run with optional locks disabled instead.
    """
    name = _git_command_name(args)
    if name in _GIT_READ_ONLY_COMMANDS:
        return True
    rest = [str(arg) for arg in args[1:]]
    if name == "config":
        return any(arg in _GIT_CONFIG_READ_FLAGS for arg in rest)
    if name == "symbolic-ref":
        # Reading names one ref; writing names the ref and its new target.
        return len([arg for arg in rest if not arg.startswith("-")]) <= 1
    if name == "remote":
        return not rest or rest == ["-v"] or rest[0] == "get-url"
    if name == "stash":
        return bool(rest) and rest[0] in {"list", "show"}
    return False


def _git_command_profile(args: list[str], *, remote: bool) -> _GitCommandProfile:
    if remote:
        return _GitCommandProfile(config.TCB_GIT_REMOTE_TIMEOUT_SECONDS)
    if _git_command_writes_index(args):
        return _GitCommandProfile(config.TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS)
    if _git_command_name(args) == "ls-files":
        # Same time limit as every other local command; only the output cap differs.
        return _GitCommandProfile(
            config.TCB_GIT_LOCAL_TIMEOUT_SECONDS,
            stdout_max_bytes=GIT_UNTRACKED_MAX_BYTES,
        )
    return _GitCommandProfile(config.TCB_GIT_LOCAL_TIMEOUT_SECONDS)


def _git_command_env(args: list[str], env: dict[str, str] | None) -> dict[str, str] | None:
    if not _git_command_is_read_only(args):
        return env
    effective_env = os.environ.copy() if env is None else dict(env)
    effective_env["GIT_OPTIONAL_LOCKS"] = "0"
    return effective_env


def _git_index_lock_path(repo_root: str) -> Path:
    dot_git = Path(repo_root) / ".git"
    if dot_git.is_file():
        try:
            marker = dot_git.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            marker = ""
        if marker.lower().startswith("gitdir:"):
            git_dir = Path(marker.split(":", 1)[1].strip())
            if not git_dir.is_absolute():
                git_dir = dot_git.parent / git_dir
            return git_dir.resolve(strict=False) / "index.lock"
    return dot_git / "index.lock"


def _git_lock_identity(path: Path) -> tuple[int, int] | None:
    try:
        stat_result = path.stat()
    except OSError:
        return None
    return int(stat_result.st_dev), int(stat_result.st_ino)


def _remove_command_index_lock(path: Path, expected_identity: tuple[int, int] | None) -> None:
    if expected_identity is None or _git_lock_identity(path) != expected_identity:
        return
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError:
        _git_diag_add(stale_index_lock_cleanup_failure_count=1)
    else:
        _git_diag_add(stale_index_lock_cleanup_count=1)


def _run_git_process(
    repo_root: str,
    args: list[str],
    *,
    env: dict[str, str] | None,
    remote: bool,
    input_text: str | None = None,
    digest_stdout: bool = False,
    capture_full_stdout: bool = False,
) -> subprocess.CompletedProcess[str]:
    writes_index = _git_command_writes_index(args)
    index_lock_path = _git_index_lock_path(repo_root) if writes_index else None
    created_lock_identity: tuple[int, int] | None = None
    # Mutations stay serialized per repository; reads must not queue behind a
    # remote sync that may hold the lock for minutes.
    lock = nullcontext() if _git_command_is_read_only(args) and not remote else _git_repo_lock(repo_root)

    with lock:
        index_lock_existed = bool(index_lock_path and index_lock_path.exists())

        def capture_created_lock() -> None:
            nonlocal created_lock_identity
            if index_lock_path is not None and not index_lock_existed:
                created_lock_identity = _git_lock_identity(index_lock_path)

        result = _run_bounded_process(
            _build_git_command(args),
            cwd=repo_root,
            input_text=input_text,
            env=_git_command_env(args, env),
            profile=_git_command_profile(args, remote=remote),
            on_budget_exceeded=capture_created_lock if writes_index else None,
            digest_stdout=digest_stdout,
            capture_full_stdout=capture_full_stdout,
        )
        if str(getattr(result, "budget_reason", "") or "") and index_lock_path is not None:
            _remove_command_index_lock(index_lock_path, created_lock_identity)
        return result


def _run_git(
    repo_root: str,
    args: list[str],
    *,
    check: bool = True,
    env: dict[str, str] | None = None,
    remote: bool = False,
    allow_stdout_truncation: bool = False,
    digest_stdout: bool = False,
    capture_full_stdout: bool = False,
) -> subprocess.CompletedProcess[str]:
    try:
        result = _run_git_process(
            repo_root,
            args,
            env=env,
            remote=remote,
            digest_stdout=digest_stdout,
            capture_full_stdout=capture_full_stdout,
        )
    except FileNotFoundError as exc:
        _raise_git_spawn_error(exc)
        raise exc  # pragma: no cover

    budget_reason = _git_result_budget_reason(result)
    if (
        budget_reason
        and args
        and args[0] != "ls-files"
        and not (allow_stdout_truncation and budget_reason == "stdout_bytes")
    ):
        raise GitCommandError(f"Git 命令超过资源预算: {budget_reason}")
    if check and result.returncode != 0 and not budget_reason:
        output = (result.stderr or result.stdout or "").strip() or "Git 命令执行失败"
        raise GitCommandError(output)
    return result


def _git_result_budget_reason(result: subprocess.CompletedProcess[str]) -> str:
    exceeded_streams = set(getattr(result, "budget_exceeded_streams", ()) or ())
    if "stderr" in exceeded_streams:
        return "stderr_bytes"
    budget_reason = str(getattr(result, "budget_reason", "") or "")
    if budget_reason:
        return budget_reason
    return "stdout_bytes" if "stdout" in exceeded_streams else ""


def _run_git_stdout_digest(repo_root: str, args: list[str]) -> str:
    result = _run_git(repo_root, args, check=False, digest_stdout=True)
    return str(getattr(result, "stdout_digest", "") or "")


def _get_configured_git_ssh_command(repo_root: str) -> str:
    try:
        result = _run_git(repo_root, ["config", "--get", "core.sshCommand"], check=False)
    except (FileNotFoundError, GitCommandError):
        return ""

    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def _ssh_command_sets_strict_host_key_checking(ssh_command: str) -> bool:
    return bool(_SSH_STRICT_HOST_KEY_OPTION_RE.search(ssh_command))


def _build_git_remote_env(
    repo_root: str,
    auth_config: tuple[tuple[str, str], ...] = (),
) -> dict[str, str]:
    env = os.environ.copy()
    ssh_command = str(env.get("GIT_SSH_COMMAND") or "").strip()
    if not ssh_command:
        ssh_command = _get_configured_git_ssh_command(repo_root)
    if ssh_command:
        if not _ssh_command_sets_strict_host_key_checking(ssh_command):
            env["GIT_SSH_COMMAND"] = f"{ssh_command} -o StrictHostKeyChecking=accept-new"
        else:
            env["GIT_SSH_COMMAND"] = ssh_command
    elif "GIT_SSH" not in env:
        env["GIT_SSH_COMMAND"] = "ssh -o StrictHostKeyChecking=accept-new"
    if auth_config:
        # Account credentials travel through command-scope config in the
        # environment, never through argv. Prompts would only hide a rejected
        # account token behind an interactive credential window.
        append_git_config_env(env, auth_config)
        env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _run_git_with_input(
    repo_root: str,
    args: list[str],
    *,
    input_text: str,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    try:
        result = _run_git_process(
            repo_root,
            args,
            input_text=input_text,
            env=None,
            remote=False,
        )
    except FileNotFoundError as exc:
        _raise_git_spawn_error(exc)
        raise exc  # pragma: no cover

    budget_reason = _git_result_budget_reason(result)
    if budget_reason:
        raise GitCommandError(f"Git 命令超过资源预算: {budget_reason}")
    if check and result.returncode != 0:
        output = (result.stderr or result.stdout or "").strip() or "Git 命令执行失败"
        raise GitCommandError(output)
    return result


def _build_git_commit_cli_env() -> dict[str, str]:
    env = config.build_cli_environment()
    env["PYTHONUNBUFFERED"] = "1"
    if sys.platform == "win32":
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
    apply_git_fsmonitor_disabled_env(env)
    return env


def _terminate_process_sync(process: subprocess.Popen) -> None:
    try:
        if process.poll() is None:
            terminate_process_tree_sync(process)
    except Exception:
        pass


async def _communicate_process(process: subprocess.Popen, *, input_text: str | None = None) -> tuple[str, int]:
    try:
        if input_text is None:
            output, _ = await asyncio.to_thread(process.communicate)
        else:
            output, _ = await asyncio.to_thread(process.communicate, input=input_text)
    except Exception:
        _terminate_process_sync(process)
        raise
    finally:
        close_process_streams(process)
    return str(output or ""), int(process.returncode or 0)


def _start_cli_process(
    cmd: list[str],
    *,
    use_stdin: bool,
    cwd: str,
    env: dict[str, str],
) -> subprocess.Popen:
    return subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE if use_stdin else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=cwd,
        env=env,
        encoding="utf-8",
        errors="replace",
        **build_hidden_process_kwargs(),
    )


def _resolve_repo_root(working_dir: str) -> Optional[str]:
    try:
        result = _run_git(working_dir, ["rev-parse", "--show-toplevel"], check=False)
    except FileNotFoundError as exc:
        _raise_git_spawn_error(exc)
    except GitCommandError:
        return None

    if result.returncode != 0:
        return None
    output = (result.stdout or "").strip()
    if not output:
        return None
    return os.path.normpath(output)


def _get_git_working_dir(manager: MultiBotManager, alias: str) -> str:
    profile = get_profile_or_raise(manager, alias)
    return profile.working_dir


def _parse_numstat_value(value: str) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed >= 0 else 0


def _parse_git_numstat(output: str) -> dict[str, dict[str, int]]:
    """Parse ``git diff --numstat -z`` output.

    Ordinary records are ``added\\tdeleted\\tpath<NUL>``; renames leave the path
    field empty and append ``old<NUL>new<NUL>``. Paths are never C-quoted.
    """
    stats: dict[str, dict[str, int]] = {}
    records = (output or "").split("\x00")
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if not record:
            continue
        parts = record.split("\t", 2)
        if len(parts) < 3:
            continue
        path = parts[2]
        if not path:
            # Rename/copy: skip the original path and key stats by the destination.
            path = records[index + 1] if index + 1 < len(records) else ""
            index += 2
        if not path:
            continue
        current = stats.setdefault(path, {"additions": 0, "deletions": 0})
        current["additions"] += _parse_numstat_value(parts[0])
        current["deletions"] += _parse_numstat_value(parts[1])
    return stats


def _read_git_numstat(repo_root: str, args: list[str]) -> dict[str, dict[str, int]]:
    try:
        result = _run_git(repo_root, args, check=False)
    except GitCommandError:
        return {}
    if result.returncode != 0:
        return {}
    return _parse_git_numstat(result.stdout or "")


def _count_untracked_file_additions(repo_root: str, relative_path: str) -> int:
    safe_path = _normalize_repo_relative_path(relative_path)
    path = (Path(repo_root) / safe_path).resolve()
    try:
        repo_path = Path(repo_root).resolve()
        path.relative_to(repo_path)
        stat = path.stat()
    except (OSError, ValueError):
        return 0
    if not path.is_file() or stat.st_size > GIT_OVERVIEW_UNTRACKED_STATS_MAX_BYTES:
        return 0
    try:
        content = path.read_bytes()
    except OSError:
        return 0
    if b"\x00" in content:
        return 0
    if not content:
        return 0
    return content.count(b"\n") + (0 if content.endswith(b"\n") else 1)


def _merge_changed_file_stats(repo_root: str, changed_files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    has_unstaged = any(bool(item.get("unstaged")) for item in changed_files)
    has_staged = any(bool(item.get("staged")) for item in changed_files)
    unstaged_stats = _read_git_numstat(repo_root, ["diff", "--numstat", "-z", "--"]) if has_unstaged else {}
    staged_stats = _read_git_numstat(repo_root, ["diff", "--cached", "--numstat", "-z", "--"]) if has_staged else {}

    merged: list[dict[str, Any]] = []
    for item in changed_files:
        path = str(item.get("path") or "")
        stats = _zero_changed_file_stats()
        staged = staged_stats.get(path, {"additions": 0, "deletions": 0})
        unstaged = unstaged_stats.get(path, {"additions": 0, "deletions": 0})

        stats["staged_additions"] = int(staged.get("additions") or 0)
        stats["staged_deletions"] = int(staged.get("deletions") or 0)
        stats["unstaged_additions"] = int(unstaged.get("additions") or 0)
        stats["unstaged_deletions"] = int(unstaged.get("deletions") or 0)

        if item.get("untracked"):
            stats["unstaged_additions"] = _count_untracked_file_additions(repo_root, path)
            stats["unstaged_deletions"] = 0

        stats["additions"] = stats["staged_additions"] + stats["unstaged_additions"]
        stats["deletions"] = stats["staged_deletions"] + stats["unstaged_deletions"]
        merged.append({**item, **stats})
    return merged


def _relative_to_working_dir(repo_relative_path: str, working_dir: str, repo_root: str) -> Optional[str]:
    normalized_path = repo_relative_path.replace(os.sep, "/").rstrip("/")
    if not normalized_path:
        return None

    working_prefix = os.path.relpath(working_dir, repo_root).replace(os.sep, "/")
    if working_prefix == ".":
        return normalized_path

    prefix = f"{working_prefix.rstrip('/')}/"
    if normalized_path == working_prefix.rstrip("/"):
        return normalized_path.split("/")[-1]
    if not normalized_path.startswith(prefix):
        return None
    return normalized_path[len(prefix) :]


def _parse_tree_status_items(lines: list[str], *, working_dir: str, repo_root: str) -> dict[str, str]:
    items: dict[str, str] = {}
    for raw_line in lines:
        if not raw_line or raw_line.startswith("## "):
            continue

        entry = _parse_porcelain_entry(raw_line)
        if entry is None:
            continue
        status = entry["status"]
        path_text = entry["path"].rstrip("/")

        kind = _parse_tree_status_kind(status)
        if not kind:
            continue

        relative_path = _relative_to_working_dir(path_text, working_dir, repo_root)
        if not relative_path:
            continue

        items[relative_path] = kind
    return items


def _read_git_head_token(repo_root: str) -> str:
    git_dir = Path(repo_root) / ".git"
    head_path = git_dir / "HEAD"
    try:
        head_value = head_path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""
    if head_value.startswith("ref: "):
        ref_path = git_dir / head_value.removeprefix("ref: ").strip()
        try:
            return ref_path.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            return head_value
    return head_value


def _read_git_index_token(repo_root: str) -> tuple[int, int]:
    index_path = Path(repo_root) / ".git" / "index"
    try:
        index_stat = index_path.stat()
        return (int(index_stat.st_mtime_ns), int(index_stat.st_size))
    except OSError:
        return (0, 0)


def _status_path_token(repo_root: str, lines: list[str]) -> tuple[tuple[str, int, int], ...]:
    tokens: list[tuple[str, int, int]] = []
    for raw_line in lines:
        entry = _parse_porcelain_entry(raw_line)
        if entry is None:
            continue
        path_text = entry["path"]
        if not path_text:
            continue
        path = Path(repo_root) / path_text
        try:
            stat_result = path.stat()
            token = (path_text, int(stat_result.st_mtime_ns), int(stat_result.st_size))
        except OSError:
            token = (path_text, 0, 0)
        tokens.append(token)
    return tuple(sorted(tokens))


def _git_status_cache_key(repo_root: str) -> str:
    return os.path.normcase(os.path.abspath(repo_root))


def _keyed_repo_lock(locks: dict[str, Any], repo_root: str):
    cache_key = _git_status_cache_key(repo_root)
    with _GIT_STATUS_CACHE_LOCK:
        lock = locks.get(cache_key)
        if lock is None:
            lock = threading.RLock()
            locks[cache_key] = lock
        return lock


def _git_repo_lock(repo_root: str):
    """Serializes Git mutations on one repository."""
    return _keyed_repo_lock(_GIT_REPO_LOCKS, repo_root)


def _git_status_build_lock(repo_root: str):
    """Deduplicates concurrent status snapshot builds without waiting on mutations."""
    return _keyed_repo_lock(_GIT_STATUS_BUILD_LOCKS, repo_root)


def _read_git_status_cache(repo_root: str) -> dict[str, Any] | None:
    cache_key = _git_status_cache_key(repo_root)
    now = time.monotonic()
    with _GIT_STATUS_CACHE_LOCK:
        entry = dict(_GIT_STATUS_CACHE.get(cache_key) or {})
    if not entry:
        _git_diag_add(cache_misses=1)
        return None
    if now - float(entry.get("created_at") or 0.0) > _GIT_STATUS_CACHE_TTL_SECONDS:
        _git_diag_add(cache_misses=1)
        return None
    _git_diag_add(cache_hits=1)
    return entry


def _write_git_status_cache(repo_root: str, entry: dict[str, Any]) -> None:
    cache_key = _git_status_cache_key(repo_root)
    with _GIT_STATUS_CACHE_LOCK:
        _GIT_STATUS_CACHE[cache_key] = dict(entry)


def _invalidate_git_status_cache(repo_root: str) -> None:
    cache_key = _git_status_cache_key(repo_root)
    with _GIT_STATUS_CACHE_LOCK:
        _GIT_STATUS_CACHE.pop(cache_key, None)
        for recent_key in [key for key in _GIT_RECENT_COMMITS_CACHE if key[0] == cache_key]:
            _GIT_RECENT_COMMITS_CACHE.pop(recent_key, None)


def _is_git_transient_index_error(error: BaseException | str) -> bool:
    return bool(_GIT_TRANSIENT_INDEX_ERROR_RE.search(str(error)))


def _raise_git_index_busy() -> None:
    _raise(409, "git_index_busy", "Git 索引暂时被其它进程占用，请稍后重试")


def _run_git_status_command_with_retry(repo_root: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    return _run_git_status_command(repo_root, args, check=True)


def _run_git_status_command(
    repo_root: str,
    args: list[str],
    *,
    check: bool,
) -> subprocess.CompletedProcess[str]:
    try:
        result = _run_git(repo_root, args, check=check)
    except GitCommandError as exc:
        if not _is_git_transient_index_error(exc):
            raise
    else:
        if check or result.returncode == 0 or not _is_git_transient_index_error(result.stderr or result.stdout or ""):
            return result

    time.sleep(_GIT_STATUS_RETRY_DELAY_SECONDS)
    try:
        result = _run_git(repo_root, args, check=check)
    except GitCommandError as exc:
        if _is_git_transient_index_error(exc):
            _raise_git_index_busy()
        raise
    if not check and result.returncode != 0 and _is_git_transient_index_error(result.stderr or result.stdout or ""):
        _raise_git_index_busy()
    return result


def _read_git_status_text_with_retry(repo_root: str, args: list[str]) -> str:
    return _run_git_status_command(repo_root, args, check=False).stdout or ""


def _read_fresh_git_status_cache(repo_root: str) -> tuple[dict[str, Any] | None, str, tuple[int, int]]:
    cached = _read_git_status_cache(repo_root)
    head_token = _read_git_head_token(repo_root)
    index_token = _read_git_index_token(repo_root)
    if (
        cached
        and cached.get("head_token") == head_token
        and cached.get("index_token") == index_token
        and cached.get("status_path_token") == _status_path_token(repo_root, cached.get("tree_lines") or [])
    ):
        return cached, head_token, index_token
    return None, head_token, index_token


def _build_repo_status_snapshot(repo_root: str) -> dict[str, Any]:
    cached, head_token, index_token = _read_fresh_git_status_cache(repo_root)
    if cached:
        return cached

    with _git_status_build_lock(repo_root):
        cached, head_token, index_token = _read_fresh_git_status_cache(repo_root)
        if cached:
            return cached

        status_result = _run_git_status_command_with_retry(
            repo_root,
            [
                "status",
                "--porcelain=v2",
                "--branch",
                "-z",
                "--untracked-files=no",
            ],
        )
        branch_header, tracked_lines = _parse_porcelain_v2_z(status_result.stdout or "")
        untracked_result = _run_git_status_command_with_retry(
            repo_root,
            ["ls-files", "--others", "--exclude-standard", "-z"],
        )
        untracked_paths = [path for path in (untracked_result.stdout or "").split("\x00") if path]
        untracked_budget_reason = str(getattr(untracked_result, "budget_reason", "") or "")
        untracked_files_truncated = (
            len(untracked_paths) > GIT_OVERVIEW_CHANGED_FILES_LIMIT
            or bool(untracked_budget_reason)
        )
        retained_untracked = untracked_paths[:GIT_OVERVIEW_CHANGED_FILES_LIMIT]
        tree_lines = [*tracked_lines, *(f"?? {path}" for path in retained_untracked)]
        status_lines = [branch_header, *tree_lines]
        truncation_reason = (
            untracked_budget_reason
            or ("untracked_limit" if len(untracked_paths) > GIT_OVERVIEW_CHANGED_FILES_LIMIT else "")
        )
        entry = {
            "created_at": time.monotonic(),
            "head_token": head_token,
            "index_token": index_token,
            "branch_lines": status_lines,
            "tree_lines": tree_lines,
            "status_path_token": _status_path_token(repo_root, tree_lines),
            "status_truncated": untracked_files_truncated,
            "untracked_files_truncated": untracked_files_truncated,
            "count_lower_bound": len(tree_lines),
            "count_exact": not untracked_files_truncated,
            "truncation_reason": truncation_reason,
        }
        if not untracked_files_truncated:
            _write_git_status_cache(repo_root, entry)
        return entry


def _list_recent_commits(repo_root: str, limit: int = 8) -> list[dict[str, str]]:
    normalized_limit = max(1, int(limit or 8))
    cache_key = (_git_status_cache_key(repo_root), normalized_limit)
    head_token = _read_git_head_token(repo_root)
    with _GIT_STATUS_CACHE_LOCK:
        cached = dict(_GIT_RECENT_COMMITS_CACHE.get(cache_key) or {})
    if cached.get("head_token") == head_token:
        return [dict(item) for item in cached.get("items") or [] if isinstance(item, dict)]

    result = _run_git(
        repo_root,
        [
            "log",
            f"-n{normalized_limit}",
            "--date=iso",
            "--pretty=format:%H%x1f%h%x1f%an%x1f%ad%x1f%s%x1f%B%x1e",
        ],
        check=False,
    )
    if result.returncode != 0:
        return []

    items: list[dict[str, str]] = []
    for record in (result.stdout or "").split("\x1e"):
        record = record.rstrip("\r\n")
        if not record.strip():
            continue
        full_hash, short_hash, author_name, authored_at, subject, message = (
            record.split("\x1f") + ["", "", "", "", "", ""]
        )[:6]
        full_hash = full_hash.strip()
        short_hash = short_hash.strip()
        author_name = author_name.strip()
        authored_at = authored_at.strip()
        subject = subject.strip()
        items.append(
            {
                "hash": full_hash,
                "short_hash": short_hash,
                "author_name": author_name,
                "authored_at": authored_at,
                "subject": subject,
                "message": message,
            }
        )
    with _GIT_STATUS_CACHE_LOCK:
        _GIT_RECENT_COMMITS_CACHE[cache_key] = {
            "head_token": head_token,
            "items": [dict(item) for item in items],
        }
    return items


def _list_git_graph_commits(repo_root: str, *, scope: str, offset: int, limit: int) -> list[dict[str, Any]]:
    args = [
        "log",
        "--topo-order",
        f"--skip={offset}",
        f"-n{limit}",
        "--date=iso-strict",
        "--format=%H%x1f%P%x1f%h%x1f%an%x1f%aI%x1f%s%x1f%B%x00",
    ]
    args.append("--all" if scope == "all" else "HEAD")
    result = _run_git(repo_root, args, check=False)
    if result.returncode != 0:
        return []
    commits: list[dict[str, Any]] = []
    for record in (result.stdout or "").split("\x00"):
        record = record.rstrip("\r\n")
        if not record.strip():
            continue
        segments = record.split("\x1f", 6)
        if len(segments) < 7:
            continue
        full_hash = segments[0]
        parents_text = segments[1]
        short_hash = segments[2]
        author_name = segments[3]
        authored_at = segments[4]
        subject = segments[5]
        message = segments[6]
        full_hash = full_hash.strip()
        if not full_hash:
            continue
        commits.append(
            {
                "hash": full_hash,
                "parents": [item.strip() for item in parents_text.split() if item.strip()],
                "short_hash": short_hash.strip(),
                "author_name": author_name.strip(),
                "authored_at": authored_at.strip(),
                "subject": subject.strip(),
                "message": message.rstrip("\r\n"),
            }
        )
    return commits


def _list_git_graph_refs(repo_root: str) -> dict[str, list[dict[str, Any]]]:
    refs_by_commit: dict[str, list[dict[str, Any]]] = {}
    result = _run_git(
        repo_root,
        [
            "for-each-ref",
            "--format=%(refname)%00%(objectname)%00%(*objectname)%00%(objecttype)%00%(*objecttype)%00%(HEAD)",
            "refs/heads",
            "refs/remotes",
            "refs/tags",
        ],
        check=False,
    )
    if result.returncode == 0:
        for raw_line in (result.stdout or "").splitlines():
            if not raw_line:
                continue
            refname, object_hash, peeled_hash, object_type, peeled_type, head_marker = (
                raw_line.split("\x00") + ["", "", "", "", "", ""]
            )[:6]
            kind_name = _git_graph_ref_kind(refname)
            if kind_name is None:
                continue
            kind, name = kind_name
            commit_hash = ""
            if peeled_hash and peeled_type == "commit":
                commit_hash = peeled_hash
            elif object_type == "commit":
                commit_hash = object_hash
            if not commit_hash:
                continue
            refs_by_commit.setdefault(commit_hash, []).append(
                {
                    "name": name,
                    "kind": kind,
                    "current": kind == "local_branch" and head_marker == "*",
                }
            )

    head_result = _run_git(repo_root, ["rev-parse", "--verify", "HEAD^{commit}"], check=False)
    head_hash = (head_result.stdout or "").strip() if head_result.returncode == 0 else ""
    if head_hash:
        refs_by_commit.setdefault(head_hash, []).append({"name": "HEAD", "kind": "head", "current": True})

    order = {"head": 0, "local_branch": 1, "remote_branch": 2, "tag": 3}
    for refs in refs_by_commit.values():
        refs.sort(key=lambda item: (order.get(str(item.get("kind")), 99), str(item.get("name") or "")))
    return refs_by_commit


def _parse_branch_lines(lines: list[str]) -> list[dict[str, Any]]:
    branches: list[dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        name, head_marker, upstream, short_hash, subject = (line.split("\x00") + ["", "", "", "", ""])[:5]
        branches.append(
            {
                "name": name,
                "current": head_marker == "*",
                "upstream": upstream,
                "short_hash": short_hash,
                "subject": subject,
            }
        )
    return branches


def _list_git_branches_for_repo(repo_root: str) -> dict[str, Any]:
    result = _run_git(
        repo_root,
        [
            "branch",
            "--format=%(refname:short)%00%(HEAD)%00%(upstream:short)%00%(objectname:short)%00%(contents:subject)",
        ],
    )
    branches = _parse_branch_lines((result.stdout or "").splitlines())
    current = next((item["name"] for item in branches if item["current"]), "")
    return {
        "current_branch": current,
        "branches": branches,
    }


def _parse_stash_lines(lines: list[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        ref, full_hash, created_at, message = (line.split("\x1f") + ["", "", "", ""])[:4]
        items.append(
            {
                "ref": ref,
                "hash": full_hash[:12],
                "created_at": created_at,
                "message": message,
            }
        )
    return items


def _build_git_overview(working_dir: str, repo_root: Optional[str]) -> dict[str, Any]:
    if not repo_root:
        return {
            "repo_found": False,
            "can_init": True,
            "working_dir": working_dir,
            "repo_path": "",
            "repo_name": "",
            "current_branch": "",
            "is_clean": True,
            "ahead_count": 0,
            "behind_count": 0,
            "changed_files": [],
            "changed_files_truncated": False,
            "changed_files_total_estimate": 0,
            "status_truncated": False,
            "untracked_files_truncated": False,
            "count_lower_bound": 0,
            "count_exact": True,
            "truncation_reason": "",
            "recent_commits": [],
        }

    status_snapshot = _build_repo_status_snapshot(repo_root)
    status_lines = status_snapshot["branch_lines"]
    header = status_lines[0] if status_lines else ""
    current_branch, ahead_count, behind_count = _parse_status_header(header)
    changed_files = _parse_changed_files(status_lines[1:] if status_lines else [])
    changed_files_total = len(changed_files)
    changed_files_truncated = changed_files_total > GIT_OVERVIEW_CHANGED_FILES_LIMIT
    if changed_files_truncated:
        changed_files = changed_files[:GIT_OVERVIEW_CHANGED_FILES_LIMIT]
    changed_files = _merge_changed_file_stats(repo_root, changed_files)

    return {
        "repo_found": True,
        "can_init": False,
        "working_dir": working_dir,
        "repo_path": repo_root,
        "repo_name": Path(repo_root).name,
        "current_branch": current_branch,
        "is_clean": len(changed_files) == 0 and not bool(status_snapshot.get("status_truncated")),
        "ahead_count": ahead_count,
        "behind_count": behind_count,
        "changed_files": changed_files,
        "changed_files_truncated": changed_files_truncated,
        "changed_files_total_estimate": changed_files_total,
        "status_truncated": bool(status_snapshot.get("status_truncated")),
        "untracked_files_truncated": bool(status_snapshot.get("untracked_files_truncated")),
        "count_lower_bound": int(status_snapshot.get("count_lower_bound") or changed_files_total),
        "count_exact": bool(status_snapshot.get("count_exact", True)),
        "truncation_reason": str(status_snapshot.get("truncation_reason") or ""),
        "recent_commits": _list_recent_commits(repo_root),
    }


def _read_git_config_value(cwd: str, scope: str, key: str) -> str:
    result = _run_git(cwd, ["config", f"--{scope}", "--get", key], check=False)
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def _git_identity_for_scope(cwd: str, scope: str) -> dict[str, str]:
    return {
        "name": _read_git_config_value(cwd, scope, "user.name"),
        "email": _read_git_config_value(cwd, scope, "user.email"),
    }


def get_git_identity_config(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    working_dir = _get_git_working_dir(manager, alias)
    repo_root = _resolve_repo_root(working_dir)
    return {
        "repo_found": bool(repo_root),
        "repo_path": repo_root or "",
        "global": _git_identity_for_scope(working_dir, "global"),
        "local": _git_identity_for_scope(repo_root, "local") if repo_root else {"name": "", "email": ""},
    }


def update_git_identity_config(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    scope: str,
    name: Any,
    email: Any,
) -> dict[str, Any]:
    working_dir = _get_git_working_dir(manager, alias)
    repo_root = _resolve_repo_root(working_dir)
    normalized_scope = _normalize_identity_scope(scope)
    if normalized_scope == "local" and not repo_root:
        _raise(409, "not_git_repo", "当前目录不在 Git 仓库中")

    normalized_name = _normalize_git_identity_value(name, field="name")
    normalized_email = _normalize_git_identity_value(email, field="email")
    cwd = repo_root if normalized_scope == "local" and repo_root else working_dir

    try:
        _run_git(cwd, ["config", f"--{normalized_scope}", "user.name", normalized_name])
        _run_git(cwd, ["config", f"--{normalized_scope}", "user.email", normalized_email])
    except GitCommandError as exc:
        _raise(400, "git_identity_update_failed", str(exc))

    return get_git_identity_config(manager, alias, user_id)


def get_git_overview(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    working_dir = _get_git_working_dir(manager, alias)
    repo_root = _resolve_repo_root(working_dir)
    return _build_git_overview(working_dir, repo_root)


def _list_git_remote_names(repo_root: str) -> list[str]:
    result = _run_git(repo_root, ["remote"], check=False)
    return [
        line.strip()
        for line in str(getattr(result, "stdout", "") or "").splitlines()
        if line.strip()
    ]


def _local_git_sync_capabilities(repo_root: Optional[str]) -> dict[str, tuple[bool, str]]:
    if not repo_root:
        return {
            "fetch": (False, "git_not_repository"),
            "pull": (False, "git_not_repository"),
            "merge": (False, "git_not_repository"),
            "push": (False, "git_not_repository"),
            "remotes": (True, ""),
            "publish": (False, "git_not_repository"),
        }

    try:
        remotes = _list_git_remote_names(repo_root)
    except GitCommandError:
        remotes = []
    if not remotes:
        missing = (False, "git_remote_not_configured")
        return {
            "fetch": missing, "pull": missing, "merge": missing, "push": missing,
            "remotes": (True, ""), "publish": missing,
        }

    try:
        upstream = _run_git(
            repo_root,
            ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
            check=False,
        )
    except GitCommandError:
        upstream = None
    ready = (True, "")
    if upstream is not None and upstream.returncode == 0 and (getattr(upstream, "stdout", "") or "").strip():
        return {"fetch": ready, "pull": ready, "merge": ready, "push": ready, "remotes": ready, "publish": ready}
    no_upstream = (False, "git_upstream_not_configured")
    return {
        "fetch": ready, "pull": no_upstream, "merge": no_upstream, "push": no_upstream,
        "remotes": ready, "publish": ready,
    }


def get_git_capabilities(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    working_dir = _get_git_working_dir(manager, alias)
    try:
        result = _run_git(working_dir, ["--version"], check=False)
    except WebApiError as exc:
        if exc.code == "git_not_found":
            return build_git_capabilities(available=False, reason="git_not_found")
        raise
    if result.returncode != 0:
        return build_git_capabilities(available=False, reason="git_not_found")
    payload = build_git_capabilities(available=True)
    for name, (available, reason) in _local_git_sync_capabilities(_resolve_repo_root(working_dir)).items():
        payload["capabilities"][name]["available"] = available
        payload["capabilities"][name]["reason"] = "" if available else reason
    return payload


def get_git_commit_graph(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    scope: str = "all",
    limit: Any = GIT_COMMIT_GRAPH_DEFAULT_LIMIT,
    cursor: Any = "",
) -> dict[str, Any]:
    try:
        normalized_scope = _normalize_git_graph_scope(scope)
        normalized_limit = _normalize_git_graph_limit(limit)
        offset = _decode_git_graph_cursor(cursor, scope=normalized_scope)
    except GitGraphInputError as exc:
        _raise(400, exc.code, str(exc))
    _working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    commits = _list_git_graph_commits(repo_root, scope=normalized_scope, offset=offset, limit=normalized_limit + 1)
    refs_by_commit = _list_git_graph_refs(repo_root)
    nodes = _layout_git_graph_nodes(commits, refs_by_commit)
    has_more = len(nodes) > normalized_limit
    page_nodes = nodes[:normalized_limit]
    return {
        "repo_found": True,
        "scope": normalized_scope,
        "nodes": page_nodes,
        "has_more": has_more,
        "next_cursor": _encode_git_graph_cursor(
            offset=offset + normalized_limit,
            scope=normalized_scope,
            head_token=_read_git_head_token(repo_root),
        )
        if has_more
        else "",
    }


def get_git_tree_status(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    working_dir = _get_git_working_dir(manager, alias)
    repo_root = _resolve_repo_root(working_dir)
    if not repo_root:
        return {
            "repo_found": False,
            "working_dir": working_dir,
            "repo_path": "",
            "items": {},
        }

    snapshot = _build_repo_status_snapshot(repo_root)
    ignored_lines = [
        f"{entry['status']} {entry['path']}"
        for entry in _read_git_status_entries_z(
            repo_root,
            ["status", "--porcelain=1", "-z", "--ignored=matching", "--untracked-files=normal"],
        )
    ]
    return {
        "repo_found": True,
        "working_dir": working_dir,
        "repo_path": repo_root,
        "items": _parse_tree_status_items(
            [*snapshot["tree_lines"], *ignored_lines],
            working_dir=working_dir,
            repo_root=repo_root,
        ),
    }


def init_git_repository(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    working_dir = _get_git_working_dir(manager, alias)
    repo_root = _resolve_repo_root(working_dir)
    if repo_root:
        return _build_git_overview(working_dir, repo_root)

    try:
        _run_git(working_dir, ["init"])
    except GitCommandError as exc:
        _raise(400, "git_init_failed", str(exc))

    repo_root = _resolve_repo_root(working_dir)
    if repo_root:
        _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def _require_repo_root(manager: MultiBotManager, alias: str, user_id: int) -> tuple[str, str]:
    working_dir = _get_git_working_dir(manager, alias)
    repo_root = _resolve_repo_root(working_dir)
    if not repo_root:
        _raise(409, "not_git_repo", "当前目录不在 Git 仓库中")
    return working_dir, repo_root


def _read_git_commit_message_diff(repo_root: str, args: list[str]) -> tuple[str, bool]:
    result = _run_git(
        repo_root,
        args,
        check=False,
        allow_stdout_truncation=True,
    )
    return (
        result.stdout or "",
        str(getattr(result, "budget_reason", "") or "") == "stdout_bytes",
    )


@dataclass(frozen=True)
class _GitCommitDiffEntry:
    path: str
    pathspecs: tuple[str, ...]


@dataclass(frozen=True)
class _GitCommitDiffMetadata:
    cached: bool
    stat_text: str
    entries: list[_GitCommitDiffEntry]
    truncated: bool


@dataclass(frozen=True)
class _GitCommitDiffGroup:
    stat_text: str
    file_sections: list[str]
    truncated: bool
    has_changes: bool


def _sample_git_diff_items(items: list[Any], limit: int) -> list[Any]:
    if limit <= 0:
        return []
    if len(items) <= limit:
        return items
    last_index = len(items) - 1
    sample_last_index = limit - 1
    if sample_last_index == 0:
        return [items[0]]
    return [
        items[index * last_index // sample_last_index]
        for index in range(limit)
    ]


def _allocate_git_diff_sample_limits(counts: list[int]) -> list[int]:
    limits = [0] * len(counts)
    remaining = GIT_COMMIT_MESSAGE_DIFF_SAMPLE_MAX_FILES
    active = [index for index, count in enumerate(counts) if count > 0]
    while remaining > 0 and active:
        share = max(1, remaining // len(active))
        next_active: list[int] = []
        for position, index in enumerate(active):
            available = counts[index] - limits[index]
            take = min(available, share, remaining)
            limits[index] += take
            remaining -= take
            if limits[index] < counts[index]:
                next_active.append(index)
            if remaining == 0:
                next_active.extend(active[position + 1 :])
                break
        active = next_active
    return limits


def _parse_git_name_status_z(text: str) -> list[_GitCommitDiffEntry]:
    tokens = str(text or "").split("\0")
    entries: list[_GitCommitDiffEntry] = []
    index = 0
    while index < len(tokens):
        status = tokens[index]
        index += 1
        if not status:
            continue
        path_count = 2 if status[:1] in {"R", "C"} else 1
        if index + path_count > len(tokens):
            break
        pathspecs = tuple(tokens[index : index + path_count])
        index += path_count
        if not pathspecs or not pathspecs[-1]:
            continue
        entries.append(_GitCommitDiffEntry(path=pathspecs[-1], pathspecs=pathspecs))
    return list(dict.fromkeys(entries))


def _label_git_diff_section(text: str, *, scope: str, path: str) -> str:
    cleaned = str(text or "").strip()
    if not cleaned:
        return f"diff --git a/{path} b/{path}\nchange scope: {scope}\n[no textual diff]"
    first_line, separator, remainder = cleaned.partition("\n")
    return f"{first_line}\nchange scope: {scope}\n{remainder}" if separator else cleaned


def _read_git_commit_message_diff_metadata(
    repo_root: str,
    *,
    cached: bool,
) -> _GitCommitDiffMetadata:
    base_args = ["diff", *(["--cached"] if cached else [])]
    stat_text, stat_truncated = _read_git_commit_message_diff(
        repo_root,
        [*base_args, "--stat"],
    )
    paths_text, paths_truncated = _read_git_commit_message_diff(
        repo_root,
        [*base_args, "--find-renames", "--name-status", "-z"],
    )
    if paths_truncated and paths_text and not paths_text.endswith("\0"):
        paths_text = paths_text.rsplit("\0", 1)[0] if "\0" in paths_text else ""
    entries = _parse_git_name_status_z(paths_text)
    return _GitCommitDiffMetadata(
        cached=cached,
        stat_text=stat_text.strip(),
        entries=entries,
        truncated=stat_truncated or paths_truncated,
    )


def _read_git_commit_message_diff_group(
    repo_root: str,
    metadata: _GitCommitDiffMetadata,
    *,
    sample_limit: int,
) -> _GitCommitDiffGroup:
    base_args = ["diff", *(["--cached"] if metadata.cached else [])]
    sampled_entries = _sample_git_diff_items(metadata.entries, sample_limit)
    output_truncated = metadata.truncated or len(sampled_entries) < len(metadata.entries)
    file_sections: list[str] = []
    scope = "staged" if metadata.cached else "unstaged"

    for entry in sampled_entries:
        file_diff, file_truncated = _read_git_commit_message_diff(
            repo_root,
            [
                *base_args,
                "--find-renames",
                "--unified=1",
                "--",
                *entry.pathspecs,
            ],
        )
        if len(file_diff) > DIFF_CHAR_LIMIT:
            file_diff = file_diff[:DIFF_CHAR_LIMIT]
            file_truncated = True
        file_sections.append(
            _label_git_diff_section(file_diff, scope=scope, path=entry.path)
        )
        output_truncated = output_truncated or file_truncated

    return _GitCommitDiffGroup(
        stat_text=metadata.stat_text,
        file_sections=file_sections,
        truncated=output_truncated,
        has_changes=bool(metadata.entries),
    )


def _read_git_commit_message_context(repo_root: str) -> dict[str, Any]:
    status_entries = _read_git_status_entries_z(repo_root, ["status", "--porcelain=1", "-z"])
    status_text = _format_porcelain_entries(status_entries)
    staged_metadata = _read_git_commit_message_diff_metadata(
        repo_root,
        cached=True,
    )

    use_staged_diff = bool(staged_metadata.entries)
    if use_staged_diff:
        staged = _read_git_commit_message_diff_group(
            repo_root,
            staged_metadata,
            sample_limit=GIT_COMMIT_MESSAGE_DIFF_SAMPLE_MAX_FILES,
        )
        summary_parts = [f"=== STAGED FILE STATS ===\n{staged.stat_text or '(empty)'}"]
        file_sections = staged.file_sections
        git_output_truncated = staged.truncated
    else:
        unstaged_metadata = _read_git_commit_message_diff_metadata(
            repo_root,
            cached=False,
        )
        untracked_paths = _extract_untracked_paths(status_entries)
        unstaged_limit, untracked_limit = _allocate_git_diff_sample_limits(
            [len(unstaged_metadata.entries), len(untracked_paths)]
        )
        unstaged = _read_git_commit_message_diff_group(
            repo_root,
            unstaged_metadata,
            sample_limit=unstaged_limit,
        )
        untracked_summary, untracked_sections, untracked_truncated = (
            _read_git_commit_message_untracked(
                repo_root,
                untracked_paths,
                sample_limit=untracked_limit,
            )
        )
        summary_parts = []
        if unstaged.has_changes:
            summary_parts.append(
                f"=== UNSTAGED FILE STATS ===\n{unstaged.stat_text or '(empty)'}"
            )
        if untracked_summary:
            summary_parts.append(f"=== UNTRACKED FILES ===\n{untracked_summary}")
        file_sections = [*unstaged.file_sections, *untracked_sections]
        git_output_truncated = unstaged.truncated or untracked_truncated
    selected_diff = "\n\n".join([*summary_parts, *file_sections])
    truncated_diff, diff_truncated = truncate_diff_text(selected_diff)

    return {
        "status_text": status_text,
        "diff_text": truncated_diff,
        "use_staged_diff": use_staged_diff,
        "diff_truncated": git_output_truncated or diff_truncated,
    }


def _read_git_status_entries_z(repo_root: str, args: list[str]) -> list[dict[str, Any]]:
    return _parse_porcelain_v1_z(_read_git_status_text_with_retry(repo_root, args))


def _extract_untracked_paths(entries: list[dict[str, Any]]) -> list[str]:
    return _unique_paths([str(entry["path"] or "") for entry in entries if entry["untracked"]])


def _read_untracked_file_preview(repo_root: str, relative_path: str) -> str:
    target_path = _resolve_repo_worktree_path(repo_root, relative_path)
    try:
        target = Path(target_path)
        size = target.stat().st_size
        with target.open("rb") as handle:
            raw = handle.read(GIT_SMART_COMMIT_UNTRACKED_PREVIEW_LIMIT + 1)
    except OSError:
        return f"--- {relative_path} ---\n[unreadable]"
    if b"\x00" in raw:
        return f"--- {relative_path} ---\n[binary file]"

    preview = raw[:GIT_SMART_COMMIT_UNTRACKED_PREVIEW_LIMIT].decode("utf-8", errors="replace").strip()
    if size > GIT_SMART_COMMIT_UNTRACKED_PREVIEW_LIMIT or len(raw) > GIT_SMART_COMMIT_UNTRACKED_PREVIEW_LIMIT:
        preview = f"{preview}\n...[truncated]".strip()
    return f"--- {relative_path} ---\n{preview or '[empty file]'}"


def _read_git_commit_message_untracked(
    repo_root: str,
    paths: list[str],
    *,
    sample_limit: int,
) -> tuple[str, list[str], bool]:
    sampled_paths = _sample_git_diff_items(paths, sample_limit)
    sections = [
        (
            f"diff --git /dev/null b/{path}\n"
            f"change scope: untracked\n"
            f"{_read_untracked_file_preview(repo_root, path)}"
        )
        for path in sampled_paths
    ]
    return "\n".join(f"?? {path}" for path in paths), sections, len(sampled_paths) < len(paths)


def _read_git_smart_commit_message_context(repo_root: str) -> dict[str, Any]:
    status_entries = _read_git_status_entries_z(
        repo_root,
        ["status", "--porcelain=1", "-z", "--untracked-files=all"],
    )
    status_text = _format_porcelain_entries(status_entries)
    staged_metadata = _read_git_commit_message_diff_metadata(
        repo_root,
        cached=True,
    )
    unstaged_metadata = _read_git_commit_message_diff_metadata(
        repo_root,
        cached=False,
    )
    untracked_paths = _extract_untracked_paths(status_entries)
    staged_limit, unstaged_limit, untracked_limit = _allocate_git_diff_sample_limits(
        [
            len(staged_metadata.entries),
            len(unstaged_metadata.entries),
            len(untracked_paths),
        ]
    )
    staged = _read_git_commit_message_diff_group(
        repo_root,
        staged_metadata,
        sample_limit=staged_limit,
    )
    unstaged = _read_git_commit_message_diff_group(
        repo_root,
        unstaged_metadata,
        sample_limit=unstaged_limit,
    )
    untracked_summary, untracked_sections, untracked_truncated = (
        _read_git_commit_message_untracked(
            repo_root,
            untracked_paths,
            sample_limit=untracked_limit,
        )
    )

    summary_parts: list[str] = []
    if staged.has_changes:
        summary_parts.append(f"=== STAGED FILE STATS ===\n{staged.stat_text or '(empty)'}")
    if unstaged.has_changes:
        summary_parts.append(f"=== UNSTAGED FILE STATS ===\n{unstaged.stat_text or '(empty)'}")
    if untracked_summary:
        summary_parts.append(f"=== UNTRACKED FILES ===\n{untracked_summary}")
    sections = [
        *summary_parts,
        *staged.file_sections,
        *unstaged.file_sections,
        *untracked_sections,
    ]

    diff_text, diff_truncated = truncate_diff_text("\n\n".join(part for part in sections if part))
    return {
        "status_text": status_text,
        "diff_text": diff_text,
        "use_staged_diff": True,
        "diff_truncated": (
            diff_truncated
            or staged.truncated
            or unstaged.truncated
            or untracked_truncated
        ),
    }


def _build_git_worktree_snapshot(repo_root: str) -> str:
    status_text = _read_git_status_text_with_retry(
        repo_root,
        ["status", "--porcelain=1", "-z", "--untracked-files=all"],
    )
    staged_diff_digest = _run_git_stdout_digest(repo_root, ["diff", "--cached", "--find-renames"])
    unstaged_diff_digest = _run_git_stdout_digest(repo_root, ["diff", "--find-renames"])
    untracked_paths = _extract_untracked_paths(_parse_porcelain_v1_z(status_text))
    snapshot = hashlib.sha256()

    def update(value: str) -> None:
        encoded = value.encode("utf-8", errors="replace")
        snapshot.update(len(encoded).to_bytes(8, "big"))
        snapshot.update(encoded)

    update(status_text)
    update(staged_diff_digest)
    update(unstaged_diff_digest)
    for path in untracked_paths:
        update(path)
        update(_read_untracked_file_preview(repo_root, path))
    return snapshot.hexdigest()


async def _generate_git_commit_message_from_context(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    repo_root: str,
    context: dict[str, Any],
) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    cli_config = manager.get_git_commit_cli_config(alias)
    if str(cli_config.method or "cli").strip().lower() == "llm":
        prompt_text = build_commit_message_prompt(**context)
        timeout_seconds = float(cli_config.timeout_seconds)
        try:
            from bot.web.translation_service import get_translation_service

            response_text = await asyncio.wait_for(
                run_llm_commit_message(
                    prompt_text=prompt_text,
                    config=get_translation_service().config_store.get_config(),
                    timeout_seconds=timeout_seconds,
                ),
                timeout=timeout_seconds,
            )
        except (asyncio.TimeoutError, TimeoutError):
            _raise(504, "git_commit_message_timeout", "生成 commit message 超时")
        except OpenAICompatibleClientError as exc:
            code = "git_commit_message_auth_failed" if exc.status in (401, 403) else "git_commit_message_api_failed"
            _raise(400, code, exc.message)
        except ClientError:
            _raise(400, "git_commit_message_api_failed", "无法连接 LLM API")
        except ValueError as exc:
            _raise(400, "git_commit_message_failed", str(exc))
        return {"message": _parse_generated_commit_message(response_text)}

    cli_type = str(cli_config.cli_type or "").strip().lower()
    if cli_type == "antigravity":
        _raise(400, "git_commit_unsupported_cli", "Antigravity CLI 暂不支持生成 Git commit message")
    if cli_type == "deepseek":
        _raise(400, "git_commit_unsupported_cli", "DeepSeek Harness 暂不支持生成 Git commit message，请单独配置已支持的 CLI")
    cli_path = str(cli_config.cli_path or "").strip()
    resolved_cli = resolve_cli_executable(cli_path, repo_root)
    if not resolved_cli:
        _raise(400, "cli_not_found", f"未找到 CLI 可执行文件: {cli_path}")

    prompt_text = build_commit_message_prompt(**context)
    timeout_seconds = float(cli_config.timeout_seconds)
    env = _build_git_commit_cli_env()
    params_config = with_global_extra_args(cli_config.cli_params, config.CLI_GLOBAL_EXTRA_ARGS)
    if cli_type == "opencode":
        oc_params = params_config.to_dict()
        oc_extra = list(oc_params.setdefault("opencode", {}).get("extra_args") or [])
        for internal_flag in (ORBIT_OPENCODE_ARCHIVED_FLAG, ORBIT_OPENCODE_NO_SNAPSHOTS_FLAG):
            if internal_flag not in oc_extra:
                oc_extra.append(internal_flag)
        oc_params["opencode"]["extra_args"] = oc_extra
        params_config = CliParamsConfig.from_dict(oc_params)
    if cli_type == "codex_server":
        from bot.web.git_commit_message import run_codex_server_commit_message
        quota_capture = await start_codex_rate_limit_capture(
            env=env,
            command=[resolved_cli, "app-server", "--stdio", *params_config.get_params(cli_type).get("extra_args", [])],
        )
        try:
            raw_output, returncode = await asyncio.wait_for(
                run_codex_server_commit_message(
                    resolved_cli=resolved_cli, prompt_text=prompt_text, repo_root=repo_root,
                    env=env, params_config=params_config,
                ),
                timeout=timeout_seconds,
            )
        except (asyncio.TimeoutError, TimeoutError):
            _raise(504, "git_commit_message_timeout", "生成 commit message 超时")
        except ValueError as exc:
            _raise(400, "invalid_git_commit_cli_command", str(exc))
        except Exception as exc:
            _raise(400, "git_commit_message_failed", str(exc))
    else:
        try:
            cmd, use_stdin = build_cli_command(
                cli_type=cli_type,
                resolved_cli=resolved_cli,
                user_text=prompt_text,
                env=env,
                params_config=params_config,
                session_id=None,
                resume_session=False,
                json_output=True,
                working_dir=repo_root,
            )
        except ValueError as exc:
            _raise(400, "invalid_git_commit_cli_command", str(exc))

        quota_capture = None
        if cli_type == "codex":
            quota_capture = await start_codex_rate_limit_capture(env=env, command=cmd)

        try:
            process = _start_cli_process(
                cmd,
                use_stdin=use_stdin,
                cwd=repo_root,
                env=env,
            )
        except FileNotFoundError:
            _raise(400, "cli_not_found", f"未找到 CLI 可执行文件: {cli_path}")

        try:
            raw_output, returncode = await asyncio.wait_for(
                _communicate_process(process, input_text=prompt_text + "\n" if use_stdin else None),
                timeout=timeout_seconds,
            )
        except (asyncio.TimeoutError, TimeoutError):
            _terminate_process_sync(process)
            close_process_streams(process)
            _raise(504, "git_commit_message_timeout", "生成 commit message 超时")
        except (BrokenPipeError, OSError) as exc:
            close_process_streams(process)
            _raise(500, "git_commit_message_failed", f"写入 CLI 失败: {exc}")
        finally:
            close_process_streams(process)

    if cli_type in {"codex", "codex_server"}:
        await record_codex_rate_limit_capture(
            quota_capture,
            parse_codex_json_output_result(raw_output),
        )
        response_text, _ = parse_codex_json_output(raw_output)
    elif cli_type == "claude":
        response_text, _ = parse_claude_stream_json_output(raw_output)
    elif cli_type == "opencode":
        parsed_oc = parse_opencode_json_output(raw_output)
        response_text = parsed_oc.final_text if not parsed_oc.terminal_error else (parsed_oc.terminal_error or raw_output.strip())
    else:
        response_text = raw_output.strip()

    if returncode != 0:
        detail = response_text.strip() or raw_output.strip() or "CLI 执行失败"
        _raise(400, "git_commit_message_failed", detail)

    return {"message": _parse_generated_commit_message(response_text)}


def _parse_generated_commit_message(response_text: str) -> str:
    """A reply outside the JSON format fails the generation, so a smart commit stops before staging."""
    try:
        return parse_commit_message_reply(response_text)
    except CommitMessageFormatError as exc:
        _raise(400, "git_commit_message_parse_failed", f"生成结果不符合约定的 JSON 格式（{exc}），已终止")


def get_git_commit_message_cli_config(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    config = manager.get_git_commit_cli_config(alias)
    return build_git_commit_cli_config(profile, config)


def _set_commit_cli_param(params: CliParamsConfig, cli_type: str, key: str, value: Any) -> None:
    try:
        set_cli_param(cli_type, params.get_params(cli_type), key, coerce_param_value(cli_type, key, value))
    except ValueError as exc:
        _raise(400, "invalid_param_value", str(exc))


@saves_choice
async def update_git_commit_message_cli_config(
    manager: MultiBotManager,
    alias: str,
    *,
    method: Any = None,
    cli_type: Any = None,
    cli_path: Any = None,
    params: Any = None,
    timeout_seconds: Any = None,
    key: Any = None,
    value: Any = None,
) -> dict[str, Any]:
    profile = get_profile_or_raise(manager, alias)
    if params or key:
        # This takes a while, so the settings to change are read after it.
        asked = cli_type or manager.get_git_commit_cli_config(alias).cli_type or profile.cli_type
        await asyncio.to_thread(look_up_services, str(asked).strip().lower(), profile.working_dir)
    current = manager.get_git_commit_cli_config(alias)
    next_cli_type = str(cli_type or current.cli_type or profile.cli_type).strip().lower()
    next_cli_path = str(cli_path if cli_path is not None else current.cli_path).strip()
    next_params = CliParamsConfig.from_dict(current.cli_params.to_dict())

    resolved_timeout = current.timeout_seconds if timeout_seconds is None else timeout_seconds
    if isinstance(resolved_timeout, bool):
        _raise(400, "invalid_git_commit_timeout", "Git commit message 超时必须是有限正数")
    try:
        resolved_timeout = float(resolved_timeout)
    except (TypeError, ValueError, OverflowError):
        _raise(400, "invalid_git_commit_timeout", "Git commit message 超时必须是有限正数")
    if not math.isfinite(resolved_timeout) or resolved_timeout <= 0:
        _raise(400, "invalid_git_commit_timeout", "Git commit message 超时必须是有限正数")

    if params is not None:
        if not isinstance(params, dict):
            _raise(400, "invalid_params", "params 必须是 JSON 对象")
        for param_key, param_value in params.items():
            key_text = str(param_key or "").strip()
            if not key_text:
                continue
            _set_commit_cli_param(next_params, next_cli_type, key_text, param_value)

    key_text = str(key or "").strip()
    if key_text:
        _set_commit_cli_param(next_params, next_cli_type, key_text, value)

    try:
        await manager.set_git_commit_cli_config(
            alias,
            method=str(method or current.method or "cli").strip().lower(),
            cli_type=next_cli_type,
            cli_path=next_cli_path,
            cli_params=next_params,
            timeout_seconds=resolved_timeout,
        )
    except ValueError as exc:
        _raise(400, "invalid_git_commit_cli_config", str(exc))
    return get_git_commit_message_cli_config(manager, alias)


async def reset_git_commit_message_cli_config(manager: MultiBotManager, alias: str) -> dict[str, Any]:
    await manager.reset_git_commit_cli_config(alias)
    return get_git_commit_message_cli_config(manager, alias)


async def generate_git_commit_message(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    _working_dir, repo_root = await asyncio.to_thread(_require_repo_root, manager, alias, user_id)
    context = await asyncio.to_thread(_read_git_commit_message_context, repo_root)
    return await _generate_git_commit_message_from_context(
        manager,
        alias,
        user_id,
        repo_root=repo_root,
        context=context,
    )


def get_git_status_porcelain_snapshot(repo_root: str) -> str:
    return _build_git_worktree_snapshot(repo_root)


def get_git_status_porcelain_text(repo_root: str) -> str:
    return _format_porcelain_entries(
        _read_git_status_entries_z(repo_root, ["status", "--porcelain=1", "-z", "--untracked-files=all"])
    )


def get_git_smart_commit_repo_hint(manager: MultiBotManager, alias: str) -> tuple[str, str]:
    working_dir = _get_git_working_dir(manager, alias)
    return working_dir, _resolve_repo_root(working_dir) or ""


def preflight_git_smart_commit(manager: MultiBotManager, alias: str, user_id: int) -> tuple[str, str, str]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    status_text = get_git_status_porcelain_text(repo_root)
    if not status_text.strip():
        _raise(409, "git_no_changes", "当前没有可提交的改动")
    snapshot = get_git_status_porcelain_snapshot(repo_root)

    cli_config = manager.get_git_commit_cli_config(alias)
    cli_path = str(cli_config.cli_path or "").strip()
    resolved_cli = resolve_cli_executable(cli_path, repo_root)
    if not resolved_cli:
        _raise(400, "cli_not_found", f"未找到 CLI 可执行文件: {cli_path}")
    return working_dir, repo_root, snapshot


async def generate_git_smart_commit_message(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    repo_root: str,
) -> dict[str, Any]:
    context = await asyncio.to_thread(_read_git_smart_commit_message_context, repo_root)
    return await _generate_git_commit_message_from_context(
        manager,
        alias,
        user_id,
        repo_root=repo_root,
        context=context,
    )


def ensure_git_status_snapshot_unchanged(repo_root: str, expected_snapshot: str) -> None:
    current_snapshot = get_git_status_porcelain_snapshot(repo_root)
    if current_snapshot != expected_snapshot:
        _raise(409, "git_worktree_changed", "生成期间工作区已变化，请重新生成提交说明")


def stage_all_git_changes(repo_root: str) -> None:
    try:
        _run_git(repo_root, ["add", "-A"])
    except GitCommandError as exc:
        _raise(400, "git_stage_failed", str(exc))


def commit_git_message(repo_root: str, message: str) -> None:
    commit_message = (message or "").strip()
    if not commit_message:
        _raise(400, "empty_commit_message", "提交说明不能为空")
    try:
        _run_git_with_input(repo_root, ["commit", "-F", "-"], input_text=commit_message)
    except GitCommandError as exc:
        _raise(400, "git_commit_failed", str(exc))


def list_git_branches(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    _, repo_root = _require_repo_root(manager, alias, user_id)
    try:
        return _list_git_branches_for_repo(repo_root)
    except GitCommandError as exc:
        _raise(400, "git_branch_list_failed", str(exc))


def create_git_branch(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    name: str,
    start_point: str = "",
) -> dict[str, Any]:
    _, repo_root = _require_repo_root(manager, alias, user_id)
    branch_name = _assert_valid_branch_name(repo_root, name)
    args = ["branch", branch_name]
    if (start_point or "").strip():
        args.append(_resolve_commit_ref(repo_root, start_point))
    try:
        _run_git(repo_root, args)
        return _list_git_branches_for_repo(repo_root)
    except GitCommandError as exc:
        _raise(400, "git_branch_create_failed", str(exc))


def reset_git_branch_to_commit(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    commit: str,
    mode: str = "mixed",
) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    reset_mode = (mode or "mixed").strip().lower()
    if reset_mode not in {"soft", "mixed", "hard"}:
        _raise(400, "invalid_git_reset_mode", "reset 模式不合法")

    full_sha = _resolve_commit_ref(repo_root, commit)
    head_result = _run_git(repo_root, ["symbolic-ref", "--short", "HEAD"], check=False)
    if head_result.returncode != 0 or not (head_result.stdout or "").strip():
        _raise(409, "git_detached_head", "当前处于 detached HEAD，无法重置分支")

    status_result = _run_git(repo_root, ["status", "--porcelain"], check=False)
    if (status_result.stdout or "").strip():
        _raise(409, "git_dirty_worktree", "工作区有未提交改动，无法重置分支")

    ancestor_result = _run_git(repo_root, ["merge-base", "--is-ancestor", full_sha, "HEAD"], check=False)
    if ancestor_result.returncode != 0:
        _raise(409, "git_commit_not_ancestor", "目标提交不是当前 HEAD 的祖先")

    try:
        _run_git(repo_root, ["reset", f"--{reset_mode}", full_sha])
    except GitCommandError as exc:
        _raise(400, "git_branch_reset_failed", str(exc))

    _invalidate_git_status_cache(repo_root)
    overview = _build_git_overview(working_dir, repo_root)
    branches = _list_git_branches_for_repo(repo_root)
    return {
        "message": "分支已重置",
        "overview": overview,
        "branches": branches["branches"],
        "current_branch": branches["current_branch"],
        "head_commit": full_sha,
    }


def switch_git_branch(manager: MultiBotManager, alias: str, user_id: int, name: str) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    branch_name = _assert_valid_branch_name(repo_root, name)
    try:
        _run_git(repo_root, ["switch", branch_name])
        return {
            "branches": _list_git_branches_for_repo(repo_root)["branches"],
            "current_branch": _build_git_overview(working_dir, repo_root)["current_branch"],
        }
    except GitCommandError as exc:
        _raise(400, "git_branch_switch_failed", str(exc))


def _get_status_entries(repo_root: str, paths: list[str] | None = None) -> list[dict[str, Any]]:
    args = ["status", "--porcelain=1", "-z", "--untracked-files=all"]
    if not paths:
        result = _run_git_status_command_with_retry(repo_root, args)
        return _parse_porcelain_v1_z(result.stdout or "")
    output: list[str] = []
    for chunk in _git_path_chunks(args, paths):
        result = _run_git_status_command_with_retry(repo_root, [*args, "--", *chunk])
        output.append(result.stdout or "")
    return _parse_porcelain_v1_z("".join(output))


def _unique_paths(paths: list[str]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for path in paths:
        if not path or path in seen:
            continue
        seen.add(path)
        ordered.append(path)
    return ordered


def _repo_has_head_commit(repo_root: str) -> bool:
    return _run_git(repo_root, ["rev-parse", "--verify", "HEAD"], check=False).returncode == 0


def _resolve_repo_worktree_path(repo_root: str, relative_path: str) -> str:
    repo_root_abs = os.path.abspath(repo_root)
    target_path = os.path.abspath(os.path.join(repo_root_abs, relative_path))
    if os.path.commonpath([repo_root_abs, target_path]) != repo_root_abs:
        _raise(400, "unsafe_git_path", "Git 文件路径不安全")
    return target_path


def _delete_worktree_path(repo_root: str, relative_path: str) -> None:
    target_path = _resolve_repo_worktree_path(repo_root, relative_path)
    if os.path.isdir(target_path) and not os.path.islink(target_path):
        shutil.rmtree(target_path, ignore_errors=True)
    elif os.path.lexists(target_path):
        os.remove(target_path)

    repo_root_abs = os.path.abspath(repo_root)
    parent = os.path.dirname(target_path)
    while parent and parent != repo_root_abs:
        try:
            os.rmdir(parent)
        except OSError:
            break
        parent = os.path.dirname(parent)


def _restore_git_paths(repo_root: str, paths: list[str], *, error_code: str) -> None:
    if not paths:
        return
    if not _repo_has_head_commit(repo_root):
        _raise(400, error_code, "当前仓库还没有可恢复的提交")

    restore_prefix = ["restore", "--source=HEAD", "--staged", "--worktree"]
    for chunk in _git_path_chunks(restore_prefix, paths):
        try:
            _run_git(repo_root, [*restore_prefix, "--", *chunk])
            continue
        except GitCommandError:
            pass
        try:
            _run_git(repo_root, ["reset", "HEAD", "--", *chunk])
            _run_git(repo_root, ["checkout", "--", *chunk])
        except GitCommandError as exc:
            _raise(400, error_code, str(exc))


def _unstage_added_git_paths(repo_root: str, paths: list[str], *, error_code: str) -> None:
    if not paths:
        return
    for chunk in _git_path_chunks(["rm", "--cached", "-f"], paths):
        try:
            _run_git(repo_root, ["rm", "--cached", "-f", "--", *chunk])
        except GitCommandError as exc:
            _raise(400, error_code, str(exc))


def _discard_status_entries(repo_root: str, entries: list[dict[str, Any]], *, error_code: str) -> None:
    restore_paths: list[str] = []
    unstage_and_remove_paths: list[str] = []
    remove_paths: list[str] = []

    for entry in entries:
        path = entry["path"]
        status = entry["status"]
        original_path = entry.get("original_path") or ""

        if entry["untracked"]:
            remove_paths.append(path)
            continue

        if "R" in status and original_path:
            restore_paths.append(original_path)
            if path != original_path:
                # Like the remote service: drop the destination from the index too.
                unstage_and_remove_paths.append(path)
                remove_paths.append(path)
            continue

        if "C" in status and original_path:
            unstage_and_remove_paths.append(path)
            remove_paths.append(path)
            continue

        if status.startswith("A"):
            unstage_and_remove_paths.append(path)
            remove_paths.append(path)
            continue

        restore_paths.append(path)

    _restore_git_paths(repo_root, _unique_paths(restore_paths), error_code=error_code)
    _unstage_added_git_paths(repo_root, _unique_paths(unstage_and_remove_paths), error_code=error_code)

    for path in _unique_paths(remove_paths):
        _delete_worktree_path(repo_root, path)


def get_git_diff(manager: MultiBotManager, alias: str, user_id: int, path: str, staged: bool = False) -> dict[str, Any]:
    _, repo_root = _require_repo_root(manager, alias, user_id)
    relative_path = _normalize_repo_relative_path(path)
    args = ["diff", "--no-color", "--unified=2147483647"]
    if staged:
        args.append("--cached")
    args.extend(["--", relative_path])

    try:
        result = _run_git(repo_root, args, capture_full_stdout=True)
    except GitCommandError as exc:
        _raise(400, "git_diff_failed", str(exc))

    diff_output = result.stdout or ""
    if not staged and not diff_output:
        candidate = (Path(repo_root) / relative_path).resolve()
        try:
            candidate.relative_to(Path(repo_root).resolve())
            is_file = candidate.is_file()
        except (OSError, ValueError):
            is_file = False
        if is_file:
            try:
                untracked = _run_git(
                    repo_root,
                    ["ls-files", "--others", "--exclude-standard", "--", relative_path],
                    check=False,
                )
                if (untracked.stdout or "").strip():
                    untracked_diff = _run_git(
                        repo_root,
                        ["diff", "--no-index", "--no-color", "--unified=2147483647", "--", os.devnull, relative_path],
                        check=False,
                        capture_full_stdout=True,
                    )
                    diff_output = untracked_diff.stdout or ""
            except GitCommandError:
                pass

    diff_text = diff_output
    truncated = False

    return {
        "path": relative_path,
        "staged": staged,
        "diff": diff_text,
        "truncated": truncated,
    }


def stage_git_paths(manager: MultiBotManager, alias: str, user_id: int, paths: list[str]) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    normalized = [_normalize_repo_relative_path(path) for path in paths if path]
    if not normalized:
        _raise(400, "missing_git_paths", "至少选择一个文件")

    try:
        _run_git_paths_in_batches(repo_root, ["add"], normalized)
    except GitCommandError as exc:
        _raise(400, "git_stage_failed", str(exc))

    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def unstage_git_paths(manager: MultiBotManager, alias: str, user_id: int, paths: list[str]) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    normalized = [_normalize_repo_relative_path(path) for path in paths if path]
    if not normalized:
        _raise(400, "missing_git_paths", "至少选择一个文件")

    for chunk in _git_path_chunks(["restore", "--staged"], normalized):
        try:
            _run_git(repo_root, ["restore", "--staged", "--", *chunk])
        except GitCommandError:
            try:
                _run_git(repo_root, ["reset", "HEAD", "--", *chunk])
            except GitCommandError as exc:
                _raise(400, "git_unstage_failed", str(exc))

    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def discard_git_paths(manager: MultiBotManager, alias: str, user_id: int, paths: list[str]) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    normalized = _unique_paths([_normalize_repo_relative_path(path) for path in paths if path])
    if not normalized:
        _raise(400, "missing_git_paths", "至少选择一个文件")

    entries = _get_status_entries(repo_root, normalized)
    _discard_status_entries(repo_root, entries, error_code="git_discard_failed")
    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def discard_all_git_changes(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    entries = _get_status_entries(repo_root)
    _discard_status_entries(repo_root, entries, error_code="git_discard_all_failed")
    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def commit_git_changes(manager: MultiBotManager, alias: str, user_id: int, message: str) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    commit_message = (message or "").strip()
    if not commit_message:
        _raise(400, "empty_commit_message", "提交说明不能为空")

    try:
        _run_git(repo_root, ["commit", "-m", commit_message])
    except GitCommandError as exc:
        _raise(400, "git_commit_failed", str(exc))

    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


_GITHUB_AUTH_FAILURE_MARKERS = (
    "could not read username",
    "authentication failed",
    "invalid username or password",
    "terminal prompts disabled",
    "repository not found",
    "permission to",
    "returned error: 403",
)


def _git_network_error_message(exc: BaseException, auth_config: tuple[tuple[str, str], ...]) -> str:
    message = redact_git_secret_text(exc)
    lowered = message.lower()
    if auth_config and "github.com" in lowered and any(marker in lowered for marker in _GITHUB_AUTH_FAILURE_MARKERS):
        message += "\n已对 github.com 使用 Orbit 中连接的 GitHub 账号；请确认令牌未失效或被撤销，并拥有该仓库的读写权限。"
    return message


def _run_git_action(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    args: list[str],
    *,
    error_code: str,
    error_message: str,
    remote: bool = False,
    auth_config: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    try:
        _run_git(
            repo_root,
            args,
            env=_build_git_remote_env(repo_root, auth_config) if remote else None,
            remote=remote,
        )
    except GitCommandError as exc:
        _raise(400, error_code, _git_network_error_message(exc, auth_config) if remote else str(exc))
    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def fetch_git_remote(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    auth_config: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    return _run_git_action(
        manager,
        alias,
        user_id,
        ["fetch", "--all", "--prune"],
        error_code="git_fetch_failed",
        error_message="抓取远端失败",
        remote=True,
        auth_config=auth_config,
    )


def pull_git_remote(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    auth_config: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    return _run_git_action(
        manager,
        alias,
        user_id,
        ["pull", "--ff-only"],
        error_code="git_pull_failed",
        error_message="拉取远端失败",
        remote=True,
        auth_config=auth_config,
    )


# --no-rebase/--ff override pull.rebase and pull.ff so the button always performs
# a real merge; --no-edit keeps Git from opening an editor for the merge commit.
_GIT_MERGE_UPSTREAM_ARGS = ["pull", "--no-rebase", "--ff", "--no-edit"]
_GIT_MERGE_CONFLICT_PATHS_LIMIT = 20


def _git_merge_in_progress(repo_root: str) -> bool:
    result = _run_git(repo_root, ["rev-parse", "--quiet", "--verify", "MERGE_HEAD"], check=False)
    return result.returncode == 0


def _rollback_failed_git_merge(repo_root: str, failure: str) -> tuple[int, str, str]:
    """Undo a merge Git stopped halfway and describe why it stopped."""
    if not _git_merge_in_progress(repo_root):
        # Git refused before touching the worktree (network, overlapping local changes...).
        return 400, "git_merge_failed", failure
    unmerged = _run_git(repo_root, ["diff", "--name-only", "--diff-filter=U", "-z"], check=False)
    conflicts = [path for path in (unmerged.stdout or "").split("\x00") if path]
    aborted = _run_git(repo_root, ["merge", "--abort"], check=False).returncode == 0
    rollback = (
        "已撤销本次合并，本地保持合并前的状态。"
        if aborted
        else "自动撤销失败，请在终端执行 git merge --abort 后再试。"
    )
    if not conflicts:
        return 400, "git_merge_failed", f"{failure}\n{rollback}"
    listed = [f"  {path}" for path in conflicts[:_GIT_MERGE_CONFLICT_PATHS_LIMIT]]
    if len(conflicts) > len(listed):
        listed.append(f"  ... 共 {len(conflicts)} 个文件")
    return 409, "git_merge_conflict", "\n".join(["远端与本地存在冲突，无法自动合并：", *listed, rollback])


def merge_git_remote(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    auth_config: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    """Merge the upstream branch into the current branch, leaving no half-finished merge behind."""
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    if _git_merge_in_progress(repo_root):
        # Never roll back a merge this request did not start.
        _raise(409, "git_merge_in_progress", "仓库中已有未完成的合并，请先完成或中止后再试")

    try:
        result = _run_git(
            repo_root,
            _GIT_MERGE_UPSTREAM_ARGS,
            check=False,
            env=_build_git_remote_env(repo_root, auth_config),
            remote=True,
        )
        failure = "" if result.returncode == 0 else (result.stderr or result.stdout or "").strip() or "Git 命令执行失败"
    except GitCommandError as exc:
        failure = str(exc)
    if not failure:
        _invalidate_git_status_cache(repo_root)
        return _build_git_overview(working_dir, repo_root)

    failure = _git_network_error_message(failure, auth_config)
    try:
        status, code, message = _rollback_failed_git_merge(repo_root, failure)
    except GitCommandError:
        status, code, message = 400, "git_merge_failed", failure
    _invalidate_git_status_cache(repo_root)
    _raise(status, code, message)


def push_git_remote(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    *,
    auth_config: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    return _run_git_action(
        manager,
        alias,
        user_id,
        ["push"],
        error_code="git_push_failed",
        error_message="推送远端失败",
        remote=True,
        auth_config=auth_config,
    )


def _git_remote_input_error(exc: GitRemoteInputError):
    _raise(400, exc.code, str(exc))


def _current_git_branch_and_upstream(repo_root: str) -> tuple[str, str]:
    head = _run_git(repo_root, ["symbolic-ref", "--quiet", "--short", "HEAD"], check=False)
    branch = (head.stdout or "").strip() if head.returncode == 0 else ""
    if not branch:
        return "", ""
    upstream = _run_git(
        repo_root,
        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
        check=False,
    )
    return branch, (upstream.stdout or "").strip() if upstream.returncode == 0 else ""


def _build_git_remotes_payload(working_dir: str, repo_root: Optional[str]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "repo_found": bool(repo_root),
        "working_dir": working_dir,
        "repo_path": repo_root or "",
        "current_branch": "",
        "upstream": "",
        "has_commits": False,
        "remotes": [],
        # Local Git can use the requester's connected GitHub account.
        "github_account_auth": True,
    }
    if not repo_root:
        return payload
    try:
        result = _run_git(repo_root, ["remote", "-v"])
        branch, upstream = _current_git_branch_and_upstream(repo_root)
    except GitCommandError as exc:
        _raise(400, "git_remote_list_failed", redact_git_secret_text(exc))
    payload.update({
        "current_branch": branch,
        "upstream": upstream,
        "has_commits": _repo_has_head_commit(repo_root),
        "remotes": [
            build_git_remote_entry(item["name"], item["fetch_urls"], item["push_urls"])
            for item in parse_git_remote_verbose(result.stdout or "")
        ],
    })
    return payload


def _require_existing_git_remote(repo_root: str, name: Any) -> str:
    try:
        remote_name = normalize_existing_git_remote_name(name)
    except GitRemoteInputError as exc:
        _git_remote_input_error(exc)
    if remote_name not in _list_git_remote_names(repo_root):
        _raise(404, "git_remote_not_found", f"远端 {remote_name} 不存在")
    return remote_name


def list_git_remotes(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    working_dir = _get_git_working_dir(manager, alias)
    return _build_git_remotes_payload(working_dir, _resolve_repo_root(working_dir))


def clone_git_repository(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    name: Any,
    url: Any,
    *,
    auth_config: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    """Bind a remote and clone it into a workspace that is not a repository."""
    working_dir = _get_git_working_dir(manager, alias)
    if _resolve_repo_root(working_dir):
        _raise(409, "git_already_repository", "当前目录已经是 Git 仓库")
    try:
        remote_name = normalize_git_remote_name(name)
        remote_url = normalize_git_remote_url(url)
    except GitRemoteInputError as exc:
        _git_remote_input_error(exc)

    try:
        _run_git(
            working_dir,
            ["clone", "--origin", remote_name, remote_url, "."],
            env=_build_git_remote_env(working_dir, auth_config),
            remote=True,
        )
    except GitCommandError as exc:
        _raise(400, "git_clone_failed", _git_network_error_message(exc, auth_config))

    repo_root = _resolve_repo_root(working_dir)
    if not repo_root:
        _raise(400, "git_clone_failed", "Git 克隆未在当前工作区创建仓库")
    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def add_git_remote(manager: MultiBotManager, alias: str, user_id: int, name: Any, url: Any) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    try:
        remote_name = normalize_git_remote_name(name)
        remote_url = normalize_git_remote_url(url)
    except GitRemoteInputError as exc:
        _git_remote_input_error(exc)
    if remote_name in _list_git_remote_names(repo_root):
        _raise(409, "git_remote_exists", f"远端 {remote_name} 已存在")
    try:
        _run_git(repo_root, ["remote", "add", "--", remote_name, remote_url])
    except GitCommandError as exc:
        _raise(400, "git_remote_add_failed", redact_git_secret_text(exc))
    _invalidate_git_status_cache(repo_root)
    return _build_git_remotes_payload(working_dir, repo_root)


def update_git_remote_url(manager: MultiBotManager, alias: str, user_id: int, name: Any, url: Any) -> dict[str, Any]:
    """Point both fetch and push of an existing remote at one URL."""
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    remote_name = _require_existing_git_remote(repo_root, name)
    try:
        remote_url = normalize_git_remote_url(url)
    except GitRemoteInputError as exc:
        _git_remote_input_error(exc)
    try:
        _run_git(repo_root, ["remote", "set-url", "--", remote_name, remote_url])
        # A leftover pushurl would silently keep pushing to the old target.
        _run_git(repo_root, ["config", "--unset-all", f"remote.{remote_name}.pushurl"], check=False)
    except GitCommandError as exc:
        _raise(400, "git_remote_update_failed", redact_git_secret_text(exc))
    _invalidate_git_status_cache(repo_root)
    return _build_git_remotes_payload(working_dir, repo_root)


def remove_git_remote(manager: MultiBotManager, alias: str, user_id: int, name: Any) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    remote_name = _require_existing_git_remote(repo_root, name)
    try:
        _run_git(repo_root, ["remote", "remove", "--", remote_name])
    except GitCommandError as exc:
        _raise(400, "git_remote_remove_failed", redact_git_secret_text(exc))
    _invalidate_git_status_cache(repo_root)
    return _build_git_remotes_payload(working_dir, repo_root)


def publish_git_branch(
    manager: MultiBotManager,
    alias: str,
    user_id: int,
    remote: Any,
    *,
    auth_config: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    """Push the current branch to a remote and make it the upstream."""
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    remote_name = _require_existing_git_remote(repo_root, remote)
    branch, _upstream = _current_git_branch_and_upstream(repo_root)
    if not branch:
        _raise(409, "git_detached_head", "当前不在分支上，无法发布")
    if not _repo_has_head_commit(repo_root):
        _raise(409, "git_no_commits", "当前分支还没有提交，请先提交后再发布")
    refspec = f"refs/heads/{branch}:refs/heads/{branch}"
    try:
        _run_git(
            repo_root,
            ["push", "--set-upstream", "--", remote_name, refspec],
            env=_build_git_remote_env(repo_root, auth_config),
            remote=True,
        )
    except GitCommandError as exc:
        _raise(400, "git_publish_failed", _git_network_error_message(exc, auth_config))
    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def stash_git_changes(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    return _run_git_action(
        manager,
        alias,
        user_id,
        [
            "stash",
            "push",
            "-u",
            "-m",
            f"Web Bot stash {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        ],
        error_code="git_stash_failed",
        error_message="暂存工作区失败",
    )


def list_git_stashes(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    _, repo_root = _require_repo_root(manager, alias, user_id)
    try:
        result = _run_git(
            repo_root,
            ["stash", "list", "--format=%gd%x1f%H%x1f%ci%x1f%gs"],
        )
    except GitCommandError as exc:
        _raise(400, "git_stash_list_failed", str(exc))
    return {"items": _parse_stash_lines((result.stdout or "").splitlines())}


def apply_git_stash(manager: MultiBotManager, alias: str, user_id: int, ref: str) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    stash_ref = _normalize_stash_ref(ref)
    try:
        _run_git(repo_root, ["stash", "apply", stash_ref])
    except GitCommandError as exc:
        _raise(400, "git_stash_apply_failed", str(exc))
    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def drop_git_stash(manager: MultiBotManager, alias: str, user_id: int, ref: str) -> dict[str, Any]:
    working_dir, repo_root = _require_repo_root(manager, alias, user_id)
    stash_ref = _normalize_stash_ref(ref)
    try:
        _run_git(repo_root, ["stash", "drop", stash_ref])
    except GitCommandError as exc:
        _raise(400, "git_stash_drop_failed", str(exc))
    _invalidate_git_status_cache(repo_root)
    return _build_git_overview(working_dir, repo_root)


def pop_git_stash(manager: MultiBotManager, alias: str, user_id: int) -> dict[str, Any]:
    return _run_git_action(
        manager,
        alias,
        user_id,
        ["stash", "pop"],
        error_code="git_stash_pop_failed",
        error_message="恢复暂存失败",
    )
