"""Cross-platform process group helpers."""

import asyncio
import contextlib
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from typing import Any

from bot.platform.agent_cgroups import AgentCgroup, limit_process_tree


_POPEN_TYPE = subprocess.Popen


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
    _CREATE_SUSPENDED = 0x00000004
    _CREATE_BREAKAWAY_FROM_JOB = 0x01000000

    class _JobObjectBasicLimitInformation(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class _JobObjectExtendedLimitInformation(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JobObjectBasicLimitInformation),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateJobObject.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
else:
    _kernel32 = None
    _CREATE_SUSPENDED = 0
    _CREATE_BREAKAWAY_FROM_JOB = 0


class ProcessTreeJob:
    """Windows Job Object handle used to contain subprocess descendants."""

    def __init__(self, handle: Any) -> None:
        self._handle = handle

    def terminate(self) -> None:
        handle = self._handle
        if handle is None or _kernel32 is None:
            return
        _kernel32.TerminateJobObject(handle, 1)

    def close(self) -> None:
        handle = self._handle
        if handle is None or _kernel32 is None:
            return
        self._handle = None
        _kernel32.CloseHandle(handle)


class ProcessTreeHandle:
    """Best-effort ownership handle for a spawned process tree."""

    def __init__(
        self,
        process: Any,
        process_job: ProcessTreeJob | None,
        terminate_fallback: Callable[[Any], None] | None = None,
        process_group_id: int | None = None,
        cgroup: AgentCgroup | None = None,
    ) -> None:
        self._process = process
        self._process_job = process_job
        self._terminate_fallback = terminate_fallback
        self._process_group_id = process_group_id
        self._cgroup = cgroup
        # Set by close(): the resource limit the tree ran into, for the user.
        self.limit_notice = ""
        self._lock = threading.Lock()
        self._terminated = False
        self._closed = False

    def terminate(self) -> None:
        with self._lock:
            if self._closed or self._terminated:
                return
            if self._process_job is not None:
                self._process_job.terminate()
            elif self._process_group_id is not None:
                _terminate_posix_process_group_sync(self._process_group_id)
            else:
                terminate = self._terminate_fallback or terminate_process_tree_sync
                terminate(self._process)
            self._terminated = True

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._process_job is not None:
                self._process_job.close()
            if self._cgroup is not None:
                self.limit_notice = self._cgroup.close(leader_killed=self._process.poll() == -signal.SIGKILL)

    @property
    def is_contained(self) -> bool:
        return self._process_job is not None or self._process_group_id is not None


def _terminate_posix_process_group_sync(process_group_id: int) -> None:
    try:
        os.killpg(process_group_id, signal.SIGTERM)
    except ProcessLookupError:
        return
    except Exception:
        return

    time.sleep(0.2)
    try:
        os.killpg(process_group_id, 0)
    except ProcessLookupError:
        return
    except Exception:
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process_group_id, getattr(signal, "SIGKILL", signal.SIGTERM))


def attach_process_tree_job(process: subprocess.Popen) -> ProcessTreeJob | None:
    """Attach a Windows process to a kill-on-close Job Object when possible."""

    if os.name != "nt" or _kernel32 is None:
        return None
    process_handle = getattr(process, "_handle", None)
    if process_handle is None:
        return None
    try:
        process_handle_value = int(process_handle)
    except (TypeError, ValueError):
        return None
    job_handle = _kernel32.CreateJobObjectW(None, None)
    if not job_handle:
        return None
    info = _JobObjectExtendedLimitInformation()
    info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not _kernel32.SetInformationJobObject(
        job_handle,
        _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
        ctypes.byref(info),
        ctypes.sizeof(info),
    ):
        _kernel32.CloseHandle(job_handle)
        return None
    if not _kernel32.AssignProcessToJobObject(job_handle, wintypes.HANDLE(process_handle_value)):
        _kernel32.CloseHandle(job_handle)
        return None
    return ProcessTreeJob(job_handle)


def attach_process_tree(
    process: Any,
    *,
    terminate_fallback: Callable[[Any], None] | None = None,
    use_job: bool = True,
    agent_label: str = "",
) -> ProcessTreeHandle:
    """Own a spawned process tree; an ``agent_label`` also gives it an agent's limits where the host supports them."""

    process_group_id = None
    if os.name != "nt" and isinstance(process, _POPEN_TYPE):
        process_pid = getattr(process, "pid", None)
        try:
            process_group_id = int(process_pid) if process_pid else None
        except (TypeError, ValueError):
            process_group_id = None
    return ProcessTreeHandle(
        process,
        attach_process_tree_job(process) if use_job else None,
        terminate_fallback=terminate_fallback,
        process_group_id=process_group_id,
        cgroup=limit_process_tree(process_group_id, agent_label) if agent_label and process_group_id else None,
    )


