from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import errno
import hashlib
import io
import posixpath
import shlex
import stat
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import paramiko
import pytest

from bot.remote_workspace import transport as remote


ROOT = "/home/dev/project"
KEY = Mock(asbytes=Mock(return_value=b"server-public-key"), get_name=Mock(return_value="ssh-ed25519"))
FINGERPRINT = remote._fingerprint(KEY)


def attrs(node, filename=None):
    return SimpleNamespace(st_mode=node["mode"], st_size=len(node.get("data", b"")),
                           st_mtime=node.get("mtime", 100), filename=filename)


class MemoryFile(io.BytesIO):
    def __init__(self, node, reads):
        self.node = node
        self.reads = reads
        super().__init__(node.get("data", b""))

    def read(self, size=-1):
        result = super().read(size)
        self.reads.append((size, len(result)))
        return result

    def write(self, value):
        result = super().write(value)
        self.node["data"] = self.getvalue()
        return result

    def stat(self):
        return attrs(self.node)

    def chmod(self, mode):
        self.node["mode"] = stat.S_IFREG | mode

    def utime(self, times):
        raise AssertionError("Transport must not synthesize remote mtimes")


class MemorySFTP:
    def __init__(self, nodes):
        self.nodes = nodes
        self.channel = Mock(closed=False)
        self.closed = False
        self.rename_calls = 0
        self.fail_after_rename = False
        self.atomic_supported = True
        self.stat_paths = []
        self.reads = []

    def get_channel(self):
        return self.channel

    def close(self):
        self.closed = self.channel.closed = True

    def normalize(self, path):
        if not path.startswith("/"):
            path = "/home/dev/" + path
        pending, parts = path.split("/"), []
        followed = 0
        while pending:
            part = pending.pop(0)
            if part in {"", "."}:
                continue
            if part == "..":
                parts = parts[:-1]
                continue
            parts.append(part)
            current = "/" + "/".join(parts)
            node = self.nodes.get(current)
            if node and "link" in node:
                followed += 1
                if followed > 40:
                    raise OSError(errno.ELOOP, "Symlink loop")
                parts.pop()
                if node["link"].startswith("/"):
                    parts = []
                pending = node["link"].split("/") + pending
        return "/" + "/".join(parts)

    def stat(self, path):
        self.stat_paths.append(path)
        node = self.nodes.get(self.normalize(path))
        if node is None:
            raise FileNotFoundError(errno.ENOENT, "Missing")
        return attrs(node)

    def lstat(self, path):
        path = posixpath.join(self.normalize(posixpath.dirname(path)), posixpath.basename(path))
        if posixpath.basename(path) in {".", "..", ""}:
            path = self.normalize(path)
        if path not in self.nodes:
            raise FileNotFoundError(errno.ENOENT, "Missing")
        return attrs(self.nodes[path])

    def listdir_iter(self, path, read_aheads=1):
        for name, node in list(self.nodes.items()):
            if name != path and posixpath.dirname(name) == path:
                yield attrs(node, posixpath.basename(name))

    def open(self, path, mode):
        path = self.normalize(path)
        if "x" in mode:
            if path in self.nodes:
                raise FileExistsError(errno.EEXIST, "Exists")
            self.nodes[path] = {"mode": stat.S_IFREG | 0o600, "data": b"", "mtime": 100}
        if path not in self.nodes:
            raise FileNotFoundError(errno.ENOENT, "Missing")
        return MemoryFile(self.nodes[path], self.reads)

    def rename(self, old, new):
        if new in self.nodes:
            raise FileExistsError(errno.EEXIST, "Exists")
        self._rename(old, new)

    def posix_rename(self, old, new):
        if not self.atomic_supported:
            raise OSError("Operation unsupported")
        self._rename(old, new)

    def _rename(self, old, new):
        self.rename_calls += 1
        for path in [path for path in self.nodes if path == old or path.startswith(old + "/")]:
            self.nodes[new + path[len(old):]] = self.nodes.pop(path)
        if self.fail_after_rename:
            raise EOFError("Response lost after mutation")

    def remove(self, path):
        if path not in self.nodes:
            raise FileNotFoundError(errno.ENOENT, "Missing")
        del self.nodes[path]

    def mkdir(self, path):
        if path in self.nodes:
            raise FileExistsError(errno.EEXIST, "Exists")
        self.nodes[path] = {"mode": stat.S_IFDIR | 0o755}


class Channel:
    def __init__(self, *, stdout=b"", stderr=b"", running=False):
        self.closed = False
        self.stdout, self.stderr = bytearray(stdout), bytearray(stderr)
        self.running = running
        self.commands = []
        self.sent = b""
        self.size = None
        self.started = threading.Event()

    def settimeout(self, timeout):
        self.timeout = timeout

    def exec_command(self, command):
        self.commands.append(command)
        self.started.set()

    def shutdown_write(self):
        pass

    def recv_ready(self):
        return bool(self.stdout)

    def recv_stderr_ready(self):
        return bool(self.stderr)

    def recv(self, count):
        result = bytes(self.stdout[:count])
        del self.stdout[:count]
        return result

    def recv_stderr(self, count):
        result = bytes(self.stderr[:count])
        del self.stderr[:count]
        return result

    def exit_status_ready(self):
        return self.closed or not self.running

    def recv_exit_status(self):
        return -1 if self.closed else 0

    def get_pty(self, **kwargs):
        self.size = kwargs

    def resize_pty(self, **kwargs):
        self.size = kwargs

    def sendall(self, data):
        self.sent += data

    def close(self):
        self.closed = True


@pytest.fixture
def ssh(monkeypatch):
    nodes = {p: {"mode": stat.S_IFDIR | 0o755} for p in ("/", "/home", "/home/dev", ROOT, "/outside", "/outside/deep")}
    nodes[ROOT + "/file.txt"] = {"mode": stat.S_IFREG | 0o640, "data": b"one\ntwo\n", "mtime": 100}
    nodes["/outside/secret"] = {"mode": stat.S_IFREG | 0o600, "data": b"secret", "mtime": 100}
    state = SimpleNamespace(nodes=nodes, clients=[], known=False, auth_error=None, next_channel=None, on_connect=None)

    class Client:
        def __init__(self):
            self.closed = False
            self.loaded = False
            self.auth_attempts = 0
            self.sftp = MemorySFTP(nodes)
            self.open_sftp = Mock(return_value=self.sftp)
            self.transport = Mock()
            self.transport.is_active.return_value = True
            self.transport.is_authenticated.return_value = True
            self.transport.get_remote_server_key.return_value = KEY
            self.transport.open_session.side_effect = lambda **kwargs: state.next_channel or Channel(running=True)
            state.clients.append(self)

        def load_system_host_keys(self, *args):
            self.loaded = True

        def set_missing_host_key_policy(self, policy):
            self.policy = policy

        def connect(self, **kwargs):
            self.kwargs = kwargs
            if not (self.loaded and state.known):
                self.policy.missing_host_key(self, kwargs["hostname"], KEY)
            self.auth_attempts += 1
            if state.on_connect:
                state.on_connect(kwargs)
            if state.auth_error:
                raise state.auth_error

        def get_transport(self):
            return self.transport

        def close(self):
            self.closed = True
            self.transport.is_active.return_value = False

    monkeypatch.setattr(remote.paramiko, "SSHClient", Client)
    state.service = remote.RemoteWorkspaceService()
    state.payload = {"host": "host.test", "username": "dev", "root": ROOT, "host_key_fingerprint": FINGERPRINT}
    yield state
    state.service.close_all()


