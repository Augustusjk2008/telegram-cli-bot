"""POSIX and Windows SSH/SFTP transport. Public configs contain no secrets.

SFTP operations are serialized per connection; exec and PTY channels are independent.
Only locally known stale connections reconnect. Submitted operations are never replayed.
Root checks constrain file APIs; an interactive shell/command is not a filesystem jail.

For complete text responses, last_modified_ns is an opaque ``sha256:<hex>`` token
of the exact file bytes, not a timestamp. Pass it unchanged as expected_mtime_ns.
Partial responses have an empty token and must be fully read before an editor save.
"""

from __future__ import annotations

import base64
import codecs
from contextlib import contextmanager, suppress
import errno
import hashlib
import os
import posixpath
import re
import shlex
import socket
import stat
import threading
import time
from typing import Any, Iterator
import uuid

import paramiko

from bot.remote_workspace import windows
from bot.remote_workspace.credentials import SSHCredentialStore, SSH_IDENTITY_FIELDS


IO_TIMEOUT = 15
MAX_TEXT_BYTES = 2 * 1024 * 1024
READ_CHUNK_BYTES = 32768
MAX_COMMAND_OUTPUT = 1024 * 1024
MAX_DIRECTORY_ENTRIES = 10000
# How long a validated exec working directory may be reused by callers that opt
# in (read-only Git). Entries belong to one SSH session and die with it.
EXEC_ROOT_REUSE_SECONDS = 30.0
# Folder deletes and file copies run on the remote host, outside the SFTP lock.
FILE_COMMAND_TIMEOUT = 300
MAX_COPY_NAME_ATTEMPTS = 1000
_IDENTITY_FIELDS = SSH_IDENTITY_FIELDS


