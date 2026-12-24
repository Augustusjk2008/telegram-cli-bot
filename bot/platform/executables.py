"""Executable resolution and invocation helpers."""

import os
import shutil
import stat
from typing import Optional


_WINDOWS_DSH_CLI_RELATIVE = os.path.join("resources", "runtime", "cli", "bin", "dsh.cmd")
_WINDOWS_OPENCODE_CLI_RELATIVE = os.path.join("resources", "opencode-cli.exe")
# Where the vendors' own installers put a program, which need not be on ``PATH``.
_WINDOWS_NATIVE_PROGRAMS = {
    "agy": ("LOCALAPPDATA", os.path.join("agy", "bin", "agy.exe")),
    "claude": ("USERPROFILE", os.path.join(".local", "bin", "claude.exe")),
    "codex": ("LOCALAPPDATA", os.path.join("Programs", "OpenAI", "Codex", "bin", "codex.exe")),
}
# What to do about an agent that ``resolve_cli_executable`` does not find.
MISSING_CLI_HINT = "可在「管理中心 → 智能体接入」中安装，也可填写可执行名或完整路径，例如 Windows 可能需要 claude.cmd"
_BARE_OPENCODE_NAMES = frozenset({
    "opencode",
    "opencode.exe",
    "opencode.cmd",
    "opencode.bat",
    "opencode-cli",
    "opencode-cli.exe",
})


def resolve_cli_executable(cli_path: str, working_dir: Optional[str] = None) -> Optional[str]:
    path = (cli_path or "").strip().strip('"').strip("'")
    if not path:
        return None

    def _existing_file(candidate: str) -> Optional[str]:
        if os.path.isfile(candidate):
            return os.path.abspath(candidate)
        return None

    if os.path.isabs(path):
        found = _existing_file(path)
        if found:
            return found

    if any(sep in path for sep in ("/", "\\")):
        candidates = []
        if working_dir:
            candidates.append(os.path.join(working_dir, path))
        candidates.append(path)
        for candidate in candidates:
            found = _existing_file(os.path.abspath(os.path.expanduser(candidate)))
            if found:
                return found

    is_bare_opencode = not any(sep in path for sep in ("/", "\\")) and path.lower() in _BARE_OPENCODE_NAMES

    def _accept(candidate: Optional[str]) -> Optional[str]:
        if not candidate:
            return None
        if is_bare_opencode:
            from bot.opencode_cli import is_usable_opencode_v2_candidate

            return candidate if is_usable_opencode_v2_candidate(candidate) else None
        return candidate

    found = _accept(shutil.which(path))
    if found:
        return found

    if os.name != "nt" and not any(sep in path for sep in ("/", "\\")):
        for bin_dir in _iter_posix_user_bin_dirs():
            found = _accept(_existing_file(os.path.join(bin_dir, path)))
            if found:
                return found
        if is_bare_opencode:
            for candidate in _iter_posix_opencode_candidates():
                found = _accept(_existing_file(candidate))
                if found:
                    return found

    if os.name == "nt" and not os.path.splitext(path)[1]:
        for ext in (".cmd", ".bat", ".exe", ".com"):
            found = _accept(shutil.which(path + ext))
            if found:
                return found

    if os.name == "nt" and not any(sep in path for sep in ("/", "\\")):
        appdata = os.getenv("APPDATA")
        userprofile = os.getenv("USERPROFILE")
        npm_dirs: list[str] = []
        if appdata:
            npm_dirs.append(os.path.join(appdata, "npm"))
        if userprofile:
            npm_dirs.append(os.path.join(userprofile, "AppData", "Roaming", "npm"))

        seen: set[str] = set()
        npm_dirs = [item for item in npm_dirs if not (item in seen or seen.add(item))]

        if os.path.splitext(path)[1]:
            names = [path]
        else:
            names = [path + ext for ext in (".cmd", ".bat", ".exe", ".com", ".ps1")]

        for npm_dir in npm_dirs:
            for name in names:
                found = _accept(_existing_file(os.path.join(npm_dir, name)))
                if found:
                    return found

        if path.lower() in _WINDOWS_NATIVE_PROGRAMS:
            variable, relative = _WINDOWS_NATIVE_PROGRAMS[path.lower()]
            root = os.getenv(variable)
            found = _existing_file(os.path.join(root, relative)) if root else None
            if found:
                return found

        if path.lower() == "dsh":
            for candidate in _iter_windows_dsh_candidates():
                found = _existing_file(candidate)
                if found:
                    return found

        if is_bare_opencode:
            for candidate in _iter_windows_opencode_candidates():
                found = _accept(_existing_file(candidate))
                if found:
                    return found

    return None