def connected(ssh, **overrides):
    config = ssh.service.connect(7, {**ssh.payload, **overrides})
    return config, ssh.service.get(config)


@contextmanager
def error_code(code):
    with pytest.raises(remote.RemoteWorkspaceError) as error:
        yield error
    assert error.value.code == code


def test_unknown_host_requires_confirmation_before_authentication(ssh):
    with error_code("host_key_confirmation_required") as error:
        connected(ssh, host_key_fingerprint="", password="secret")
    assert error.value.status == 409
    assert error.value.data == {"host_key_fingerprint": FINGERPRINT}
    assert ssh.clients[0].auth_attempts == 0
    assert ssh.clients[0].closed
    assert not ssh.service._connections


def test_wrong_pin_rejected_before_authentication_even_with_known_host(ssh):
    ssh.known = True
    with error_code("host_key_mismatch"):
        connected(ssh, host_key_fingerprint="SHA256:" + "A" * 43)
    assert ssh.clients[0].auth_attempts == 0


def test_verified_known_host_accepted_and_pinned_for_reconnect(ssh):
    ssh.known = True
    config, connection = connected(ssh, host_key_fingerprint="", root="")
    assert config["root"] == "/home/dev"
    assert config["host_key_fingerprint"] == FINGERPRINT
    assert ssh.clients[0].loaded
    ssh.clients[0].transport.is_active.return_value = False
    connection.list_directory(root=config["root"])
    assert not ssh.clients[1].loaded
    assert ssh.clients[1].policy.expected == FINGERPRINT


def test_password_key_passphrase_are_memory_only_and_pool_is_reused(ssh):
    config, connection = connected(ssh, password="secret", passphrase="phrase", key_filename="C:/keys/id_ed25519")
    assert set(config) == {"connection_id", "host", "port", "username", "root", "host_key_fingerprint", "key_filename"}
    assert ssh.service.get(config) is connection
    assert ssh.clients[0].kwargs["password"] == "secret"
    assert ssh.clients[0].kwargs["passphrase"] == "phrase"
    assert ssh.clients[0].kwargs["key_filename"] == "C:/keys/id_ed25519"
    assert ssh.clients[0].kwargs["allow_agent"] and ssh.clients[0].kwargs["look_for_keys"]
    connection.list_directory(root=ROOT)
    connection.read_file("file.txt", ROOT)
    assert "." not in ssh.clients[0].sftp.stat_paths
    assert len(ssh.clients) == 1
    ssh.clients[0].open_sftp.assert_called_once()
    ssh.service.close_all()
    assert connection._password is connection._passphrase is None
    assert ssh.clients[0].closed and ssh.clients[0].sftp.closed
    with error_code("remote_connection_closed"):
        connection.list_directory(root=ROOT)


