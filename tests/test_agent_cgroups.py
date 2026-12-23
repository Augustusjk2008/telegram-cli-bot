"""Per-agent limits, checked against the kernel inside a throwaway systemd user service."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DELEGATION = ["-p", "Delegate=cpu memory pids", "-p", "DelegateSubgroup=host"]

# Takes Orbit's place in the service's "host" group.
HOST_SCRIPT = """
import json, subprocess, sys, time
from bot.platform import agent_cgroups, processes

service = agent_cgroups._delegated_host_group().parent
# Like a real CLI, these agents take a moment before they start commands, each in a session of its own.
python = [sys.executable, "-I", "-c"]
spawn = (
    "import subprocess, sys, time; time.sleep(0.1); "
    "start = lambda *cmd: subprocess.Popen(cmd, start_new_session=True, stdout=-3); "
)


def agent(name, *command):
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        **processes.build_chat_cli_process_kwargs(),
    )
    return process, processes.attach_process_tree(process, agent_label=name)


def finish(process, tree):
    output, _ = process.communicate(timeout=20)
    tree.terminate()
    tree.close()
    time.sleep(0.3)
    group = tree._cgroup._path
    left = len((group / "cgroup.procs").read_text().split()) if group.exists() else 0
    return {"exit": process.returncode, "output": output.split(), "notice": tree.limit_notice, "left": left}


calm, calm_tree = agent("calm.main", "sleep", "60")
group = service / "agents" / f"calm.main.{calm.pid}"
result = {
    "limits": [int((path / name).read_text()) for path in (group, group.parent) for name in ("memory.max", "pids.max")],
    # Starts its command before the kernel has moved it.
    "early": finish(*agent("early.main", "sh", "-c", "setsid sleep 60 >&2 & exec sleep 0.2")),
    "forks": finish(*agent("forks.main", *python, spawn + "[start('sleep', '60') for _ in range(200)]")),
    "child": finish(*agent("child.main", *python, spawn + "print(start(sys.executable, '-I', '-c', 'bytearray(280 << 20)').wait())")),
    "leader": finish(*agent("leader.main", *python, spawn + "start('sleep', '60'); bytearray(280 << 20)")),
    "server": finish(*agent("server.main", *python, spawn + "start('sleep', '60'); print('started')")),
    "calm": calm.poll(),
}
print(json.dumps(result))
"""


def _run_in_service(*command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["systemd-run", "--user", "--quiet", "--pipe", "--wait", "--collect", *DELEGATION, *command],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_runaway_agent_reaches_its_own_limits_and_nobody_elses() -> None:
    if sys.platform != "linux" or shutil.which("systemd-run") is None or _run_in_service("true").returncode:
        pytest.skip("needs a systemd user manager with delegated subgroups (systemd 254)")

    completed = _run_in_service(
        *("-p", "TasksMax=80", "-p", "MemoryMax=300M", "-p", "MemorySwapMax=0"),
        *("-E", f"PYTHONPATH={REPO_ROOT}", "-E", "PYTHONDONTWRITEBYTECODE=1"),
        *(sys.executable, "-c", HOST_SCRIPT),
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)

    mib = 1 << 20
    assert [round(value / mib) if value > mib else value for value in result["limits"]] == [200, 40, 262, 70]
    assert result["early"]["left"] == 1
    # Refused forks: everything the agent started is gone, although it had left the CLI's session.
    assert "最多 40 个" in result["forks"]["notice"] and result["forks"]["left"] == 0
    # The kernel ends the oversized command only; the agent sees that and carries on.
    assert result["child"]["output"] == ["-9"] and result["child"]["exit"] == 0
    assert "内存不足" in result["child"]["notice"]
    # The CLI itself was killed, so nothing it started may run on without it.
    assert result["leader"]["exit"] == -9 and result["leader"]["left"] == 0
    # Within its limits an agent may leave a background process, as on other hosts.
    assert result["server"] == {"exit": 0, "output": ["started"], "notice": "", "left": 1}
    assert result["calm"] is None
