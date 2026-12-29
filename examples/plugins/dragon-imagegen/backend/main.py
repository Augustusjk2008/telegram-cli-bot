from __future__ import annotations

from typing import Any

from plugin_sdk import PluginServer

server = PluginServer("dragon-imagegen")


def _unsupported_view(_input_payload: dict[str, Any]) -> dict[str, Any]:
    raise RuntimeError("Dragon 生图通过 Codex MCP 工具提供生图能力，请在 Codex 对话中直接调用 generate_image。")


if __name__ == "__main__":
    server.run(_unsupported_view)