def test_connection_status_returns_while_a_directory_listing_is_pending(ssh, monkeypatch):
    config, connection = connected(ssh)
    entered, release = threading.Event(), threading.Event()
    listdir = ssh.clients[0].sftp.listdir_iter

    def slow_listdir(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return listdir(*args, **kwargs)

    monkeypatch.setattr(ssh.clients[0].sftp, "listdir_iter", slow_listdir)
    with ThreadPoolExecutor(max_workers=2) as pool:
        listing = pool.submit(connection.list_directory, root=ROOT)
        try:
            assert entered.wait(2)
            assert pool.submit(ssh.service.connection_status, config).result(timeout=1) == "connected"
        finally:
            release.set()
        assert listing.result(timeout=2)["working_dir"] == ROOT


def test_manual_disconnect_closes_pool_until_reauthentication(ssh):
    config, connection = connected(ssh, password="secret")
    assert ssh.service.connection_status(config) == "connected"
    connection.close()
    assert ssh.service.connection_status(config) == "disconnected"
    assert ssh.clients[0].closed and ssh.clients[0].sftp.closed
    assert connection._password is None
    with error_code("remote_connection_closed"):
        ssh.service.get(config).list_directory(root=ROOT)

    restored = ssh.service.connect(7, {**config, "password": "fresh"}, connection_id=config["connection_id"])
    assert restored == config
    assert ssh.service.connection_status(config) == "connected"
    assert ssh.service.get(config).list_directory(root=ROOT)["entries"]


def test_saved_password_restores_after_restart_and_explicit_login_can_forget_it(ssh):
    config, original = connected(ssh, password="secret", passphrase="memory-only", remember_password=True)
    assert ssh.service.credentials_status(config) == {"password_saved": True}
    assert "password" not in config and "remember_password" not in config
    ssh.service.close_all()
    assert original._password is original._passphrase is None

    restarted = remote.RemoteWorkspaceService()
    restored = restarted.get(config)
    restored.list_directory(root=ROOT)
    assert ssh.clients[-1].kwargs["password"] == "secret"
    assert ssh.clients[-1].kwargs["passphrase"] is None
    restored.close()
    with error_code("remote_connection_closed"):
        restarted.get(config).list_directory(root=ROOT)
    assert restarted.credentials_status(config) == {"password_saved": True}

    restarted.connect(8, {**config, "use_saved_password": True, "remember_password": False}, connection_id=config["connection_id"])
    assert ssh.clients[-1].kwargs["password"] == "secret"
    assert restarted.credentials_status(config) == {"password_saved": False}
    restarted.close_all()
    assert restarted.get(config)._password is None
    restarted.close_all()


def test_password_falls_back_to_keyboard_interactive_when_password_method_closes_transport(monkeypatch):
    clients = []

    class Transport:
        def __init__(self, active=True):
            self.active = active
            self.authenticated = False

        def is_active(self):
            return self.active

        def is_authenticated(self):
            return self.authenticated

        def set_keepalive(self, _seconds):
            pass

        def get_remote_server_key(self):
            return KEY

        def auth_interactive(self, _username, handler):
            replies = handler("", "", [("Password: ", False)])
            assert replies == ["secret"]
            self.authenticated = True

    class Client:
        def __init__(self):
            self.transport = Transport()
            self.policy = None
            clients.append(self)

        def set_missing_host_key_policy(self, policy):
            self.policy = policy

        def connect(self, **kwargs):
            if kwargs["password"] == "secret":
                self.transport.active = False
                raise paramiko.AuthenticationException("transport shut down")
            raise paramiko.AuthenticationException("keyboard-interactive required")

        def get_transport(self):
            return self.transport

        def close(self):
            self.transport.active = False

    monkeypatch.setattr(remote.paramiko, "SSHClient", Client)
    connection = remote.RemoteConnection({
        "host": "host.test", "port": 22, "username": "dev", "root": ROOT,
        "host_key_fingerprint": FINGERPRINT, "key_filename": "",
    }, password="secret")

    connection._connect()
    assert len(clients) == 2
    assert clients[0].transport.active is False
    assert clients[1].transport.authenticated is True
    connection.close()


def test_authorized_host_key_replacement_keeps_connection_id_and_roots(ssh, monkeypatch):
    config, existing = connected(ssh)
    new_fingerprint = "SHA256:" + "B" * 43
    monkeypatch.setattr(remote, "_fingerprint", lambda _key: new_fingerprint)

    replaced = ssh.service.connect(
        7,
        {**config, "host_key_fingerprint": new_fingerprint, "password": "fresh", "replace_host_key": True},
        connection_id=config["connection_id"],
    )

    assert replaced["connection_id"] == config["connection_id"]
    assert replaced["host_key_fingerprint"] == new_fingerprint
    assert ssh.service.get(replaced) is not existing
    assert existing._closed


@pytest.mark.parametrize("remember", [True, False])
def test_failed_login_preserves_saved_password_and_existing_connection(ssh, remember):
    config, existing = connected(ssh, password="original", remember_password=True)
    ssh.auth_error = paramiko.AuthenticationException("denied")
    with error_code("remote_auth_failed"):
        ssh.service.connect(7, {**config, "password": "replacement", "remember_password": remember}, connection_id=config["connection_id"])
    assert ssh.service._credentials.get(config) == "original"
    assert ssh.service.get(config) is existing and not existing._closed


@pytest.mark.parametrize("fingerprint,code", [
    ("", "host_key_confirmation_required"),
    ("SHA256:" + "B" * 43, "host_key_mismatch"),
])
def test_unverified_host_does_not_persist_password(ssh, fingerprint, code):
    with error_code(code):
        connected(ssh, password="secret", remember_password=True, host_key_fingerprint=fingerprint)
    assert not ssh.service._credentials.root.exists()


def test_saved_password_requires_authorized_connection_and_new_password_wins(ssh):
    config, _ = connected(ssh, password="original", remember_password=True)
    for owner in (7, 8):
        with error_code("remote_auth_required"):
            ssh.service.connect(owner, {**config, "use_saved_password": True})
    assert len(ssh.clients) == 1
    ssh.service.connect(8, {**config, "password": "fresh", "use_saved_password": True, "remember_password": True}, connection_id=config["connection_id"])
    assert ssh.clients[-1].kwargs["password"] == "fresh"
    assert ssh.service._credentials.get(config) == "fresh"
    ssh.service.close_all()
    with error_code("remote_auth_required"):
        ssh.service.connect(8, {**config, "username": "another", "use_saved_password": True}, connection_id=config["connection_id"])
    assert len(ssh.clients) == 2
    assert ssh.service.credentials_status(config) == {"password_saved": True}


@pytest.mark.parametrize("field", ["remember_password", "use_saved_password"])
@pytest.mark.parametrize("value", ["false", 0, None])
def test_password_options_require_booleans(ssh, field, value):
    with error_code("invalid_remote_workspace"):
        connected(ssh, **{field: value})
    assert not ssh.clients


def test_draft_ownership_and_connection_identity(ssh):
    config, connection = connected(ssh)
    assert ssh.service.connection_config(config["connection_id"], 7) == config
    with error_code("remote_connection_not_found"):
        ssh.service.connection_config(config["connection_id"], 8)
    with error_code("remote_connection_mismatch"):
        ssh.service.get({**config, "host": "attacker.test"})
    assert ssh.service.get(config) is connection


def test_bind_root_returns_independent_verified_config(ssh):
    config, _ = connected(ssh)
    bound = ssh.service.bind_root(config, "/outside")
    assert bound["root"] == "/outside" and config["root"] == ROOT
    with error_code("not_a_directory"):
        ssh.service.bind_root(config, ROOT + "/file.txt")


def test_restart_uses_keys_or_agent_and_requires_missing_secrets(ssh):
    config, _ = connected(ssh, password="secret")
    ssh.service.close_all()
    connection = ssh.service.get(config)
    assert len(ssh.clients) == 1  # Restoring a model does not perform network I/O.
    assert ssh.service.connection_status(config) == "connected"
    ssh.auth_error = paramiko.AuthenticationException("denied")
    with error_code("remote_auth_required"):
        connection.list_directory(root=ROOT)
    assert ssh.clients[-1].kwargs["password"] is None
    assert ssh.clients[-1].kwargs["allow_agent"]
    ssh.auth_error = None
    restored = ssh.service.connect(7, {**config, "password": "fresh-secret"}, connection_id=config["connection_id"])
    assert restored == config
    assert ssh.clients[-1].kwargs["password"] == "fresh-secret"
    assert ssh.service.get(restored).read_file("file.txt", ROOT)["content"] == "one\ntwo\n"


@pytest.mark.parametrize("changed", [{"host": "other.test"}, {"root": "/outside"}])
def test_reauthentication_cannot_change_pooled_identity(ssh, changed):
    config, _ = connected(ssh)
    with error_code("remote_connection_mismatch"):
        ssh.service.connect(7, {**config, **changed}, connection_id=config["connection_id"])
    assert len(ssh.clients) == 1


def test_authorized_collaborator_reauthenticates_without_taking_draft_ownership(ssh):
    config, old = connected(ssh)
    config = ssh.service.bind_root(config, "/outside")
    restored = ssh.service.connect(8, {**config, "password": "fresh"}, connection_id=config["connection_id"])
    assert restored == config and old._closed
    assert ssh.service.connection_config(config["connection_id"], 7) == restored
    with error_code("remote_connection_not_found"):
        ssh.service.connection_config(config["connection_id"], 8)


def test_reauthentication_rejects_saved_root_retargeted_through_symlink(ssh):
    config, _ = connected(ssh)
    ssh.nodes[ROOT] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside"}
    with error_code("remote_connection_mismatch"):
        ssh.service.connect(8, config, connection_id=config["connection_id"])
    assert ssh.clients[-1].closed


@pytest.mark.parametrize("reauth", [False, True])
def test_slow_authentication_does_not_hold_pool_lock(ssh, reauth):
    config, existing = connected(ssh)
    entered, release = threading.Event(), threading.Event()

    def authenticate(kwargs):
        entered.set()
        assert release.wait(2)

    ssh.on_connect = authenticate
    with ThreadPoolExecutor(max_workers=2) as pool:
        login = pool.submit(ssh.service.connect, 8, config if reauth else ssh.payload,
                            connection_id=config["connection_id"] if reauth else "")
        try:
            assert entered.wait(1)
            access = pool.submit(lambda: (ssh.service.get(config), ssh.service.connection_config(config["connection_id"], 7)))
            assert access.result(timeout=0.5) == (existing, config)
        finally:
            release.set()
        assert login.result(timeout=1)["host"] == config["host"]


def test_close_all_discards_inflight_authentication(ssh):
    config, _ = connected(ssh)
    entered, release = threading.Event(), threading.Event()

    def authenticate(kwargs):
        entered.set()
        assert release.wait(2)

    ssh.on_connect = authenticate
    with ThreadPoolExecutor(max_workers=1) as pool:
        login = pool.submit(ssh.service.connect, 8, ssh.payload)
        try:
            assert entered.wait(1)
            ssh.service.close_all()
        finally:
            release.set()
        with error_code("remote_connection_changed"):
            login.result(timeout=1)
    assert not ssh.service._connections and all(client.closed for client in ssh.clients)


def test_closed_channel_reconnects_once_without_network_probe(ssh):
    config, connection = connected(ssh, password="secret")
    ssh.clients[0].sftp.channel.closed = True
    assert connection.read_file("file.txt", ROOT)["content"] == "one\ntwo\n"
    assert len(ssh.clients) == 2 and ssh.clients[0].closed
    assert ssh.clients[1].kwargs["password"] == "secret"
    assert "." not in ssh.clients[1].sftp.stat_paths
    ssh.clients[1].transport.is_active.return_value = False
    ssh.auth_error = paramiko.AuthenticationException("denied")
    with error_code("remote_auth_failed"):
        connection.read_file("file.txt", ROOT)
    assert len(ssh.clients) == 3


def test_sftp_subsystem_acknowledgement_timeout_is_bounded(ssh, monkeypatch):
    _, connection = connected(ssh)
    client = ssh.clients[0]
    connection._sftp = None
    stopped = threading.Event()
    original_close = client.close

    def close():
        original_close()
        stopped.set()

    def stalled():
        stopped.wait(1)
        raise paramiko.SSHException("Subsystem closed")

    monkeypatch.setattr(remote, "IO_TIMEOUT", 0.02)
    client.close = close
    client.open_sftp.side_effect = stalled
    with error_code("remote_timeout"):
        connection.list_directory(root=ROOT)
    assert stopped.is_set() and len(ssh.clients) == 1


@pytest.mark.parametrize("path", ["../outside/secret", "/outside/secret", ROOT + "-other/file", "link/secret", "link/missing", "deep/../secret"])
def test_paths_and_symlinks_cannot_escape_root(ssh, path):
    ssh.nodes[ROOT + "/link"] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside"}
    ssh.nodes[ROOT + "/deep"] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside/deep"}
    _, connection = connected(ssh)
    with error_code("forbidden_path"):
        connection.write_file(path, "changed", ROOT)
    assert ssh.nodes["/outside/secret"]["data"] == b"secret"


def test_symlinks_inside_root_work_and_outside_links_are_not_listed(ssh):
    ssh.nodes[ROOT + "/inside"] = {"mode": stat.S_IFLNK | 0o777, "link": "file.txt"}
    ssh.nodes[ROOT + "/outside"] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside/secret"}
    _, connection = connected(ssh)
    assert connection.read_file("inside", ROOT)["content"] == "one\ntwo\n"
    listing = connection.list_directory(root=ROOT)
    assert listing == {"working_dir": ROOT, "is_virtual_root": False, "entries": [
        {"name": "file.txt", "is_dir": False, "size": 8}, {"name": "inside", "is_dir": False, "size": 8},
    ]}


def test_changed_root_symlink_is_rejected(ssh):
    _, connection = connected(ssh)
    ssh.nodes[ROOT] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside"}
    with error_code("forbidden_path"):
        connection.list_directory(root=ROOT)


def test_read_ranges_utf8_and_size_limit(ssh, monkeypatch):
    _, connection = connected(ssh)
    result = connection.read_file("file.txt", ROOT, offset=2, limit=1)
    assert result["content"] == "two\n" and not result["is_full_content"]
    assert result["last_modified_ns"] == ""
    ssh.nodes[ROOT + "/file.txt"]["data"] = b"\xff\x00"
    with error_code("unsupported_encoding"):
        connection.read_file("file.txt", ROOT)
    monkeypatch.setattr(remote, "MAX_TEXT_BYTES", 1)
    with error_code("file_too_large"):
        connection.read_file("file.txt", ROOT)
    with error_code("file_too_large"):
        connection.write_file("file.txt", "big", ROOT)


def test_binary_download_streams_a_range_in_bounded_chunks(ssh, monkeypatch):
    raw = b"\x00\xff\x10remote-bytes"
    ssh.nodes[ROOT + "/archive.bin"] = {"mode": stat.S_IFREG | 0o640, "data": raw, "mtime": 100}
    _, connection = connected(ssh)
    monkeypatch.setattr(remote, "READ_CHUNK_BYTES", 3)
    metadata = connection.file_metadata("archive.bin", ROOT)
    assert (metadata["size"], metadata["mtime"]) == (len(raw), 100)

    def drain(**window):
        download = connection.open_download(
            "archive.bin", ROOT, expected_size=metadata["size"], expected_mtime=metadata["mtime"], **window,
        )
        chunks = []
        while chunk := download.read():
            chunks.append(chunk)
        download.close()
        return chunks

    assert b"".join(drain()) == raw
    window = drain(offset=4, length=7)
    assert b"".join(window) == raw[4:11]
    assert max(map(len, window)) <= 3


def test_download_leaves_the_connection_free_and_withholds_the_last_chunk_of_a_changed_file(ssh, monkeypatch):
    node = {"mode": stat.S_IFREG | 0o640, "data": b"abcdefghij", "mtime": 100}
    ssh.nodes[ROOT + "/build.log"] = node
    _, connection = connected(ssh)
    monkeypatch.setattr(remote, "READ_CHUNK_BYTES", 4)
    download = connection.open_download("build.log", ROOT, expected_size=10, expected_mtime=100)
    assert download.read() == b"abcd"
    # Browsing and agent tools on the same connection proceed while the download is open.
    with ThreadPoolExecutor(1) as pool:
        assert pool.submit(connection.file_metadata, "build.log", ROOT).result(timeout=2)["size"] == 10

    node["mtime"] = 101
    assert download.read() == b"efgh"
    with error_code("file_version_conflict"):
        download.read()
    download.close()
    with error_code("file_version_conflict"):
        connection.open_download("build.log", ROOT, expected_size=10, expected_mtime=100)


def test_partial_read_stops_after_requested_lines_in_bounded_chunks(ssh):
    ssh.nodes[ROOT + "/file.txt"]["data"] = b"short\n" * 300000
    _, connection = connected(ssh)
    result = connection.read_file("file.txt", ROOT, offset=3, limit=2)
    assert result["content"] == "short\nshort\n"
    assert not result["is_full_content"] and result["total_lines"] is None
    assert result["last_modified_ns"] == ""
    reads = ssh.clients[0].sftp.reads
    assert sum(count for _, count in reads) <= remote.READ_CHUNK_BYTES
    assert all(0 < requested <= remote.READ_CHUNK_BYTES for requested, _ in reads)
    with error_code("file_version_conflict"):
        connection.write_file("file.txt", result["content"], ROOT, result["last_modified_ns"])


@pytest.mark.parametrize("raw, offset, limit, content, full", [
    (b"", 1, 1, "", True),
    (b"one\n", 1, 1, "one\n", True),
    (b"one\nlast", 1, 1, "one\n", False),
    (b"one\nlast", 1, 2, "one\nlast", True),
    (b"one\nlast\n", 2, 0, "last\n", False),
    (b"one\nlast\n", 3, 1, "", False),
])
def test_line_ranges_report_full_content_only_when_response_contains_whole_file(ssh, raw, offset, limit, content, full):
    ssh.nodes[ROOT + "/file.txt"]["data"] = raw
    _, connection = connected(ssh)
    result = connection.read_file("file.txt", ROOT, offset=offset, limit=limit)
    assert result["content"] == content and result["is_full_content"] is full
    assert result["last_modified_ns"] == ("sha256:" + hashlib.sha256(raw).hexdigest() if full else "")


def test_chunk_boundaries_preserve_utf8_bom_and_crlf(ssh, monkeypatch):
    raw = b"\xef\xbb\xbf" + "你\r\n好\r\n末尾".encode("utf-8")
    ssh.nodes[ROOT + "/file.txt"]["data"] = raw
    monkeypatch.setattr(remote, "READ_CHUNK_BYTES", 5)
    _, connection = connected(ssh)
    head = connection.read_file("file.txt", ROOT, limit=1)
    assert head["content"] == "你\r\n" and not head["is_full_content"]
    result = connection.read_file("file.txt", ROOT)
    assert result["content"] == "你\r\n好\r\n末尾" and result["encoding"] == "utf-8-sig"
    assert result["last_modified_ns"] == "sha256:" + hashlib.sha256(raw).hexdigest()
    saved = connection.write_file("file.txt", result["content"], ROOT, result["last_modified_ns"], encoding=result["encoding"])
    assert saved["last_modified_ns"] == result["last_modified_ns"]


def test_full_read_token_detects_external_same_second_same_size_edit(ssh):
    _, connection = connected(ssh)
    original = connection.read_file("file.txt", ROOT)
    ssh.nodes[ROOT + "/file.txt"]["data"] = b"ONE\nTWO\n"
    assert ssh.nodes[ROOT + "/file.txt"]["mtime"] == 100
    with error_code("file_version_conflict"):
        connection.write_file("file.txt", "editor save", ROOT, original["last_modified_ns"])
    assert ssh.nodes[ROOT + "/file.txt"]["data"] == b"ONE\nTWO\n"
    assert ssh.clients[0].sftp.rename_calls == 0
    assert not any(".orbit-" in path for path in ssh.nodes)


def test_read_rejects_special_files_before_opening(ssh):
    ssh.nodes[ROOT + "/pipe"] = {"mode": stat.S_IFIFO | 0o600}
    _, connection = connected(ssh)
    ssh.clients[0].sftp.open = Mock(side_effect=AssertionError("Must not open a FIFO"))
    with error_code("not_a_file"):
        connection.read_file("pipe", ROOT)


def test_target_changed_during_upload_is_not_overwritten(ssh, monkeypatch):
    _, connection = connected(ssh)
    token = connection.read_file("file.txt", ROOT)["last_modified_ns"]
    original_write = MemoryFile.write

    def write_and_modify(file, value):
        result = original_write(file, value)
        ssh.nodes[ROOT + "/file.txt"]["data"] = b"external"
        return result

    monkeypatch.setattr(MemoryFile, "write", write_and_modify)
    with error_code("file_version_conflict"):
        connection.write_file("file.txt", "my edit", ROOT, token)
    assert ssh.nodes[ROOT + "/file.txt"]["data"] == b"external"
    assert ssh.clients[0].sftp.rename_calls == 0
    assert not any(".orbit-" in p for p in ssh.nodes)


def test_write_uses_content_version_without_advancing_remote_mtime(ssh):
    _, connection = connected(ssh)
    token = connection.read_file("file.txt", ROOT)["last_modified_ns"]
    with error_code("file_version_conflict"):
        connection.write_file("file.txt", "wrong", ROOT, "99000000000")
    assert ssh.clients[0].sftp.rename_calls == 0
    result = connection.write_file("file.txt", "new", ROOT, token)
    assert result["last_modified_ns"] != token
    assert ssh.nodes[ROOT + "/file.txt"]["mtime"] == 100
    assert ssh.nodes[ROOT + "/file.txt"]["mode"] == stat.S_IFREG | 0o640
    after = connection.read_file("file.txt", ROOT)
    assert after["content"] == "new" and after["last_modified_ns"] == result["last_modified_ns"]
    with error_code("file_version_conflict"):
        connection.write_file("file.txt", "stale", ROOT, token)
    assert not any(".orbit-" in p for p in ssh.nodes)


def test_concurrent_saves_with_same_version_have_one_winner(ssh):
    _, connection = connected(ssh)
    token = connection.read_file("file.txt", ROOT)["last_modified_ns"]

    def save(text):
        try:
            connection.write_file("file.txt", text, ROOT, token)
            return "saved"
        except remote.RemoteWorkspaceError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, ["first", "second"]))
    assert sorted(results) == ["file_version_conflict", "saved"]
    assert ssh.clients[0].sftp.rename_calls == 1


