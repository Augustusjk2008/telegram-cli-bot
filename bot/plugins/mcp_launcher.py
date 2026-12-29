"""Run one MCP server of a plugin: ``python mcp_launcher.py <plugin.json> <server id>``.

Codex starts this file outside its sandbox, with the chat's workspace as the working
directory. Nothing may be imported from that workspace, nor from this directory, whose
module names (``protocol``, ``runtime``, ...) a plugin's packages may have as well.
"""

import os
import sys

if __name__ == "__main__":
    _here = os.path.dirname(os.path.realpath(__file__))
    sys.path[:] = [path for path in sys.path if path and os.path.realpath(path) != _here]

import json
import runpy
import site


def _add_dependencies(directory: str) -> None:
    """Put the packages the plugin market installed where ``PLUGIN_PYTHON_BOOTSTRAP`` puts them."""
    if not os.path.isdir(directory):
        return
    before = list(sys.path)
    site.addsitedir(directory)
    added = [path for path in sys.path if path not in before]
    host_sites = set(getattr(site, "getsitepackages", list)())
    first = next(
        (
            index
            for index, path in enumerate(before)
            if path in host_sites or os.path.basename(path) in ("site-packages", "dist-packages")
        ),
        len(before),
    )
    sys.path[:] = before[:first] + added + before[first:]


def main() -> None:
    manifest_path, server_id = sys.argv[1:3]
    with open(manifest_path, encoding="utf-8") as stream:
        servers = json.load(stream).get("mcpServers") or []
    server = next((item for item in servers if item["id"] == server_id), None)
    if server is None:
        sys.exit(f"plugin MCP server not found: {server_id}")
    root = os.path.dirname(os.path.abspath(manifest_path))
    entry = os.path.normpath(os.path.join(root, server["entry"].strip().replace("\\", "/")))
    _add_dependencies(os.path.join(root, ".deps"))
    for path in (os.path.dirname(entry), root):
        if path not in sys.path:
            sys.path.insert(0, path)
    sys.argv = [entry, "--manifest", manifest_path, *(server.get("args") or [])]
    runpy.run_path(entry, run_name="__main__")


if __name__ == "__main__":
    main()