class RemoteWorkspaceError(Exception):
    def __init__(self, status: int, code: str, message: str, data: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.data = dict(data or {})


def _invalid(message: str) -> None:
    raise RemoteWorkspaceError(400, "invalid_remote_workspace", message)


def _string(value: Any, field: str, *, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        _invalid(f"Invalid {field}")
    if len(value) > 4096 or (required and not value.strip()):
        _invalid(f"Invalid {field}")
    return value


def _config(value: dict, *, verified: bool) -> dict:
    if not isinstance(value, dict):
        _invalid("Remote workspace must be an object")
    host = _string(value.get("host"), "host", required=True).strip()
    if any(c.isspace() or c in "/\\@" for c in host):
        _invalid("Invalid host")
    username = _string(value.get("username"), "username", required=True).strip()
    port_value = value.get("port", 22)
    if isinstance(port_value, bool) or not re.fullmatch(r"[0-9]{1,5}", str(port_value)):
        _invalid("Invalid SSH port")
    port = int(port_value)
    if not 1 <= port <= 65535:
        _invalid("Invalid SSH port")
    connection_id = _string(value.get("connection_id"), "connection_id", required=verified)
    if connection_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", connection_id):
        _invalid("Invalid connection ID")
    fingerprint = _string(value.get("host_key_fingerprint"), "host_key_fingerprint", required=verified)
    if fingerprint:
        if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}=?", fingerprint):
            _invalid("Expected an SSH SHA256 host key fingerprint")
        fingerprint = fingerprint.rstrip("=")
    platform = value.get("platform", "posix")
    if platform not in ("posix", "windows"):
        _invalid("Remote platform must be posix or windows")
    root = _string(value.get("root"), "root", required=verified)
    if root:
        try:
            root = _absolute(root, platform)
        except RemoteWorkspaceError as exc:
            _invalid(exc.message)
    return {
        "connection_id": connection_id,
        "host": host,
        "port": port,
        "username": username,
        "root": root,
        "host_key_fingerprint": fingerprint,
        "key_filename": _string(value.get("key_filename"), "key_filename"),
        **({"platform": "windows"} if platform == "windows" else {}),
    }


def normalize_remote_workspace(value: Any) -> dict:
    """Validate a persisted config and whitelist public fields; None/{} mean local."""
    if value is None or value == {}:
        return {}
    return _config(value, verified=True)


def _fingerprint(key: paramiko.PKey) -> str:
    return "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode("ascii").rstrip("=")


class _HostKeyPolicy(paramiko.MissingHostKeyPolicy):
    def __init__(self, expected: str):
        self.expected = expected

    def missing_host_key(self, client, hostname, key):
        actual = _fingerprint(key)
        data = {"host_key_fingerprint": actual}
        if not self.expected:
            raise RemoteWorkspaceError(409, "host_key_confirmation_required", "Confirm the SSH host key fingerprint", data)
        if actual != self.expected:
            raise RemoteWorkspaceError(409, "host_key_mismatch", "The SSH host key has changed", data)


@contextmanager
def _remote_errors() -> Iterator[None]:
    try:
        yield
    except RemoteWorkspaceError:
        raise
    except (socket.timeout, TimeoutError) as exc:
        raise RemoteWorkspaceError(504, "remote_timeout", "The remote operation timed out") from exc
    except (paramiko.SSHException, EOFError, ConnectionError) as exc:
        raise RemoteWorkspaceError(502, "remote_disconnected", "The SSH connection was interrupted; operation was not retried") from exc
    except OSError as exc:
        code, status = {
            errno.ENOENT: ("path_not_found", 404),
            errno.EACCES: ("permission_denied", 403),
            errno.EPERM: ("permission_denied", 403),
            errno.EEXIST: ("path_exists", 409),
            errno.ENOTDIR: ("not_a_directory", 400),
        }.get(exc.errno, ("remote_io_error", 502))
        raise RemoteWorkspaceError(status, code, "Remote filesystem operation failed") from exc


def _version(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _signature(attrs) -> tuple | None:
    return (attrs.st_mtime, attrs.st_size, attrs.st_mode) if attrs is not None else None


def _file_chunks(handle, attrs):
    """Read bounded chunks, stopping at the observed size and checking for short reads."""
    fetched = 0
    while True:
        chunk = handle.read(min(READ_CHUNK_BYTES, attrs.st_size - fetched)) if fetched < attrs.st_size else b""
        fetched += len(chunk)
        if fetched > MAX_TEXT_BYTES:
            raise RemoteWorkspaceError(413, "file_too_large", "Remote text file is too large")
        complete = fetched == attrs.st_size
        if not chunk and not complete:
            raise RemoteWorkspaceError(409, "file_version_conflict", "File changed while reading")
        yield chunk, complete
        if complete:
            return


def _inside(root: str, path: str) -> None:
    if path != root and not path.startswith(root.rstrip("/") + "/"):
        raise RemoteWorkspaceError(403, "forbidden_path", "Path escapes the remote workspace root")


def same_or_below(path: str, parent: str, platform: str = "posix") -> bool:
    """Whether path is parent or inside it; Windows paths compare case-insensitively."""
    if platform == "windows":
        path, parent = path.lower(), parent.lower()
    return path == parent or path.startswith(parent.rstrip("/") + "/")


def _same_path(left: str, right: str, platform: str = "posix") -> bool:
    return left.lower() == right.lower() if platform == "windows" else left == right


_WINDOWS_FAILURES = {
    "forbidden_path": 403, "permission_denied": 403, "invalid_path": 400, "path_not_found": 404,
    "path_exists": 409, "file_version_conflict": 409, "readonly_confirmation_required": 409,
    "remote_io_error": 502,
}


def _raise_windows_failure(result: dict) -> None:
    if not result["returncode"]:
        return
    match = re.search(r"ORBIT:(" + "|".join(_WINDOWS_FAILURES) + r")\b", result["stderr"])
    if match:
        code = match[1]
        raise RemoteWorkspaceError(_WINDOWS_FAILURES[code], code, "Windows filesystem operation failed: " + code)
    raise RemoteWorkspaceError(502, "remote_windows_unavailable",
                               "Windows SSH requires powershell.exe (Windows PowerShell 5.1) and native drive paths")


def _command_failure(result: dict, message: str) -> RemoteWorkspaceError:
    """Describe a failed POSIX file command with the first line of its diagnostics."""
    output = str(result.get("stderr") or result.get("stdout") or "")
    detail = next((line.strip() for line in output.splitlines() if line.strip()), "")[:300]
    text = f"{message}: {detail}" if detail else message
    if "Permission denied" in output or "Operation not permitted" in output:
        return RemoteWorkspaceError(403, "permission_denied", text)
    return RemoteWorkspaceError(502, "remote_io_error", text)


def _absolute(path: str, platform: str = "posix") -> str:
    if platform == "windows":
        path = _windows_path(path)
        if not re.match(r"^/[A-Z]:/", path):
            raise RemoteWorkspaceError(400, "invalid_path", "Expected an absolute Windows drive path")
        drive, tail = path[:3], posixpath.normpath("/" + path[4:])
        return drive + tail
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or "\x00" in path:
        raise RemoteWorkspaceError(400, "invalid_path", "Expected an absolute POSIX path")
    return posixpath.normpath(path)


def _windows_path(path: str) -> str:
    if not isinstance(path, str):
        raise RemoteWorkspaceError(400, "invalid_path", "Invalid Windows path")
    path = path.replace("\\", "/")
    if path.startswith("//"):
        raise RemoteWorkspaceError(400, "invalid_path", "UNC and device paths are not supported")
    if re.fullmatch(r"/[a-zA-Z]:", path):
        path += "/"
    if re.match(r"^/?[a-zA-Z]:/", path):
        path = "/" + path.lstrip("/")
        path = path[:1] + path[1].upper() + path[2:]
        tail = path[4:]
    else:
        if path.startswith("/"):
            raise RemoteWorkspaceError(400, "invalid_path", "Specify the Windows drive, for example C:/Projects")
        tail = path
    for part in tail.split("/"):
        if part in {"", ".", ".."}:
            continue
        if (re.search(r'[<>:"|?*\x00-\x1f\x7f]', part) or part.endswith((".", " "))
                or re.fullmatch(r"CON|PRN|AUX|NUL|CLOCK\$|COM[1-9¹²³]|LPT[1-9¹²³]", part.split(".")[0], re.I)):
            raise RemoteWorkspaceError(400, "invalid_path", "Invalid or reserved Windows path component")
    return path


def join_remote_path(root: str, path: str, platform: str = "posix") -> str:
    if platform == "windows":
        root = _absolute(root, platform)
        path = _windows_path(path)
        return _absolute(posixpath.join(root, path or "."), platform)
    # POSIX resolves symlinks before '..'; leave that resolution to SFTP.
    result = posixpath.join(root, path or ".")
    _absolute(result)
    return result


class RemoteDownload:
    """An open remote file read one chunk at a time.

    The connection lock is held only while a chunk is read, so browsing, previews and agent
    tools keep working during a long download, and parallel range requests interleave.
    """

    def __init__(self, lock, handle, attrs, start: int, end: int) -> None:
        self._lock = lock
        self._handle = handle
        self._attrs = attrs
        self._position = start
        self._end = end

    def read(self) -> bytes:
        """The next chunk, or ``b""`` once the range is complete.

        The last chunk is returned only while the open file still matches the version the
        download started from, so a file that changed mid-transfer never arrives looking complete.
        """
        if self._position >= self._end:
            return b""
        with self._lock, _remote_errors():
            chunk = self._handle.read(min(READ_CHUNK_BYTES, self._end - self._position))
            last = self._position + len(chunk) >= self._end
            if not chunk or (last and _signature(self._handle.stat()) != _signature(self._attrs)):
                raise RemoteWorkspaceError(409, "file_version_conflict", "File changed while downloading")
        self._position += len(chunk)
        return chunk

    def close(self) -> None:
        with self._lock, suppress(Exception):
            self._handle.close()


class RemoteConnection:
    def __init__(self, config: dict, *, password: str | None = None, passphrase: str | None = None):
        self.config = dict(config)
        self._password = password
        self._passphrase = passphrase
        self._client: paramiko.SSHClient | None = None
        self._sftp: paramiko.SFTPClient | None = None
        self._lock = threading.RLock()
        self._closed = False
        # Bumped whenever the SSH session is dropped, so per-session caches here
        # and in callers (see session_generation) never outlive their session.
        self._generation = 0
        self._exec_roots: dict[str, tuple[str, float, Any, int]] = {}

    @property
    def platform(self) -> str:
        return self.config.get("platform", "posix")

    def _windows_files(self, paths: list[str], **kwargs) -> None:
        script = windows.file_script(paths, **kwargs)
        with _remote_errors():
            channel = self._client.get_transport().open_session(timeout=IO_TIMEOUT)
            result = self._run_channel(channel, windows.STDIN_COMMAND, IO_TIMEOUT, 65536, script.encode("utf-8"))
        _raise_windows_failure(result)

    @property
    def session_generation(self) -> int:
        """Changes whenever the SSH session is replaced or closed."""
        return self._generation

    def session_is_live(self) -> bool:
        """Whether the current SSH session is open; a local check with no network I/O."""
        client = self._client
        transport = client.get_transport() if client is not None else None
        return bool(not self._closed and transport and transport.is_active() and transport.is_authenticated())

    def _disconnect(self) -> None:
        sftp, client = self._sftp, self._client
        self._sftp = self._client = None
        self._generation += 1
        self._exec_roots.clear()
        for resource in (sftp, client):
            if resource is not None:
                with suppress(Exception):
                    resource.close()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._disconnect()
            self._password = self._passphrase = None

    def is_connected(self) -> bool:
        # Chat overviews read this local snapshot while an SFTP operation can hold _lock.
        client = self._client
        if self._closed:
            return False
        if client is None:
            return True
        transport = client.get_transport()
        return bool(transport and transport.is_active() and transport.is_authenticated())

    def _new_client(self) -> paramiko.SSHClient:
        client = paramiko.SSHClient()
        expected = self.config["host_key_fingerprint"]
        if not expected:
            client.load_system_host_keys()
            if os.path.isfile("/etc/ssh/ssh_known_hosts"):
                client.load_system_host_keys("/etc/ssh/ssh_known_hosts")
        client.set_missing_host_key_policy(_HostKeyPolicy(expected))
        return client

    def _connect_keyboard_interactive(self) -> paramiko.SSHClient:
        """Connect when the server accepts a password as keyboard-interactive."""
        client = self._new_client()
        try:
            client.connect(
                hostname=self.config["host"], port=self.config["port"], username=self.config["username"],
                password=None, passphrase=self._passphrase,
                key_filename=self.config["key_filename"] or None,
                allow_agent=True, look_for_keys=True,
                timeout=IO_TIMEOUT, banner_timeout=IO_TIMEOUT, auth_timeout=IO_TIMEOUT,
                channel_timeout=IO_TIMEOUT,
            )
        except paramiko.BadHostKeyException:
            client.close()
            raise
        except paramiko.SSHException:
            transport = client.get_transport()
            if not transport or not transport.is_active() or self._password is None:
                client.close()
                raise

            def answer_password(_title, _instructions, prompts):
                return [self._password for _prompt, _echo in prompts]

            try:
                transport.auth_interactive(self.config["username"], answer_password)
            except Exception:
                client.close()
                raise
        return client

    def _connect(self) -> None:
        self._disconnect()
        client = self._new_client()
        try:
            client.connect(
                hostname=self.config["host"], port=self.config["port"], username=self.config["username"],
                password=self._password, passphrase=self._passphrase,
                key_filename=self.config["key_filename"] or None,
                allow_agent=True, look_for_keys=True,
                timeout=IO_TIMEOUT, banner_timeout=IO_TIMEOUT, auth_timeout=IO_TIMEOUT,
                channel_timeout=IO_TIMEOUT,
            )
            transport = client.get_transport()
            transport.set_keepalive(30)
            self.config["host_key_fingerprint"] = _fingerprint(transport.get_remote_server_key())
            self._client = client
        except paramiko.BadHostKeyException as exc:
            client.close()
            raise RemoteWorkspaceError(409, "host_key_mismatch", "The SSH host key has changed", {
                "host_key_fingerprint": _fingerprint(exc.key),
            }) from exc
        except paramiko.AuthenticationException as exc:
            transport = client.get_transport()
            interactive_fallback = bool(
                self._password is not None
                and (not transport or not transport.is_active())
            )
            client.close()
            if interactive_fallback:
                try:
                    client = self._connect_keyboard_interactive()
                    transport = client.get_transport()
                    transport.set_keepalive(30)
                    self.config["host_key_fingerprint"] = _fingerprint(transport.get_remote_server_key())
                    self._client = client
                    return
                except paramiko.BadHostKeyException as fallback_exc:
                    raise RemoteWorkspaceError(409, "host_key_mismatch", "The SSH host key has changed", {
                        "host_key_fingerprint": _fingerprint(fallback_exc.key),
                    }) from fallback_exc
            missing = self._password is None and self._passphrase is None
            raise RemoteWorkspaceError(401, "remote_auth_required" if missing else "remote_auth_failed",
                                       "SSH authentication required; enter a password or unlock your SSH key" if missing else "SSH authentication failed") from exc
        except paramiko.PasswordRequiredException as exc:
            client.close()
            missing = self._password is None and self._passphrase is None
            raise RemoteWorkspaceError(401, "remote_auth_required" if missing else "remote_auth_failed",
                                       "SSH authentication required; enter a password or unlock your SSH key" if missing else "SSH authentication failed") from exc
        except paramiko.SSHException as exc:
            client.close()
            if str(exc) == "No authentication methods available":
                raise RemoteWorkspaceError(401, "remote_auth_required", "SSH authentication required; enter a password or unlock your SSH key") from exc
            raise
        except Exception:
            client.close()
            raise

    def _ensure(self) -> None:
        if self._closed:
            raise RemoteWorkspaceError(410, "remote_connection_closed", "Remote connection has been closed")
        transport = self._client.get_transport() if self._client else None
        if not transport or not transport.is_active() or not transport.is_authenticated():
            self._connect()
        elif self._sftp is not None and self._sftp.get_channel().closed:
            self._connect()
        if self._sftp is None:
            # Subsystem acknowledgement does not honor Channel.settimeout in Paramiko.
            expired = threading.Event()

            def expire():
                expired.set()
                self._client.close()

            timer = threading.Timer(IO_TIMEOUT, expire)
            timer.daemon = True
            timer.start()
            try:
                self._sftp = self._client.open_sftp()
                self._sftp.get_channel().settimeout(IO_TIMEOUT)
            except Exception as exc:
                if expired.is_set():
                    raise RemoteWorkspaceError(504, "remote_timeout", "Opening SFTP timed out") from exc
                raise
            finally:
                timer.cancel()

    @contextmanager
    def _operation(self):
        with self._lock, _remote_errors():
            self._ensure()
            yield self._sftp

    def canonical_root(self, root: str = "") -> str:
        with self._operation() as sftp:
            if root and self.platform == "windows":
                root = _absolute(root, self.platform)
            path = _absolute(sftp.normalize(root or "."), self.platform)
            if self.platform == "windows":
                self._windows_files([path])
            if not stat.S_ISDIR(sftp.stat(path).st_mode):
                raise RemoteWorkspaceError(400, "not_a_directory", "Remote root is not a directory")
            return path

    def _resolve(self, path: str, root: str, *, missing: bool = False) -> str:
        root = _absolute(root, self.platform)
        if not isinstance(path, str) or "\x00" in path:
            raise RemoteWorkspaceError(400, "invalid_path", "Invalid remote path")
        if _absolute(self._sftp.normalize(root), self.platform) != root:
            raise RemoteWorkspaceError(403, "forbidden_path", "Remote root has changed")
        candidate = join_remote_path(root, path, self.platform)
        _inside(root, _absolute(candidate, self.platform))
        if self.platform == "windows":
            self._windows_files([root, candidate], missing=missing)
        try:
            self._sftp.lstat(candidate)
        except OSError as exc:
            if not missing or exc.errno != errno.ENOENT:
                raise
            parent = _absolute(self._sftp.normalize(posixpath.dirname(candidate)), self.platform)
            resolved = posixpath.join(parent, posixpath.basename(candidate))
        else:
            resolved = _absolute(self._sftp.normalize(candidate), self.platform)
        _inside(root, resolved)
        return resolved

    def list_directory(self, path: str = "", *, root: str) -> dict:
        with self._operation() as sftp:
            directory = self._resolve(path, root)
            entries = []
            for index, attrs in enumerate(sftp.listdir_iter(directory, read_aheads=1)):
                if index >= MAX_DIRECTORY_ENTRIES:
                    raise RemoteWorkspaceError(413, "directory_too_large", "Remote directory has too many entries")
                name = attrs.filename
                if name in {"", ".", ".."} or "/" in name or "\x00" in name:
                    continue
                if self.platform == "windows":
                    try:
                        _windows_path(name)
                    except RemoteWorkspaceError:
                        continue
                    if "\\" in name or stat.S_ISLNK(attrs.st_mode):
                        continue
                if stat.S_ISLNK(attrs.st_mode):
                    try:
                        target = self._resolve(posixpath.join(directory, name), root)
                        attrs = sftp.stat(target)
                    except (RemoteWorkspaceError, OSError):
                        continue
                is_dir = stat.S_ISDIR(attrs.st_mode)
                item = {"name": name, "is_dir": is_dir}
                if not is_dir:
                    item["size"] = attrs.st_size
                entries.append(item)
            entries.sort(key=lambda item: (not item["is_dir"], item["name"].lower()))
            return {"working_dir": directory, "entries": entries, "is_virtual_root": False}

    def read_file(self, path: str, root: str, offset: int = 1, limit: int = 0) -> dict:
        """Read a line range; only full content receives a token suitable for editor saves.

        total_lines is None when the read stops before EOF. At most one bounded
        chunk is fetched beyond the requested lines; no tail scan is performed.
        """
        if not isinstance(offset, int) or not isinstance(limit, int) or offset < 1 or limit < 0:
            raise RemoteWorkspaceError(400, "invalid_range", "Invalid line range")
        with self._operation() as sftp:
            resolved = self._resolve(path, root)
            self._check_text_file(sftp.stat(resolved))
            with sftp.open(resolved, "rb") as handle:
                attrs = handle.stat()
                self._check_text_file(attrs)
                digest = hashlib.sha256()
                decoder = codecs.getincrementaldecoder("utf-8-sig")()
                lines, pending, encoding = [], "", "utf-8"
                stop_after = offset - 1 + limit if limit else 0
                try:
                    for chunk, complete in _file_chunks(handle, attrs):
                        if not lines and not pending and chunk.startswith(b"\xef\xbb\xbf"):
                            encoding = "utf-8-sig"
                        digest.update(chunk)
                        text = pending + decoder.decode(chunk, final=complete)
                        if "\x00" in text:
                            raise UnicodeError()
                        parts = text.splitlines(keepends=True)
                        pending = ""
                        if parts and not complete and (
                            not parts[-1].endswith(("\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"))
                            or parts[-1].endswith("\r")
                        ):
                            pending = parts.pop()
                        lines.extend(parts)
                        if stop_after and len(lines) >= stop_after:
                            break
                except UnicodeError as exc:
                    raise RemoteWorkspaceError(400, "unsupported_encoding", "Only UTF-8 text files are supported") from exc
                if _signature(handle.stat()) != _signature(attrs):
                    raise RemoteWorkspaceError(409, "file_version_conflict", "File changed while reading")
            selected = lines[offset - 1:offset - 1 + limit] if limit else lines[offset - 1:]
            full_content = complete and offset == 1 and (not limit or limit >= len(lines))
            return {
                "filename": path, "path": resolved, "mode": "cat", "content": "".join(selected),
                "working_dir": root, "size": attrs.st_size, "file_size_bytes": attrs.st_size,
                "last_modified_ns": "sha256:" + digest.hexdigest() if full_content else "", "encoding": encoding,
                "is_full_content": full_content,
                "total_lines": len(lines) if complete else None, "offset": offset,
            }

    def file_metadata(self, path: str, root: str) -> dict:
        with self._operation() as sftp:
            resolved = self._resolve(path, root)
            attrs = sftp.stat(resolved)
            if not stat.S_ISREG(attrs.st_mode):
                raise RemoteWorkspaceError(400, "not_a_file", "Path is not a regular file")
            # SFTP reports whole-second times only; None when the server sends no times.
            return {"path": resolved, "size": attrs.st_size, "file_size_bytes": attrs.st_size, "mtime": attrs.st_mtime}

    def open_download(
        self,
        path: str,
        root: str,
        *,
        expected_size: int | None = None,
        expected_mtime: int | None = None,
        offset: int = 0,
        length: int | None = None,
    ) -> RemoteDownload:
        """Open bytes ``[offset, offset + length)`` of a file, to its end by default.

        ``expected_size`` and ``expected_mtime`` describe the version the response headers
        announce; any other file raises file_version_conflict before a byte is sent.
        """
        with self._operation() as sftp:
            resolved = self._resolve(path, root)
            attrs = sftp.stat(resolved)
            if not stat.S_ISREG(attrs.st_mode):
                raise RemoteWorkspaceError(400, "not_a_file", "Path is not a regular file")
            if (expected_size is not None and attrs.st_size != expected_size) or (
                expected_mtime is not None and attrs.st_mtime != expected_mtime
            ):
                raise RemoteWorkspaceError(409, "file_version_conflict", "File changed before downloading")
            end = attrs.st_size if length is None else offset + length
            if not 0 <= offset <= end <= attrs.st_size:
                raise RemoteWorkspaceError(416, "range_not_satisfiable", "The requested range is outside the file")
            handle = sftp.open(resolved, "rb")
            try:
                # The path may have been replaced between the stat and the open.
                if _signature(handle.stat()) != _signature(attrs):
                    raise RemoteWorkspaceError(409, "file_version_conflict", "File changed before downloading")
                handle.seek(offset)
            except BaseException:
                with suppress(Exception):
                    handle.close()
                raise
        return RemoteDownload(self._lock, handle, attrs, offset, end)

    def _file_version(self, path: str, attrs) -> str:
        """Hash the current file immediately before replacement, without decoding it."""
        with self._sftp.open(path, "rb") as handle:
            if _signature(handle.stat()) != _signature(attrs):
                raise RemoteWorkspaceError(409, "file_version_conflict", "File changed while saving")
            digest = hashlib.sha256()
            for chunk, _ in _file_chunks(handle, attrs):
                digest.update(chunk)
            if _signature(handle.stat()) != _signature(attrs):
                raise RemoteWorkspaceError(409, "file_version_conflict", "File changed while saving")
            return "sha256:" + digest.hexdigest()

    @staticmethod
    def _check_text_file(attrs) -> None:
        if not stat.S_ISREG(attrs.st_mode):
            raise RemoteWorkspaceError(400, "not_a_file", "Path is not a regular file")
        if attrs.st_size > MAX_TEXT_BYTES:
            raise RemoteWorkspaceError(413, "file_too_large", "Remote text file is too large")

    def _stat_optional(self, path: str):
        try:
            return self._sftp.stat(path)
        except OSError as exc:
            if exc.errno != errno.ENOENT:
                raise
            return None

    def write_file(self, path: str, content: str, root: str, expected_mtime_ns: int | str | None = None,
                   *, encoding: str = "utf-8") -> dict:
        """Save text; expected_mtime_ns must be a full read's opaque content token.

        None requests an unconditional save. Empty, timestamp, and stale tokens
        fail with file_version_conflict. Remote mtimes are never synthesized.
        """
        return self._write_file(path, content, root, expected_mtime_ns, encoding=encoding)

    def create_file(self, path: str, content: str = "", *, root: str) -> dict:
        return self._write_file(path, content, root, None, create_only=True)

    def upload_file(self, path: str, data: bytes, *, root: str) -> dict:
        """Atomically save uploaded bytes with the same path and platform checks as text edits."""
        return self._write_bytes(path, data, root, None)

    def _write_file(self, path, content, root, expected_mtime_ns, *, encoding="utf-8", create_only=False):
        if not isinstance(content, str) or "\x00" in content or encoding not in {"utf-8", "utf-8-sig"}:
            raise RemoteWorkspaceError(400, "unsupported_encoding", "Only UTF-8 text files are supported")
        try:
            raw = content.encode(encoding)
        except UnicodeError as exc:
            raise RemoteWorkspaceError(400, "unsupported_encoding", "Content is not valid UTF-8 text") from exc
        if len(raw) > MAX_TEXT_BYTES:
            raise RemoteWorkspaceError(413, "file_too_large", "Remote text file is too large")
        return self._write_bytes(path, raw, root, expected_mtime_ns, encoding=encoding, create_only=create_only)

    def _write_bytes(self, path, raw, root, expected_mtime_ns, *, encoding=None, create_only=False):
        with self._operation() as sftp:
            resolved = self._resolve(path, root, missing=True)
            previous = self._stat_optional(resolved)
            if create_only and previous is not None:
                raise RemoteWorkspaceError(409, "path_exists", "Path already exists")
            if previous is not None:
                if not stat.S_ISREG(previous.st_mode):
                    raise RemoteWorkspaceError(400, "not_a_file", "Path is not a regular file")
                if encoding is not None:
                    self._check_text_file(previous)
            if expected_mtime_ns is not None and (
                previous is None or not isinstance(expected_mtime_ns, str)
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_mtime_ns)
            ):
                raise RemoteWorkspaceError(409, "file_version_conflict", "Fully reopen the file before saving")
            temporary = posixpath.join(posixpath.dirname(resolved), ".orbit-" + uuid.uuid4().hex + ".tmp")
            created = False
            windows_commit_started = False
            try:
                with sftp.open(temporary, "wx") as handle:
                    created = True
                    if self.platform == "windows":
                        self._windows_files([root, resolved], missing=previous is None,
                                            action="prepare", temporary=temporary, exists=previous is not None)
                    else:
                        handle.chmod(stat.S_IMODE(previous.st_mode) if previous else 0o600)
                    handle.write(raw)
                    handle.flush()
                if self._resolve(path, root, missing=True) != resolved or _signature(self._stat_optional(resolved)) != _signature(previous):
                    raise RemoteWorkspaceError(409, "file_version_conflict", "File changed while saving")
                if expected_mtime_ns is not None and self._file_version(resolved, previous) != expected_mtime_ns:
                    raise RemoteWorkspaceError(409, "file_version_conflict", "File content has changed; reopen it before saving")
                if self.platform == "windows":
                    windows_commit_started = True
                    self._windows_files([root, resolved], missing=previous is None, action="commit",
                                        temporary=temporary, exists=previous is not None, version=expected_mtime_ns)
                elif previous is None:
                    sftp.rename(temporary, resolved)  # Standard SFTP rename refuses overwrite.
                else:
                    try:
                        sftp.posix_rename(temporary, resolved)
                    except OSError as exc:
                        if exc.errno in {errno.EOPNOTSUPP, errno.ENOSYS} or str(exc).lower() in {"operation unsupported", "operation not supported"}:
                            raise RemoteWorkspaceError(501, "atomic_replace_unsupported", "Server does not support atomic replacement") from exc
                        raise
                created = False
                return {"path": path, "size": len(raw), "file_size_bytes": len(raw),
                        "last_modified_ns": _version(raw), **({"encoding": encoding} if encoding is not None else {})}
            except RemoteWorkspaceError as exc:
                if windows_commit_started:
                    exc.data.update({"temporary_path": temporary, "backup_path": temporary + ".bak"})
                    exc.message += "; staged files and any backup are retained for recovery"
                raise
            finally:
                if created and not windows_commit_started:
                    with suppress(OSError, EOFError, paramiko.SSHException):
                        sftp.remove(temporary)

    def mkdir(self, path: str, *, root: str) -> dict:
        with self._operation() as sftp:
            resolved = self._resolve(path, root, missing=True)
            if self._stat_optional(resolved) is not None:
                raise RemoteWorkspaceError(409, "path_exists", "Path already exists")
            try:
                sftp.mkdir(resolved)
            except OSError:
                # Some SFTP servers report an existing directory as a generic
                # failure without an errno. Re-check after a possible race so
                # callers can handle the stable path_exists contract.
                if self._stat_optional(resolved) is not None:
                    raise RemoteWorkspaceError(409, "path_exists", "Path already exists")
                raise
            return {"path": resolved, "name": posixpath.basename(resolved), "working_dir": root}

    def _lstat_optional(self, path: str):
        try:
            return self._sftp.lstat(path)
        except OSError as exc:
            if exc.errno != errno.ENOENT:
                raise
            return None

    def _resolve_entry(self, path: str, root: str) -> tuple[str, Any]:
        """Return an existing entry strictly below root and its lstat attributes.

        Only the parent directories are canonicalized, so a final symlink is the
        entry itself: rename, move and delete act on the link, never its target.
        """
        root = _absolute(root, self.platform)
        if not isinstance(path, str) or "\x00" in path:
            raise RemoteWorkspaceError(400, "invalid_path", "Invalid remote path")
        if _absolute(self._sftp.normalize(root), self.platform) != root:
            raise RemoteWorkspaceError(403, "forbidden_path", "Remote root has changed")
        candidate = join_remote_path(root, path, self.platform).rstrip("/") or "/"
        name = posixpath.basename(candidate)
        if name in {"", ".", ".."} or _absolute(candidate, self.platform) == root:
            raise RemoteWorkspaceError(400, "invalid_path", "Choose a file or folder inside the remote workspace")
        _inside(root, _absolute(candidate, self.platform))
        if self.platform == "windows":
            self._windows_files([root, candidate])
        resolved = posixpath.join(_absolute(self._sftp.normalize(posixpath.dirname(candidate)), self.platform), name)
        _inside(root, resolved)
        if resolved == root:
            raise RemoteWorkspaceError(400, "invalid_path", "Choose a file or folder inside the remote workspace")
        return resolved, self._sftp.lstat(resolved)

    def _run_file_command(self, root: str, *, posix: str = "", windows_script: str = "") -> dict:
        """Run one file mutation on a new exec channel outside the SFTP lock; never retried."""
        channel, _directory = self._open_channel(root, FILE_COMMAND_TIMEOUT)
        try:
            if self.platform == "windows":
                result = self._run_channel(channel, windows.STDIN_COMMAND, FILE_COMMAND_TIMEOUT, 65536,
                                           windows_script.encode("utf-8"))
            else:
                result = self._run_channel(channel, "exec /bin/sh -c " + shlex.quote("LC_ALL=C; export LC_ALL\n" + posix),
                                           FILE_COMMAND_TIMEOUT, 65536)
        except RemoteWorkspaceError as exc:
            if exc.code not in {"remote_timeout", "remote_disconnected"}:
                raise
            raise RemoteWorkspaceError(
                exc.status, exc.code,
                "The remote file operation did not report completion and may be partly done; refresh before retrying",
                {**exc.data, "refresh_required": True},
            ) from exc
        if self.platform == "windows":
            _raise_windows_failure(result)
        return result

    def delete_path(self, path: str, *, root: str, confirm_readonly: bool = False) -> dict:
        """Delete one entry below root; folders are removed recursively on the remote host.

        A symlink is removed itself. A folder delete that fails or times out may have
        removed part of the folder. On Windows, read-only entries (for example Git
        objects) require confirm_readonly, as local Windows deletes do.
        """
        root = _absolute(root, self.platform)
        with self._operation() as sftp:
            resolved, attrs = self._resolve_entry(path, root)
            is_directory = stat.S_ISDIR(attrs.st_mode)
            if self.platform != "windows" and not is_directory:
                sftp.remove(resolved)
                return {"path": resolved, "deleted_type": "file"}
        deleted_type = "directory" if is_directory else "file"
        if self.platform == "windows":
            try:
                self._run_file_command(root, windows_script=windows.file_script(
                    [root, resolved], action="delete", confirm_readonly=confirm_readonly,
                ))
            except RemoteWorkspaceError as exc:
                if exc.code == "readonly_confirmation_required":
                    exc.data["deleted_type"] = deleted_type
                raise
        else:
            parent, name = posixpath.split(resolved)
            # Enter the checked parent physically so a symlink swapped in since is not followed.
            result = self._run_file_command(root, posix=(
                f"cd -P {shlex.quote(parent)} || {{ [ -e {shlex.quote(parent)} ] && exit 5; exit 3; }}\n"
                f'[ "$(pwd -P)" = {shlex.quote(parent)} ] || exit 4\n'
                f"rm -rf -- {shlex.quote('./' + name)}"
            ))
            if result["returncode"] == 3:
                raise RemoteWorkspaceError(404, "path_not_found", "The folder no longer exists")
            if result["returncode"] == 4:
                raise RemoteWorkspaceError(409, "file_version_conflict", "The folder moved before it was deleted; nothing was deleted")
            if result["returncode"] == 5:
                raise RemoteWorkspaceError(403, "permission_denied", "The parent folder cannot be entered; nothing was deleted")
            if result["returncode"]:
                raise _command_failure(result, "The folder was not fully deleted")
        return {"path": resolved, "deleted_type": deleted_type}

    def _rename_entry(self, source: str, target: str, root: str) -> dict:
        if self.platform == "windows":
            self._windows_files([root, target], missing=True)
        if self._lstat_optional(target) is not None:
            raise RemoteWorkspaceError(409, "path_exists", "Path already exists")
        try:
            self._sftp.rename(source, target)  # Standard SFTP rename refuses overwrite.
        except OSError:
            if self._lstat_optional(target) is not None and self._lstat_optional(source) is not None:
                raise RemoteWorkspaceError(409, "path_exists", "Path already exists") from None
            raise
        return {"old_path": source, "path": target}

    def rename_path(self, path: str, new_name: str, *, root: str) -> dict:
        """Rename an entry inside its directory; an existing name is never overwritten."""
        if (not isinstance(new_name, str) or new_name in {"", ".", ".."} or "/" in new_name or "\x00" in new_name
                or (self.platform == "windows" and "\\" in new_name)):
            raise RemoteWorkspaceError(400, "invalid_filename", "Invalid file or folder name")
        root = _absolute(root, self.platform)
        with self._operation():
            source, _attrs = self._resolve_entry(path, root)
            target = join_remote_path(posixpath.dirname(source), new_name, self.platform)
            _inside(root, target)
            return self._rename_entry(source, target, root)

    def move_path(self, path: str, target_directory: str, *, root: str) -> dict:
        """Move an entry into another directory below root; an existing name is never overwritten."""
        root = _absolute(root, self.platform)
        with self._operation() as sftp:
            source, attrs = self._resolve_entry(path, root)
            directory = self._resolve(target_directory, root)
            if not stat.S_ISDIR(sftp.stat(directory).st_mode):
                raise RemoteWorkspaceError(400, "not_a_directory", "The move target is not a folder")
            if stat.S_ISDIR(attrs.st_mode) and same_or_below(directory, source, self.platform):
                raise RemoteWorkspaceError(400, "invalid_move_target", "A folder cannot be moved into itself or its subfolders")
            target = posixpath.join(directory, posixpath.basename(source))
            if _same_path(target, source, self.platform):
                raise RemoteWorkspaceError(400, "same_move_target", "The entry is already in that folder")
            return self._rename_entry(source, target, root)

    def copy_file(self, path: str, *, root: str) -> dict:
        """Copy a regular file beside itself as "<name> 副本", matching local copies.

        The bytes are copied on the remote host. POSIX stages the copy under a unique
        name and publishes it with a non-overwriting SFTP rename.
        """
        root = _absolute(root, self.platform)
        with self._operation() as sftp:
            source = self._resolve(path, root)
            if not stat.S_ISREG(sftp.stat(source).st_mode):
                raise RemoteWorkspaceError(400, "not_a_file", "Only files can be copied")
            directory = posixpath.dirname(source)
            stem, suffix = posixpath.splitext(posixpath.basename(source))
            for attempt in range(1, MAX_COPY_NAME_ATTEMPTS + 1):
                name = f"{stem} 副本{suffix}" if attempt == 1 else f"{stem} 副本 {attempt}{suffix}"
                target = join_remote_path(directory, name, self.platform)
                if self._lstat_optional(target) is None:
                    break
            else:
                raise RemoteWorkspaceError(409, "path_exists", "Too many copies of this file already exist")
        if self.platform == "windows":
            self._run_file_command(root, windows_script=windows.file_script(
                [root, source], action="copy", destination=target,
            ))
        else:
            staged = posixpath.join(directory, ".orbit-" + uuid.uuid4().hex + ".tmp")
            try:
                result = self._run_file_command(root, posix=f"cp -p -- {shlex.quote(source)} {shlex.quote(staged)}")
                if result["returncode"]:
                    raise _command_failure(result, "The file was not copied")
                with self._operation():
                    self._rename_entry(staged, target, root)
                staged = ""
            finally:
                if staged:
                    with suppress(Exception), self._operation() as sftp:
                        sftp.remove(staged)
        with self._operation() as sftp:
            size = sftp.stat(target).st_size
        return {"source_path": source, "path": target, "size": size, "file_size_bytes": size, "last_modified_ns": ""}

    def _reusable_exec_root(self, root: str) -> tuple[str, Any] | None:
        """Return a directory validated for root on the live session, if still fresh.

        Read without the SFTP lock so read-only commands neither repeat the four
        SFTP round trips of validation nor queue behind a long file transfer.
        """
        entry = self._exec_roots.get(root)
        if entry is None or self._closed:
            return None
        directory, expires_at, transport, generation = entry
        client = self._client
        if (generation != self._generation or time.monotonic() >= expires_at or client is None
                or client.get_transport() is not transport or not transport.is_active()):
            return None
        return directory, transport

    def _open_channel(self, root: str, timeout: float, *, reuse_validated_root: bool = False):
        channel_timeout = min(timeout, IO_TIMEOUT)
        reusable = self._reusable_exec_root(root) if reuse_validated_root else None
        if reusable is not None:
            directory, transport = reusable
            with _remote_errors():
                channel = transport.open_session(timeout=channel_timeout)
                channel.settimeout(channel_timeout)
            return channel, directory
        with self._operation() as sftp:
            directory = self._resolve("", root)
            if not stat.S_ISDIR(sftp.stat(directory).st_mode):
                raise RemoteWorkspaceError(400, "not_a_directory", "Remote root is not a directory")
            transport = self._client.get_transport()
            channel = transport.open_session(timeout=channel_timeout)
            channel.settimeout(channel_timeout)
            self._exec_roots[root] = (
                directory, time.monotonic() + EXEC_ROOT_REUSE_SECONDS, transport, self._generation,
            )
            return channel, directory

    def execute(self, command: str, root: str, timeout: float = 60, max_output: int = 65536, *,
                reuse_validated_root: bool = False) -> dict:
        """Run command in root on a new exec channel.

        reuse_validated_root lets read-only callers skip revalidating a root this
        SSH session validated within EXEC_ROOT_REUSE_SECONDS; mutations and
        other callers keep validating on every call.
        """
        if not isinstance(command, str) or not command.strip() or "\x00" in command:
            raise RemoteWorkspaceError(400, "invalid_command", "Command is required")
        if not isinstance(timeout, (int, float)) or not 0 < timeout <= 3600:
            raise RemoteWorkspaceError(400, "invalid_timeout", "Timeout must be between 0 and 3600 seconds")
        if not isinstance(max_output, int) or not 0 < max_output <= MAX_COMMAND_OUTPUT:
            raise RemoteWorkspaceError(400, "invalid_output_limit", "Invalid command output limit")
        channel, directory = self._open_channel(root, timeout, reuse_validated_root=reuse_validated_root)
        if self.platform == "windows":
            script = windows.command_script(command, directory).encode("utf-8")
            return self._run_channel(channel, windows.STDIN_COMMAND, timeout, max_output, script)
        return self._run_channel(channel, f"cd {shlex.quote(directory)} && exec /bin/sh -c {shlex.quote(command)}", timeout, max_output)

    def _run_channel(self, channel, command: str, timeout: float, max_output: int, stdin: bytes | None = None) -> dict:
        channel.settimeout(min(timeout, IO_TIMEOUT))
        expired = threading.Event()

        def expire():
            expired.set()
            channel.close()

        timer = threading.Timer(timeout, expire)
        timer.daemon = True
        timer.start()
        output = [bytearray(), bytearray()]
        truncated = False
        try:
            with _remote_errors():
                channel.exec_command(command)
                if stdin is not None:
                    channel.sendall(stdin)
                channel.shutdown_write()
                while True:
                    received = False
                    for index, (ready, receive) in enumerate(((channel.recv_ready, channel.recv), (channel.recv_stderr_ready, channel.recv_stderr))):
                        if ready():
                            chunk = receive(4096)
                            remaining = max_output - sum(map(len, output))
                            output[index].extend(chunk[:remaining])
                            truncated |= len(chunk) > remaining
                            received = True
                    if expired.is_set():
                        raise RemoteWorkspaceError(504, "remote_timeout", "Remote command timed out")
                    if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                        returncode = channel.recv_exit_status()
                        if returncode == -1:
                            raise RemoteWorkspaceError(502, "remote_disconnected", "Command ended without an exit status; it was not retried")
                        return {"stdout": output[0].decode("utf-8", errors="replace"),
                                "stderr": output[1].decode("utf-8", errors="replace"),
                                "returncode": returncode, "output_truncated": truncated}
                    if not received:
                        expired.wait(0.01)
        except Exception as exc:
            if expired.is_set():
                raise RemoteWorkspaceError(504, "remote_timeout", "Remote command timed out", {
                    "stdout": output[0].decode("utf-8", errors="replace"),
                    "stderr": output[1].decode("utf-8", errors="replace"),
                }) from exc
            raise
        finally:
            timer.cancel()
            channel.close()

    def open_terminal(self, root: str, cols: int = 120, rows: int = 40) -> RemoteTerminal:
        channel, directory = self._open_channel(root, IO_TIMEOUT)
        timer = threading.Timer(IO_TIMEOUT, channel.close)
        timer.daemon = True
        timer.start()
        try:
            with _remote_errors():
                channel.get_pty(term="xterm-256color", width=max(2, int(cols)), height=max(2, int(rows)))
                command = windows.terminal_command(directory) if self.platform == "windows" else f'cd {shlex.quote(directory)} && exec "${{SHELL:-/bin/sh}}" -l'
                channel.exec_command(command)
                return RemoteTerminal(channel)
        except Exception:
            channel.close()
            raise
        finally:
            timer.cancel()


class RemoteTerminal:
    """Process interface for PtyWrapper(..., is_pty=True, read_timeout_supported=True)."""

    pid = 0

    def __init__(self, channel):
        self._channel = channel
        self._write_lock = threading.Lock()
        self._closed = threading.Event()

    def read(self, timeout: int = 1000) -> bytes:
        deadline = time.monotonic() + max(0, timeout) / 1000
        while not self._closed.is_set():
            if self._channel.recv_ready():
                try:
                    return self._channel.recv(4096)
                except (OSError, EOFError):
                    return b""
            if not self.isalive() or time.monotonic() >= deadline:
                break
            self._closed.wait(min(0.01, max(0, deadline - time.monotonic())))
        return b""

    def write(self, data: str) -> None:
        with self._write_lock, _remote_errors():
            self._channel.sendall(data.encode("utf-8"))

    def resize(self, cols: int, rows: int) -> None:
        with _remote_errors():
            self._channel.resize_pty(width=max(2, int(cols)), height=max(2, int(rows)))

    def isalive(self) -> bool:
        return not self._closed.is_set() and not self._channel.closed and not self._channel.exit_status_ready()

    def terminate(self) -> None:
        self.close()

    def close(self) -> None:
        self._closed.set()
        self._channel.close()


class RemoteWorkspaceService:
    def __init__(self):
        self._lock = threading.RLock()
        self._connections: dict[str, RemoteConnection] = {}
        self._owners: dict[str, int] = {}
        self._roots: dict[str, set[str]] = {}
        self._generation = 0
        self._credentials = SSHCredentialStore()

    def connect(self, owner_id: int, payload: dict, *, connection_id: str = "") -> dict:
        """Create an owned draft, or reauthenticate an API-authorized persisted config.

        The connection_id keyword is reserved for callers that already authorized
        access to the saved profile; it is not taken from untrusted draft payloads.
        """
        if not isinstance(owner_id, int) or isinstance(owner_id, bool):
            _invalid("Invalid owner ID")
        config = _config(payload, verified=bool(connection_id))
        for field in ("remember_password", "use_saved_password", "replace_host_key"):
            if field in payload and not isinstance(payload[field], bool):
                _invalid(f"Invalid {field}")
        replace_host_key = payload.get("replace_host_key") is True
        if replace_host_key and not connection_id:
            _invalid("Replacing a host key requires an authorized connection")
        if connection_id and config["connection_id"] != connection_id:
            _invalid("Reauthentication requires the saved connection configuration")
        config["connection_id"] = connection_id or uuid.uuid4().hex
        pool_id = config["connection_id"]
        secrets = {}
        for key in ("password", "passphrase"):
            value = payload.get(key)
            if value is not None and not isinstance(value, str):
                _invalid(f"Invalid {key}")
            secrets[key] = value
        with self._lock:
            existing = self._connections.get(pool_id)
            generation = self._generation
            changed_identity = [
                key for key in _IDENTITY_FIELDS
                if existing and existing.config.get(key) != config.get(key)
            ]
            if existing and (
                (changed_identity and not (replace_host_key and changed_identity == ["host_key_fingerprint"]))
                or config["root"] not in self._roots[pool_id]
            ):
                raise RemoteWorkspaceError(409, "remote_connection_mismatch", "Cannot change a saved connection identity or root")
        if payload.get("use_saved_password") and not secrets["password"]:
            # A draft's submitted ID never authorizes access to stored credentials.
            secrets["password"] = self._credentials.get(config) if connection_id else None
            if secrets["password"] is None:
                raise RemoteWorkspaceError(401, "remote_auth_required", "Saved SSH password is unavailable; enter your password")
        connection = RemoteConnection(config, **secrets)
        try:
            root = connection.canonical_root(config["root"])
            if connection_id and root != config["root"]:
                raise RemoteWorkspaceError(409, "remote_connection_mismatch", "Saved remote root has changed")
            connection.config["root"] = root
            public = normalize_remote_workspace(connection.config)
            with self._lock:
                if generation != self._generation or self._connections.get(pool_id) is not existing:
                    raise RemoteWorkspaceError(409, "remote_connection_changed", "Connection changed during authentication; reconnect again")
                try:
                    if payload.get("remember_password") is True and secrets["password"]:
                        self._credentials.save(public, secrets["password"])
                    elif payload.get("remember_password") is False:
                        self._credentials.delete(public)
                except (OSError, ValueError) as exc:
                    raise RemoteWorkspaceError(500, "remote_credentials_unavailable", "Unable to update saved SSH password") from exc
                self._connections[pool_id] = connection
                self._roots.setdefault(pool_id, set()).add(root)
                if not connection_id:
                    self._owners[pool_id] = owner_id
        except Exception:
            connection.close()
            raise
        if existing:
            existing.close()
        return public

    def connection_config(self, connection_id: str, owner_id: int) -> dict:
        with self._lock:
            if connection_id not in self._owners or self._owners[connection_id] != owner_id:
                raise RemoteWorkspaceError(404, "remote_connection_not_found", "Remote connection not found")
            return dict(self._connections[connection_id].config)

    def bind_root(self, config: dict, root: str) -> dict:
        public = normalize_remote_workspace(config)
        if not public:
            _invalid("Remote workspace is required")
        root = _string(root, "root", required=True)
        _absolute(root, public.get("platform", "posix"))
        connection = self.get(public)
        public["root"] = connection.canonical_root(root)
        with self._lock:
            if self._connections.get(public["connection_id"]) is not connection:
                raise RemoteWorkspaceError(409, "remote_connection_changed", "Connection changed while binding the root")
            self._roots[public["connection_id"]].add(public["root"])
        return public

    def get(self, config: dict) -> RemoteConnection:
        """Accept an authorized persisted config. Draft callers must use connection_config first."""
        public = normalize_remote_workspace(config)
        if not public:
            _invalid("Remote workspace is required")
        with self._lock:
            connection = self._connections.get(public["connection_id"])
            if connection is None:
                connection = RemoteConnection(public, password=self._credentials.get(public))
                self._connections[public["connection_id"]] = connection
            elif any(connection.config.get(key) != public.get(key) for key in _IDENTITY_FIELDS):
                raise RemoteWorkspaceError(409, "remote_connection_mismatch", "Connection identity does not match its saved configuration")
            self._roots.setdefault(public["connection_id"], set()).add(public["root"])
            return connection

    def credentials_status(self, config: dict) -> dict:
        """Accept an authorized persisted config and expose availability only."""
        public = normalize_remote_workspace(config)
        if not public:
            _invalid("Remote workspace is required")
        return {"password_saved": self._credentials.get(public) is not None}

    def connection_status(self, config: dict) -> str:
        public = normalize_remote_workspace(config)
        if not public:
            return "disconnected"
        with self._lock:
            connection = self._connections.get(public["connection_id"])
        return "connected" if connection is None or connection.is_connected() else "disconnected"

    def close_all(self) -> None:
        with self._lock:
            connections = list(self._connections.values())
            self._connections.clear()
            self._owners.clear()
            self._roots.clear()
            self._generation += 1
        for connection in connections:
            connection.close()


_service = RemoteWorkspaceService()


def get_remote_workspace_service() -> RemoteWorkspaceService:
    return _service
