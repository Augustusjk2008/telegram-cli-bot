"""Linux limits per agent, so that a runaway command stops itself instead of Orbit.

They need a systemd service with ``Delegate=cpu memory pids`` and ``DelegateSubgroup=host``. Orbit then runs in
``<service>/host`` and every agent and Web terminal gets its own cgroup below ``<service>/agents``. Without that
delegation nothing is limited.

The limits are shares of the service's own. All agents together stay below them, which leaves Orbit a reserve.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import sys
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

_CGROUP_MOUNT = Path("/sys/fs/cgroup")
_HOST_GROUP = "host"
_AGENTS_GROUP = "agents"
_CONTROLLERS = {"cpu", "memory", "pids"}

_ALL_AGENTS_SHARE = 7 / 8
_AGENT_MEMORY_SHARE = 2 / 3
_AGENT_PROCESS_SHARE = 1 / 2

# Removing finished groups must not meet a group that another thread has created but not filled yet.
_lock = threading.Lock()


class AgentCgroup:
    """The cgroup of one agent's process tree."""

    def __init__(self, path: Path, memory_max: int, process_max: int | None) -> None:
        self._path = path
        self._memory_max = memory_max
        self._process_max = process_max

    def close(self, *, leader_killed: bool) -> str:
        """Give the group back; returns what the agent ran into, or an empty string."""
        memory_kills = _event_count(self._path / "memory.events", "oom_kill") + _oomd_kills(self._path)
        refused_forks = _event_count(self._path / "pids.events", "max")
        notices = []
        if memory_kills:
            notices.append(
                f"内存不足：系统结束了该智能体的 {memory_kills} 个进程"
                f"（单个智能体最多使用 {self._memory_max / 2**30:.1f} GB）。"
            )
        if refused_forks:
            limit = f"（单个智能体最多 {self._process_max} 个）" if self._process_max is not None else ""
            notices.append(f"进程过多：系统拒绝了该智能体启动更多进程{limit}。")
        if refused_forks or (memory_kills and leader_killed):
            # The runaway command can outlive the CLI that started it. Other background processes are left alone.
            with contextlib.suppress(OSError):
                (self._path / "cgroup.kill").write_text("1")
        _remove_group(self._path)
        if notices:
            logger.warning("智能体 %s 触及资源上限：%s", self._path.name, "".join(notices))
        return "".join(notices)


def limit_process_tree(process_id: int, label: str) -> AgentCgroup | None:
    """Give a process that has just started a limited cgroup; None when the host cannot."""
    host = _delegated_host_group()
    if host is None:
        return None
    service = host.parent
    agents = service / _AGENTS_GROUP
    group = agents / f"{re.sub(r'[^A-Za-z0-9_.-]+', '_', label)[:80]}.{process_id}"
    with _lock:
        try:
            memory, processes = _service_limits(service)
            _enable_controllers(service)
            agents.mkdir(exist_ok=True)
            _set_limits(agents, _share(memory, _ALL_AGENTS_SHARE), _share(processes, _ALL_AGENTS_SHARE))
            _enable_controllers(agents)
            # systemd-oomd ends whole groups: losing one agent beats losing Orbit and all of them.
            with contextlib.suppress(OSError):
                os.setxattr(host, "user.oomd_avoid", b"1")
            for finished in agents.iterdir():
                if finished.is_dir():
                    _remove_group(finished)
            group.mkdir()
            memory_max = _share(memory, _AGENT_MEMORY_SHARE)
            process_max = _share(processes, _AGENT_PROCESS_SHARE)
            _set_limits(group, memory_max, process_max)
            _move_tree(process_id, host, group)
        except ProcessLookupError:
            _remove_group(group)  # The process has already ended.
            return None
        except (OSError, ValueError) as exc:
            _remove_group(group)
            logger.warning("无法为 %s 设置资源上限: %s", group.name, exc)
            return None
    return AgentCgroup(group, memory_max, process_max)


def _delegated_host_group() -> Path | None:
    if sys.platform != "linux":
        return None
    try:
        lines = Path("/proc/self/cgroup").read_text().splitlines()
    except OSError:
        return None
    own = next((line[3:] for line in lines if line.startswith("0::")), "")
    group = _CGROUP_MOUNT / own.lstrip("/")
    return group if group.name == _HOST_GROUP and group.parent.name.endswith(".service") else None


def _service_limits(service: Path) -> tuple[int, int | None]:
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    configured = (service / "memory.max").read_text().strip()
    if configured != "max":
        memory = min(memory, int(configured))
    processes = (service / "pids.max").read_text().strip()
    return memory, None if processes == "max" else int(processes)


def _share(limit: int | None, share: float) -> int | None:
    return None if limit is None else int(limit * share)


def _set_limits(group: Path, memory: int, processes: int | None) -> None:
    (group / "memory.max").write_text(str(memory))
    (group / "pids.max").write_text("max" if processes is None else str(processes))


def _enable_controllers(group: Path) -> None:
    available = _CONTROLLERS.intersection((group / "cgroup.controllers").read_text().split())
    (group / "cgroup.subtree_control").write_text(" ".join(f"+{name}" for name in sorted(available)))


def _move_tree(process_id: int, host: Path, group: Path) -> None:
    _move_process(process_id, group)
    # The kernel can take 15 ms for a move. Children started until then were born in the host's group.
    moved = {process_id}
    for _ in range(10):
        strays = [pid for pid in _group_processes(host) if moved.intersection(_parent_and_session(pid))]
        if not strays:
            return
        for pid in strays:
            with contextlib.suppress(ProcessLookupError):
                _move_process(pid, group)
        moved.update(strays)


def _move_process(pid: int, group: Path) -> None:
    (group / "cgroup.procs").write_text(str(pid))


def _group_processes(group: Path) -> list[int]:
    return [int(pid) for pid in (group / "cgroup.procs").read_text().split()]


def _parent_and_session(pid: int) -> tuple[int, ...]:
    try:
        # The command name in parentheses may itself contain spaces and parentheses.
        _state, parent, _group, session, *_ = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
    except (OSError, ValueError):
        return ()
    return int(parent), int(session)


def _remove_group(group: Path) -> None:
    # Fails while processes remain; the next launch tries again.
    with contextlib.suppress(OSError):
        group.rmdir()


def _event_count(path: Path, name: str) -> int:
    with contextlib.suppress(OSError, ValueError):
        for line in path.read_text().splitlines():
            key, _, value = line.partition(" ")
            if key == name:
                return int(value)
    return 0


def _oomd_kills(group: Path) -> int:
    with contextlib.suppress(OSError, ValueError):
        return int(os.getxattr(group, "user.oomd_kill"))
    return 0