def build_subprocess_group_kwargs() -> dict:
    if os.name == "nt":
        return {}
    return {"start_new_session": True}


def build_chat_cli_process_kwargs(
    *,
    suspended: bool = False,
    breakaway_from_job: bool = False,
) -> dict:
    if os.name != "nt":
        return {"start_new_session": True}

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
        subprocess,
        "CREATE_NEW_PROCESS_GROUP",
        0,
    )
    if suspended:
        creationflags |= _CREATE_SUSPENDED
    if breakaway_from_job:
        creationflags |= _CREATE_BREAKAWAY_FROM_JOB
    if not creationflags:
        return {}
    return {"creationflags": creationflags}


def resume_suspended_process(process: Any, process_tree: ProcessTreeHandle) -> None:
    if os.name != "nt" or getattr(process, "_handle", None) is None:
        return
    if not process_tree.is_contained:
        raise RuntimeError("无法将 CLI 进程绑定到 Windows Job Object")
    import psutil

    psutil.Process(int(process.pid)).resume()


def build_hidden_process_kwargs() -> dict:
    if os.name != "nt":
        return {}

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if not creationflags:
        return {}
    return {"creationflags": creationflags}


def terminate_process_tree_sync(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return

    process_pid = getattr(process, "pid", None)
    if os.name == "nt" and process_pid:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process_pid)],
                capture_output=True,
                timeout=5,
                check=False,
            )
            process.wait(timeout=2)
            return
        except Exception:
            pass

    if os.name != "nt" and process_pid:
        try:
            os.killpg(process_pid, signal.SIGTERM)
            process.wait(timeout=3)
            return
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process_pid, signal.SIGKILL)
                process.wait(timeout=2)
                return
            except ProcessLookupError:
                return
            except Exception:
                pass
        except Exception:
            pass

    process.terminate()
    try:
        process.wait(timeout=3)
        return
    except subprocess.TimeoutExpired:
        pass

    process.kill()
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


async def _wait_async_process(process: object, timeout: float) -> None:
    wait = getattr(process, "wait", None)
    if not callable(wait):
        return
    result = wait()
    if hasattr(result, "__await__"):
        await asyncio.wait_for(result, timeout=timeout)


async def terminate_async_process_tree(process: asyncio.subprocess.Process) -> None:
    if getattr(process, "returncode", None) is not None:
        return

    process_pid = getattr(process, "pid", None)
    if os.name == "nt" and process_pid:
        try:
            taskkill = await asyncio.create_subprocess_exec(
                "taskkill",
                "/F",
                "/T",
                "/PID",
                str(process_pid),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            with contextlib.suppress(Exception, asyncio.TimeoutError):
                await asyncio.wait_for(taskkill.wait(), timeout=5)
            with contextlib.suppress(Exception, asyncio.TimeoutError):
                await _wait_async_process(process, 2)
            if getattr(process, "returncode", None) is not None:
                return
        except Exception:
            pass

    if os.name != "nt" and process_pid:
        try:
            os.killpg(process_pid, signal.SIGTERM)
            with contextlib.suppress(asyncio.TimeoutError):
                await _wait_async_process(process, 3)
            if getattr(process, "returncode", None) is not None:
                return
            os.killpg(process_pid, signal.SIGKILL)
            with contextlib.suppress(asyncio.TimeoutError):
                await _wait_async_process(process, 2)
            return
        except ProcessLookupError:
            return
        except Exception:
            pass

    terminate = getattr(process, "terminate", None)
    if callable(terminate):
        with contextlib.suppress(Exception):
            terminate()
        with contextlib.suppress(Exception, asyncio.TimeoutError):
            await _wait_async_process(process, 3)
        if getattr(process, "returncode", None) is not None:
            return

    kill = getattr(process, "kill", None)
    if callable(kill):
        with contextlib.suppress(Exception):
            kill()
        with contextlib.suppress(Exception, asyncio.TimeoutError):
            await _wait_async_process(process, 2)