def test_unsupported_atomic_replacement_preserves_original(ssh):
    _, connection = connected(ssh)
    ssh.clients[0].sftp.atomic_supported = False
    with error_code("atomic_replace_unsupported"):
        connection.write_file("file.txt", "new", ROOT)
    assert ssh.nodes[ROOT + "/file.txt"]["data"] == b"one\ntwo\n"
    assert not any(".orbit-" in p for p in ssh.nodes)


def test_lost_mutation_response_is_never_replayed(ssh):
    _, connection = connected(ssh)
    ssh.clients[0].sftp.fail_after_rename = True
    with error_code("remote_disconnected"):
        connection.write_file("file.txt", "new", ROOT)
    assert ssh.nodes[ROOT + "/file.txt"]["data"] == b"new"
    assert ssh.clients[0].sftp.rename_calls == 1
    assert len(ssh.clients) == 1


def test_create_and_mkdir_do_not_overwrite(ssh):
    _, connection = connected(ssh)
    connection.mkdir("folder", root=ROOT)
    connection.create_file("folder/new.txt", "hello", root=ROOT)
    with error_code("path_exists"):
        connection.create_file("folder/new.txt", "bad", root=ROOT)
    assert connection.read_file("folder/new.txt", ROOT)["content"] == "hello"


def test_mkdir_existing_directory_reports_path_exists_without_reissuing_mkdir(ssh):
    _, connection = connected(ssh)
    connection.mkdir("folder", root=ROOT)
    ssh.clients[0].sftp.mkdir = Mock(side_effect=OSError("Failure"))

    with error_code("path_exists"):
        connection.mkdir("folder", root=ROOT)

    ssh.clients[0].sftp.mkdir.assert_not_called()


