"""SSH round trips of the remote Git page, counted against fake paramiko objects.

Each exec costs about three round trips (channel open, exec acknowledgement,
output and exit status); each SFTP request used to validate the working
directory costs one. Before reuse, every Git command validated the root with
four SFTP requests and every view started with `git --version`, all in series.
"""
from __future__ import annotations

import base64
import re
import shlex
import stat
import threading
import time

import pytest

from bot.remote_workspace import git_service as remote_git
from bot.remote_workspace import transport as remote
from tests.test_remote_git_service import Connection as GitResponder
from tests.test_remote_workspace_transport import ROOT, Channel, connected, error_code, ssh  # noqa: F401

WINDOWS_ROOT = "/C:/work/project"


@pytest.fixture(autouse=True)
def short_command_timeouts(monkeypatch):
    # A test bug that leaves a fake command running then fails in seconds.
    monkeypatch.setattr(remote_git, "READ_TIMEOUT", 5)
    monkeypatch.setattr(remote_git, "MUTATION_TIMEOUT", 6)


class Probe:
    """Counts SSH work and optionally simulates one network round trip per request."""

    def __init__(self, ssh, responder, *, latency=0.0, git_root=ROOT):
        self.ssh = ssh
        self.responder = responder
        self.latency = latency
        self.git_root = git_root
        self.lock = threading.Lock()
        self.local = threading.local()
        self.sftp_requests = 0
        self.channels = 0
        self.commands: list[list[str]] = []
        self.intervals: list[tuple[float, float]] = []
        self.active = 0
        self.max_active = 0

    def attach(self, client):
        client.transport.open_session.side_effect = self._open
        sftp = client.sftp
        for name in ("normalize", "lstat", "stat"):
            setattr(sftp, name, self._counted(getattr(type(sftp), name).__get__(sftp)))
        return self

    def _wait(self):
        if self.latency:
            time.sleep(self.latency)

    def _counted(self, method):
        def request(*args, **kwargs):
            depth = getattr(self.local, "depth", 0)
            if not depth:  # the in-memory SFTP calls itself; count wire requests only
                with self.lock:
                    self.sftp_requests += 1
                self._wait()
            self.local.depth = depth + 1
            try:
                return method(*args, **kwargs)
            finally:
                self.local.depth = depth
        return request

    def _open(self, **_kwargs):
        with self.lock:
            self.channels += 1
        self._wait()
        return GitChannel(self)


class GitChannel(Channel):
    def __init__(self, probe):
        super().__init__(running=True)
        self.probe = probe
        self.exit_code = 0
        self.started_at = 0.0

    def exec_command(self, command):
        super().exec_command(command)
        self.started_at = time.monotonic()
        with self.probe.lock:
            self.probe.active += 1
            self.probe.max_active = max(self.probe.max_active, self.probe.active)
        self.probe._wait()

    def shutdown_write(self):
        command = self.commands[0]
        if command.startswith("powershell.exe "):
            script = self.sent.decode("utf-8")
            encoded = re.search(r"\$gitStart\.Arguments = \(\[Text\.Encoding\]::UTF8\.GetString\("
                                r"\[Convert\]::FromBase64String\('([^']*)'\)\)\)", script)[1]
            args = shlex.split(base64.b64decode(encoded).decode("utf-8"))
            git_command = shlex.join(["git", *args])
        else:
            git_command = shlex.split(command)[-1]
        args = shlex.split(git_command)
        self.probe.commands.append(args[args.index("git") + 1 + len(remote_git._GIT_OPTIONS):])
        outcome = self.probe.responder.execute(
            git_command, self.probe.git_root, timeout=remote_git.READ_TIMEOUT,
            max_output=remote_git.MAX_COMMAND_OUTPUT, reuse_validated_root=True,
        )
        self.probe._wait()
        self.stdout.extend(outcome["stdout"].encode())
        self.stderr.extend(outcome["stderr"].encode())
        self.exit_code = outcome["returncode"]
        with self.probe.lock:
            self.probe.active -= 1
            self.probe.intervals.append((self.started_at, time.monotonic()))
        self.running = False

    def recv_exit_status(self):
        return -1 if self.closed and self.running else self.exit_code


def waves(intervals):
    """Number of groups of commands that had to wait for the previous group."""
    count, frontier = 0, float("-inf")
    for start, end in sorted(intervals):
        if start >= frontier:
            count += 1
            frontier = end
        else:
            frontier = max(frontier, end)
    return count


def view(service, name):
    return service.diff("file.txt") if name == "diff" else getattr(service, name)()


# exec channels and SFTP validation requests per view.
# Before: overview 7 + 28, tree_status 3 + 12, diff 5 + 20, graph 5 + 20, every time.
WARM = {"overview": 6, "tree_status": 2, "diff": 4, "graph": 4}


@pytest.mark.parametrize("name", list(WARM))
def test_views_validate_the_root_once_per_session_and_probe_git_once(ssh, name):
    _, connection = connected(ssh)
    first = Probe(ssh, GitResponder()).attach(ssh.clients[0])
    view(remote_git.RemoteGitService(connection, ROOT), name)
    assert (first.channels, first.sftp_requests) == (WARM[name] + 1, 4)
    assert first.commands[0] == ["--version"]

    second = Probe(ssh, GitResponder()).attach(ssh.clients[0])
    view(remote_git.RemoteGitService(connection, ROOT), name)
    assert (second.channels, second.sftp_requests) == (WARM[name], 0)
    assert ["--version"] not in second.commands