def _get_home_for_user(username: str) -> Optional[str]:
    if not username:
        return None
    try:
        import pwd

        return pwd.getpwnam(username).pw_dir
    except (ImportError, KeyError, OSError):
        candidate = os.path.join("/home", username)
        if os.path.isdir(candidate):
            return candidate
    return None


def _iter_posix_user_bin_dirs() -> list[str]:
    homes: list[str] = []
    current_home = os.path.expanduser("~")
    if current_home and current_home != "~":
        homes.append(current_home)

    sudo_user = os.environ.get("SUDO_USER", "").strip()
    if sudo_user and sudo_user != "root":
        sudo_home = _get_home_for_user(sudo_user)
        if sudo_home:
            homes.append(sudo_home)

    dirs: list[str] = [
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    for home in homes:
        dirs.extend(
            [
                os.path.join(home, ".local", "bin"),
                os.path.join(home, ".npm-global", "bin"),
                os.path.join(home, ".cargo", "bin"),
                os.path.join(home, ".bun", "bin"),
            ]
        )
        nvm_root = os.path.join(home, ".nvm", "versions", "node")
        try:
            node_versions = sorted(os.listdir(nvm_root), reverse=True)
        except OSError:
            node_versions = []
        dirs.extend(os.path.join(nvm_root, version, "bin") for version in node_versions)

    seen: set[str] = set()
    return [item for item in dirs if item and not (item in seen or seen.add(item))]


def is_searched_for_executables(folder: str) -> bool:
    """Whether ``resolve_cli_executable`` finds a program by its bare name in this folder."""
    searched = os.get_exec_path()
    if os.name != "nt":
        searched += _iter_posix_user_bin_dirs()
    elif os.environ.get("APPDATA"):
        searched.append(os.path.join(os.environ["APPDATA"], "npm"))
    return os.path.normcase(os.path.abspath(folder)) in {os.path.normcase(os.path.abspath(item)) for item in searched if item}


def _iter_windows_dsh_candidates() -> list[str]:
    """Return Desktop-installed dsh wrappers after PATH/npm resolution."""
    roots: list[str] = []
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        roots.extend(
            os.path.join(local_app_data, "Programs", name)
            for name in ("DeepSeek Harness", "dsh")
        )
        roots.extend(
            os.path.join(local_app_data, name)
            for name in ("DeepSeek Harness", "dsh")
        )

    try:
        import winreg
    except ImportError:
        winreg = None

    if winreg is not None:
        registry_paths = (
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
            r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        )
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for registry_path in registry_paths:
                try:
                    with winreg.OpenKey(hive, registry_path) as uninstall_key:
                        index = 0
                        while True:
                            try:
                                subkey_name = winreg.EnumKey(uninstall_key, index)
                            except OSError:
                                break
                            index += 1
                            try:
                                with winreg.OpenKey(uninstall_key, subkey_name) as entry:
                                    display_name = str(winreg.QueryValueEx(entry, "DisplayName")[0] or "")
                                    install_location = str(
                                        winreg.QueryValueEx(entry, "InstallLocation")[0] or ""
                                    ).strip().strip('"')
                            except OSError:
                                continue
                            if install_location and (
                                "deepseek harness" in display_name.lower()
                                or display_name.strip().lower() == "dsh"
                            ):
                                roots.append(install_location)
                except OSError:
                    continue

    candidates = [os.path.join(root, _WINDOWS_DSH_CLI_RELATIVE) for root in roots if root]
    seen: set[str] = set()
    return [item for item in candidates if not (item.casefold() in seen or seen.add(item.casefold()))]


def _iter_posix_opencode_candidates() -> list[str]:
    candidates: list[str] = []
    home = os.path.expanduser("~")
    if home and home != "~":
        candidates.extend([
            os.path.join(home, ".opencode", "bin", "opencode"),
            os.path.join(home, ".cache", "opencode", "bin", "opencode"),
        ])
    candidates.extend([
        "/Applications/OpenCode.app/Contents/Resources/opencode-cli",
        "/Applications/OpenCode.app/Contents/MacOS/opencode-cli",
    ])
    return candidates


def _iter_windows_opencode_candidates() -> list[str]:
    """Return user/Desktop-installed OpenCode V2 executables on Windows."""
    candidates: list[str] = []
    userprofile = os.environ.get("USERPROFILE", "").strip()
    if userprofile:
        candidates.extend([
            os.path.join(userprofile, ".opencode", "bin", "opencode.exe"),
            os.path.join(userprofile, ".cache", "opencode", "bin", "opencode.exe"),
            os.path.join(userprofile, ".bun", "bin", "opencode.exe"),
        ])

    roots: list[str] = []
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        for folder in ("ai.opencode.desktop", "OpenCode"):
            roots.append(os.path.join(local_app_data, "Programs", folder))
            roots.append(os.path.join(local_app_data, folder))
    program_files = os.environ.get("ProgramFiles", "").strip()
    if program_files:
        for folder in ("ai.opencode.desktop", "OpenCode"):
            roots.append(os.path.join(program_files, folder))

    try:
        import winreg
    except ImportError:
        winreg = None

    if winreg is not None:
        registry_paths = (
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
            r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        )
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for registry_path in registry_paths:
                try:
                    with winreg.OpenKey(hive, registry_path) as uninstall_key:
                        index = 0
                        while True:
                            try:
                                subkey_name = winreg.EnumKey(uninstall_key, index)
                            except OSError:
                                break
                            index += 1
                            try:
                                with winreg.OpenKey(uninstall_key, subkey_name) as entry:
                                    display_name = str(winreg.QueryValueEx(entry, "DisplayName")[0] or "")
                                    install_location = str(
                                        winreg.QueryValueEx(entry, "InstallLocation")[0] or ""
                                    ).strip().strip('"')
                            except OSError:
                                continue
                            if install_location and "opencode" in display_name.lower():
                                roots.append(install_location)
                except OSError:
                    continue

    for root in roots:
        if root:
            candidates.append(os.path.join(root, _WINDOWS_OPENCODE_CLI_RELATIVE))
            candidates.append(os.path.join(root, "opencode.exe"))

    seen: set[str] = set()
    return [item for item in candidates if not (item.casefold() in seen or seen.add(item.casefold()))]


def build_executable_invocation(resolved_path: str) -> list[str]:
    ext = os.path.splitext(resolved_path)[1].lower()
    if os.name == "nt" and ext == ".ps1":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", resolved_path]
    if os.name == "nt" and ext in {".cmd", ".bat"}:
        # The @ prefix keeps cmd /c from stripping quotes around the batch path.
        return ["cmd.exe", "/d", "/c", "@", resolved_path]
    if os.name != "nt" and not _has_posix_execute_bit(resolved_path):
        return ["bash", resolved_path]
    return [resolved_path]


def _has_posix_execute_bit(path: str) -> bool:
    try:
        mode = os.stat(path).st_mode
    except OSError:
        return True
    return bool(mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