class CommandChannel(Channel):
    """An exec channel that applies the simulated effect of the remote command."""

    def __init__(self, effect=None, *, returncode=0, stderr=b""):
        super().__init__(stderr=stderr)
        self.effect, self.returncode = effect, returncode

    def exec_command(self, command):
        super().exec_command(command)
        if self.effect:
            self.effect(command)

    def recv_exit_status(self):
        return -1 if self.closed else self.returncode


def remove_tree(nodes, path):
    for name in [name for name in nodes if name == path or name.startswith(path + "/")]:
        del nodes[name]


def posix_script(channel):
    command = shlex.split(channel.commands[0])
    assert command[:3] == ["exec", "/bin/sh", "-c"]
    return command[3]


def test_delete_removes_files_and_symlinks_themselves_over_sftp(ssh):
    ssh.nodes[ROOT + "/outside-link"] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside"}
    ssh.nodes[ROOT + "/inner-link"] = {"mode": stat.S_IFLNK | 0o777, "link": "file.txt"}
    _, connection = connected(ssh)
    sessions = ssh.clients[0].transport.open_session.call_count
    assert connection.delete_path("outside-link", root=ROOT) == {"path": ROOT + "/outside-link", "deleted_type": "file"}
    assert connection.delete_path("inner-link", root=ROOT)["deleted_type"] == "file"
    assert ssh.nodes["/outside/secret"]["data"] == b"secret" and ROOT + "/file.txt" in ssh.nodes
    connection.delete_path(ROOT + "/file.txt", root=ROOT)
    assert ROOT + "/file.txt" not in ssh.nodes
    assert ssh.clients[0].transport.open_session.call_count == sessions
    with error_code("path_not_found"):
        connection.delete_path("file.txt", root=ROOT)