@pytest.mark.parametrize("name, expected_waves, expected_parallel", [
    ("overview", 3, 3),  # rev-parse | status + ls-files | numstat x2 + log
    ("tree_status", 2, 1),  # rev-parse | status
    ("diff", 3, 2),  # rev-parse | status + ls-files | diff
    ("graph", 2, 3),  # rev-parse | log + for-each-ref + rev-parse --verify
])
def test_independent_reads_share_round_trips(ssh, name, expected_waves, expected_parallel):
    _, connection = connected(ssh)
    Probe(ssh, GitResponder()).attach(ssh.clients[0])
    view(remote_git.RemoteGitService(connection, ROOT), name)  # warm the session caches
    probe = Probe(ssh, GitResponder(), latency=0.05).attach(ssh.clients[0])
    view(remote_git.RemoteGitService(connection, ROOT), name)
    assert probe.channels == WARM[name]
    assert waves(probe.intervals) == expected_waves
    assert probe.max_active == expected_parallel <= remote_git.MAX_PARALLEL_READS


def test_reads_never_exceed_the_channel_budget(ssh, monkeypatch):
    _, connection = connected(ssh)
    monkeypatch.setattr(remote_git, "MAX_PARALLEL_READS", 2)
    probe = Probe(ssh, GitResponder(), latency=0.05).attach(ssh.clients[0])
    remote_git.RemoteGitService(connection, ROOT).graph()
    assert probe.max_active == 2 and len(probe.commands) == 5


def test_reconnect_and_close_discard_session_caches(ssh):
    _, connection = connected(ssh)
    Probe(ssh, GitResponder()).attach(ssh.clients[0])
    remote_git.RemoteGitService(connection, ROOT).overview()
    generation = connection.session_generation

    ssh.clients[0].transport.is_active.return_value = False
    probe = Probe(ssh, GitResponder())
    ssh.on_connect = lambda _kwargs: probe.attach(ssh.clients[-1])
    remote_git.RemoteGitService(connection, ROOT).overview()
    assert len(ssh.clients) == 2 and connection.session_generation != generation
    assert probe.commands[0] == ["--version"] and probe.sftp_requests == 4

    connection.close()
    with error_code("remote_connection_closed"):
        remote_git.RemoteGitService(connection, ROOT).tree_status()


def test_root_reuse_expires_and_a_retargeted_root_is_rejected(ssh, monkeypatch):
    _, connection = connected(ssh)
    monkeypatch.setattr(remote, "EXEC_ROOT_REUSE_SECONDS", 0.0)
    probe = Probe(ssh, GitResponder()).attach(ssh.clients[0])
    for _ in range(2):
        remote_git.RemoteGitService(connection, ROOT).tree_status()
    assert probe.channels == 5 and probe.sftp_requests == 4 * probe.channels

    ssh.nodes[ROOT] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside"}
    with error_code("forbidden_path"):
        remote_git.RemoteGitService(connection, ROOT).tree_status()


def test_mutations_and_other_exec_callers_validate_every_time(ssh):
    _, connection = connected(ssh)
    service = remote_git.RemoteGitService(connection, ROOT)
    Probe(ssh, GitResponder()).attach(ssh.clients[0])
    service.tree_status()
    probe = Probe(ssh, GitResponder()).attach(ssh.clients[0])
    service.stage(["file.txt"])
    # rev-parse, status and ls-files reuse the root; only `add` validates it again.
    assert probe.commands.index(["add", "--", "file.txt"]) == 3
    assert probe.sftp_requests == 4

    probe = Probe(ssh, GitResponder()).attach(ssh.clients[0])
    ssh.clients[0].transport.open_session.side_effect = lambda **_kwargs: Channel()
    connection.execute("pwd", ROOT)
    assert probe.sftp_requests == 4


def test_missing_git_is_not_cached(ssh):
    _, connection = connected(ssh)
    responder = GitResponder()
    responder.overrides["--version"] = {"stdout": "", "stderr": "git: not found", "returncode": 127,
                                        "output_truncated": False}
    probe = Probe(ssh, responder).attach(ssh.clients[0])
    with error_code("remote_git_not_found"):
        remote_git.RemoteGitService(connection, ROOT).overview()
    responder.overrides.clear()
    remote_git.RemoteGitService(connection, ROOT).overview()
    assert [args for args in probe.commands if args == ["--version"]] == [["--version"], ["--version"]]


def test_windows_git_reads_skip_repeated_powershell_root_checks(ssh, monkeypatch):
    ssh.nodes.update({path: {"mode": stat.S_IFDIR | 0o755} for path in ("/C:", "/C:/work", WINDOWS_ROOT)})
    checks = []
    monkeypatch.setattr(remote.RemoteConnection, "_windows_files",
                        lambda _connection, paths, **kwargs: checks.append(kwargs.get("action", "check")))
    config, connection = connected(ssh, root=r"C:\work\project", platform="windows")
    checks.clear()

    first = Probe(ssh, GitResponder(), git_root="C:/work/project").attach(ssh.clients[0])
    overview = remote_git.RemoteGitService(connection, config["root"]).overview()
    assert overview["repo_path"] == WINDOWS_ROOT and overview["changed_files"][0]["path"] == "file.txt"
    assert (first.channels, len(checks)) == (WARM["overview"] + 1, 1)

    second = Probe(ssh, GitResponder(), git_root="C:/work/project").attach(ssh.clients[0])
    remote_git.RemoteGitService(connection, config["root"]).overview()
    assert (second.channels, len(checks)) == (WARM["overview"], 1)
    assert second.commands[0] == ["rev-parse", "--show-toplevel"]