@pytest.mark.parametrize("path, code", [
    ("", "invalid_path"), (".", "invalid_path"), ("sub/..", "invalid_path"), (ROOT, "invalid_path"),
    ("up/project", "invalid_path"), ("../outside/secret", "forbidden_path"), ("/outside/secret", "forbidden_path"),
    ("link/secret", "forbidden_path"), (ROOT + "-other/file", "forbidden_path"),
])
def test_delete_refuses_the_root_and_paths_outside_it(ssh, path, code):
    ssh.nodes[ROOT + "/sub"] = {"mode": stat.S_IFDIR | 0o755}
    ssh.nodes[ROOT + "/link"] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside"}
    ssh.nodes[ROOT + "/up"] = {"mode": stat.S_IFLNK | 0o777, "link": "/home/dev"}
    before = dict(ssh.nodes)
    _, connection = connected(ssh)
    with error_code(code):
        connection.delete_path(path, root=ROOT)
    assert ssh.nodes == before


def test_folder_delete_runs_one_physical_rm_on_the_remote_host(ssh):
    ssh.nodes[ROOT + "/build"] = {"mode": stat.S_IFDIR | 0o755}
    ssh.nodes[ROOT + "/build/out.o"] = {"mode": stat.S_IFREG | 0o644, "data": b"x"}
    _, connection = connected(ssh)
    channel = ssh.next_channel = CommandChannel(lambda _command: remove_tree(ssh.nodes, ROOT + "/build"))
    assert connection.delete_path("build/", root=ROOT) == {"path": ROOT + "/build", "deleted_type": "directory"}
    assert not any(path.startswith(ROOT + "/build") for path in ssh.nodes)
    script = posix_script(channel)
    assert f"cd -P {ROOT} || {{ [ -e {ROOT} ] && exit 5; exit 3; }}\n" in script
    assert f'[ "$(pwd -P)" = {ROOT} ] || exit 4\n' in script
    assert script.endswith("\nrm -rf -- ./build") and len(channel.commands) == 1


@pytest.mark.parametrize("returncode, stderr, code", [
    (1, b"rm: cannot remove './build/out.o': Permission denied\n", "permission_denied"),
    (1, b"rm: cannot remove './build': Directory not empty\n", "remote_io_error"),
    (3, b"", "path_not_found"),
    (4, b"", "file_version_conflict"),
    (5, b"", "permission_denied"),
])
def test_folder_delete_failures_are_reported_and_not_retried(ssh, returncode, stderr, code):
    ssh.nodes[ROOT + "/build"] = {"mode": stat.S_IFDIR | 0o755}
    _, connection = connected(ssh)
    channel = ssh.next_channel = CommandChannel(returncode=returncode, stderr=stderr)
    with error_code(code) as error:
        connection.delete_path("build", root=ROOT)
    assert len(channel.commands) == 1
    assert stderr.decode().strip() in error.value.message


def test_folder_delete_timeout_is_not_retried_and_requires_refresh(ssh, monkeypatch):
    ssh.nodes[ROOT + "/build"] = {"mode": stat.S_IFDIR | 0o755}
    _, connection = connected(ssh)
    monkeypatch.setattr(remote, "FILE_COMMAND_TIMEOUT", 0.05)
    channel = ssh.next_channel = Channel(running=True)
    with error_code("remote_timeout") as error:
        connection.delete_path("build", root=ROOT)
    assert error.value.data["refresh_required"] is True
    assert len(channel.commands) == 1 and channel.closed


def test_rename_and_move_never_overwrite_and_move_symlinks_themselves(ssh):
    ssh.nodes[ROOT + "/docs"] = {"mode": stat.S_IFDIR | 0o755}
    ssh.nodes[ROOT + "/docs/guide.md"] = {"mode": stat.S_IFREG | 0o644, "data": b"guide"}
    ssh.nodes[ROOT + "/other.txt"] = {"mode": stat.S_IFREG | 0o644, "data": b"other"}
    ssh.nodes[ROOT + "/outside-link"] = {"mode": stat.S_IFLNK | 0o777, "link": "/outside"}
    _, connection = connected(ssh)
    assert connection.rename_path("file.txt", "notes.txt", root=ROOT) == {
        "old_path": ROOT + "/file.txt", "path": ROOT + "/notes.txt",
    }
    with error_code("path_exists"):
        connection.rename_path("notes.txt", "other.txt", root=ROOT)
    for name in ("", ".", "..", "a/b", "nul\x00"):
        with error_code("invalid_filename"):
            connection.rename_path("notes.txt", name, root=ROOT)
    assert ssh.nodes[ROOT + "/other.txt"]["data"] == b"other" and ROOT + "/notes.txt" in ssh.nodes
    connection.rename_path("docs", "manual", root=ROOT)
    assert ssh.nodes[ROOT + "/manual/guide.md"]["data"] == b"guide"

    assert connection.move_path("notes.txt", "manual", root=ROOT) == {
        "old_path": ROOT + "/notes.txt", "path": ROOT + "/manual/notes.txt",
    }
    connection.mkdir("manual/sub", root=ROOT)
    for source, target, code in [
        ("manual/notes.txt", "manual", "same_move_target"),
        ("manual", "manual", "invalid_move_target"),
        ("manual", "manual/sub", "invalid_move_target"),
        ("other.txt", "manual/notes.txt", "not_a_directory"),
        ("other.txt", "outside-link", "forbidden_path"),
    ]:
        with error_code(code):
            connection.move_path(source, target, root=ROOT)
    connection.create_file("manual/sub/other.txt", "theirs", root=ROOT)
    with error_code("path_exists"):
        connection.move_path("other.txt", "manual/sub", root=ROOT)
    assert connection.read_file("manual/sub/other.txt", ROOT)["content"] == "theirs"
    connection.move_path("outside-link", "manual", root=ROOT)
    assert ssh.nodes[ROOT + "/manual/outside-link"]["link"] == "/outside"
    assert ssh.nodes["/outside/secret"]["data"] == b"secret"


def test_copy_is_made_remotely_and_published_without_overwrite(ssh):
    _, connection = connected(ssh)

    def cp(command):
        source, staged = shlex.split(shlex.split(command)[3].splitlines()[-1])[-2:]
        ssh.nodes[staged] = dict(ssh.nodes[source])

    ssh.next_channel = CommandChannel(cp)
    assert connection.copy_file("file.txt", root=ROOT) == {
        "source_path": ROOT + "/file.txt", "path": ROOT + "/file 副本.txt",
        "size": 8, "file_size_bytes": 8, "last_modified_ns": "",
    }
    assert ssh.nodes[ROOT + "/file 副本.txt"]["data"] == b"one\ntwo\n"
    assert posix_script(ssh.next_channel).splitlines()[-1].startswith(f"cp -p -- {ROOT}/file.txt {ROOT}/.orbit-")
    ssh.next_channel = CommandChannel(cp)
    assert connection.copy_file("file.txt", root=ROOT)["path"] == ROOT + "/file 副本 2.txt"

    def cp_and_race(command):
        cp(command)
        ssh.nodes[ROOT + "/file 副本 3.txt"] = {"mode": stat.S_IFREG | 0o600, "data": b"theirs"}

    ssh.next_channel = CommandChannel(cp_and_race)
    with error_code("path_exists"):
        connection.copy_file("file.txt", root=ROOT)
    assert ssh.nodes[ROOT + "/file 副本 3.txt"]["data"] == b"theirs"
    ssh.next_channel = CommandChannel(returncode=1, stderr=b"cp: cannot open 'file.txt' for reading: Permission denied\n")
    with error_code("permission_denied"):
        connection.copy_file("file.txt", root=ROOT)
    assert not any(".orbit-" in path for path in ssh.nodes)
    with error_code("not_a_file"):
        connection.copy_file(".", root=ROOT)


def test_terminal_channels_share_transport_but_close_independently(ssh):
    from bot.platform.terminal import PtyWrapper

    _, connection = connected(ssh)
    first = connection.open_terminal(ROOT)
    second = connection.open_terminal(ROOT, cols=80, rows=24)
    wrapper = PtyWrapper(first, is_pty=True, read_timeout_supported=True)
    wrapper.write(b"hello")
    assert wrapper.resize(90, 30)
    assert first._channel.sent == b"hello"
    assert first._channel.size == {"width": 90, "height": 30}
    assert wrapper.read(timeout=1) == b""
    first._channel.stdout.extend(b"remote output")
    assert wrapper.read(timeout=1) == b"remote output"
    wrapper.close()
    assert not first.isalive() and second.isalive()
    assert not ssh.clients[0].closed
    assert first.pid == 0
    second.terminate()


def test_command_drains_both_streams_bounds_output_and_quotes_root(ssh):
    root = ROOT + "/a'b"
    ssh.nodes[root] = {"mode": stat.S_IFDIR | 0o755}
    _, connection = connected(ssh)
    channel = ssh.next_channel = Channel(stdout=b"hello", stderr=b"warning")
    result = connection.execute("printf hello", root, max_output=8)
    assert result == {"stdout": "hello", "stderr": "war", "returncode": 0, "output_truncated": True}
    assert channel.commands == ["cd '/home/dev/project/a'\"'\"'b' && exec /bin/sh -c 'printf hello'"]
    assert channel.closed and not ssh.clients[0].closed


def test_command_timeout_closes_only_channel_and_does_not_retry(ssh):
    _, connection = connected(ssh)
    channel = ssh.next_channel = Channel(stdout=b"partial", running=True)
    with error_code("remote_timeout") as error:
        connection.execute("sleep 10", ROOT, timeout=0.02)
    assert error.value.data["stdout"] == "partial"
    assert channel.closed and len(channel.commands) == 1
    assert len(ssh.clients) == 1 and not ssh.clients[0].closed


def test_command_acknowledgement_timeout_is_bounded(ssh):
    _, connection = connected(ssh)
    channel = ssh.next_channel = Channel(running=True)

    def stalled(command):
        channel.commands.append(command)
        stopped.wait(1)
        raise paramiko.SSHException("Channel closed")

    stopped = threading.Event()
    channel.exec_command = stalled
    channel.close = lambda: (setattr(channel, "closed", True), stopped.set())
    with error_code("remote_timeout"):
        connection.execute("touch file", ROOT, timeout=0.02)
    assert stopped.is_set() and len(channel.commands) == 1


def test_normalizer_strips_secrets(ssh):
    config, _ = connected(ssh)
    assert remote.normalize_remote_workspace({**config, "password": "secret", "passphrase": "phrase", "extra": {"secret": "x"}}) == config


@pytest.mark.parametrize("override", [
    {"host": ""}, {"host": "bad\nhost"}, {"port": True},
    {"port": 65536}, {"root": "relative"}, {"host_key_fingerprint": ""},
    {"host_key_fingerprint": "SHA256:bad"}, {"connection_id": "../other"},
])
def test_normalizer_rejects_invalid_persisted_configs(ssh, override):
    config, _ = connected(ssh)
    with error_code("invalid_remote_workspace"):
        remote.normalize_remote_workspace({**config, **override})


def windows_connection(ssh, monkeypatch):
    root = "/C:/work/project"
    ssh.nodes.update({path: {"mode": stat.S_IFDIR | 0o755} for path in ("/C:", "/C:/work", root)})
    ssh.nodes[root + "/file.txt"] = {"mode": stat.S_IFREG | 0o640, "data": b"original", "mtime": 100}
    operations = []

    def file_operation(_connection, paths, **kwargs):
        operations.append(kwargs.get("action", "check"))
        if kwargs.get("action") == "commit":
            ssh.nodes[paths[-1]] = ssh.nodes.pop(kwargs["temporary"])

    monkeypatch.setattr(remote.RemoteConnection, "_windows_files", file_operation)
    config, connection = connected(ssh, root=r"C:\work\project", platform="windows")
    return config, connection, operations


def test_windows_config_paths_and_native_file_commit(ssh, monkeypatch):
    config, connection, operations = windows_connection(ssh, monkeypatch)
    assert config["platform"] == "windows" and config["root"] == "/C:/work/project"
    assert remote.normalize_remote_workspace(config) == config
    original = connection.read_file(r"C:\work\project\file.txt", config["root"])
    monkeypatch.setattr(MemoryFile, "chmod", lambda *args: pytest.fail("Windows saves must preserve ACLs instead of chmod"))
    result = connection.write_file("file.txt", "中文\r\n", config["root"], original["last_modified_ns"])
    assert connection.read_file("file.txt", config["root"])["content"] == "中文\r\n"
    assert result["last_modified_ns"] == remote._version("中文\r\n".encode())
    assert operations.count("prepare") == 1 and operations.count("commit") == 1
    assert ssh.clients[0].sftp.rename_calls == 0
    with error_code("forbidden_path"):
        connection.read_file(r"..\outside\secret", config["root"])
    with error_code("remote_connection_mismatch"):
        ssh.service.get({**config, "platform": "posix"})


@pytest.mark.parametrize("platform", ["posix", "windows"])
def test_binary_upload_creates_and_replaces_with_platform_path_checks(ssh, monkeypatch, platform):
    if platform == "windows":
        config, connection, operations = windows_connection(ssh, monkeypatch)
    else:
        config, connection = connected(ssh)
        operations = []
    root = config["root"]
    raw = b"\x00\xff\x80archive\r\n" * 10
    monkeypatch.setattr(remote, "MAX_TEXT_BYTES", 8)
    for payload in (raw, raw[::-1]):
        result = connection.upload_file("image.bin", payload, root=root)
        assert result["size"] == len(payload)
        assert ssh.nodes[root + "/image.bin"]["data"] == payload
    with error_code("forbidden_path"):
        connection.upload_file("../outside.bin", raw, root=root)
    with error_code("not_a_file"):
        connection.upload_file(".", raw, root=root)
    assert not any(".orbit-" in path for path in ssh.nodes)
    if platform == "windows":
        assert operations.count("prepare") == 2 and operations.count("commit") == 2


def test_windows_uncertain_commit_retains_recovery_files_without_retry(ssh, monkeypatch):
    config, connection, _ = windows_connection(ssh, monkeypatch)
    attempts = []

    def failed_commit(paths, **kwargs):
        if kwargs.get("action") == "commit":
            attempts.append(kwargs["temporary"])
            raise remote.RemoteWorkspaceError(502, "remote_disconnected", "Response lost")

    monkeypatch.setattr(connection, "_windows_files", failed_commit)
    with error_code("remote_disconnected") as exc:
        connection.write_file("file.txt", "replacement", config["root"])
    assert len(attempts) == 1 and ssh.nodes[attempts[0]]["data"] == b"replacement"
    assert exc.value.data["temporary_path"] == attempts[0]
    assert exc.value.data["backup_path"] == attempts[0] + ".bak"


def test_windows_exec_uses_stdin_and_terminal_uses_powershell(ssh, monkeypatch):
    import base64

    config, connection, _ = windows_connection(ssh, monkeypatch)
    channel = ssh.next_channel = Channel(stdout="你好".encode())
    result = connection.execute("Write-Output '你好'", config["root"])
    assert result["stdout"] == "你好" and result["returncode"] == 0
    assert channel.commands[0].startswith("powershell.exe ") and len(channel.commands[0]) < 8191
    assert "Write-Output '你好'" in channel.sent.decode("utf-8")
    assert remote.windows.literal("C:\\work\\project") in channel.sent.decode("utf-8")
    assert channel.closed
    channel = ssh.next_channel = Channel(running=True)
    terminal = connection.open_terminal(config["root"])
    assert "-NoExit" in channel.commands[0] and "-NonInteractive" not in channel.commands[0]
    script = base64.b64decode(channel.commands[0].split()[-1]).decode("utf-16-le")
    assert "Set-Location -LiteralPath " + remote.windows.literal("C:\\work\\project") in script
    terminal.resize(80, 24)
    terminal.close()
    assert channel.size == {"width": 80, "height": 24} and channel.closed
    assert not ssh.clients[0].closed


def test_windows_delete_copy_and_rename_use_native_checks(ssh, monkeypatch):
    config, connection, operations = windows_connection(ssh, monkeypatch)
    root = config["root"]
    ssh.nodes[root + "/build"] = {"mode": stat.S_IFDIR | 0o755}
    channel = ssh.next_channel = CommandChannel(returncode=1, stderr=b"ORBIT:readonly_confirmation_required\r\n")
    with error_code("readonly_confirmation_required") as error:
        connection.delete_path(r"C:\work\project\build", root=root)
    assert error.value.status == 409 and error.value.data["deleted_type"] == "directory"
    script = channel.sent.decode("utf-8")
    assert channel.commands == [remote.windows.STDIN_COMMAND]
    assert remote.windows.literal(r"C:\work\project\build") in script
    assert "[IO.Directory]::Delete($target, $true)" in script and "-not $false)" in script
    assert root + "/build" in ssh.nodes

    channel = ssh.next_channel = CommandChannel(lambda _command: ssh.nodes.pop(root + "/build"))
    assert connection.delete_path("build", root=root, confirm_readonly=True)["deleted_type"] == "directory"
    assert "-not $true)" in channel.sent.decode("utf-8") and root + "/build" not in ssh.nodes
    copy = root + "/file 副本.txt"
    channel = ssh.next_channel = CommandChannel(lambda _command: ssh.nodes.update({copy: dict(ssh.nodes[root + "/file.txt"])}))
    assert connection.copy_file("file.txt", root=root)["path"] == copy
    script = channel.sent.decode("utf-8")
    assert "[IO.File]::Copy(" in script and remote.windows.literal(r"C:\work\project\file 副本.txt") in script
    channel = ssh.next_channel = CommandChannel(lambda _command: ssh.nodes.pop(copy))
    assert connection.delete_path("file 副本.txt", root=root)["deleted_type"] == "file"
    assert "[IO.File]::Delete($target)" in channel.sent.decode("utf-8") and copy not in ssh.nodes

    with error_code("invalid_path"):
        connection.rename_path("file.txt", "NUL.txt", root=root)
    with error_code("invalid_filename"):
        connection.rename_path("file.txt", r"sub\name.txt", root=root)
    assert connection.rename_path("file.txt", "renamed.txt", root=root)["path"] == root + "/renamed.txt"
    assert ssh.nodes[root + "/renamed.txt"]["data"] == b"original"
    assert "check" in operations and ssh.clients[0].sftp.rename_calls == 1
