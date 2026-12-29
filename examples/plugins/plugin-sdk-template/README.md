# Plugin SDK template

Copy `backend/plugin_sdk.py` into a plugin's own `backend` directory and
import `PluginServer` from the local module.  The SDK uses only Python's
standard library and keeps the JSON-RPC stdio protocol used by Orbit Safe
Claw bundled plugins.

`backend/main.py` is a minimal runnable example.  A plugin can use
`server.read_bytes(...)` and `server.write_artifact(...)` for host API calls;
the host call is answered through the same stdio stream.

## Plugin icon

Add an optional `icon` to `plugin.json` that points to an image inside the
plugin directory, and ship the file with the plugin:

```json
{
  "schemaVersion": 2,
  "id": "my-plugin",
  "icon": "assets/icon.svg"
}
```

- Supported types: `.svg`, `.png`, `.webp`; at most 128 KiB.
- The path must be relative and stay inside the plugin directory (no `..`,
  absolute or drive paths); an invalid path rejects the manifest.
- A missing, oversized or escaping file is ignored, and the catalog falls back
  to a generated icon based on the plugin's file types and renderer.
- Design for a square canvas (e.g. `viewBox="0 0 64 64"`) with transparent
  padding; the catalog shows it at 32 px on a 44 px tile and also at 20 px.
- The host inlines the file as a data URL in the plugin list (`iconUrl`), so
  SVG is rendered as an image and cannot run scripts.

## Tools for Codex chats

A plugin can add its own tools to local Codex chats through MCP servers written
in Python that speak the stdio transport. Declare them in `plugin.json`:

```json
{
  "mcpServers": [
    {
      "id": "pictures",
      "entry": "backend/mcp_server.py",
      "envVars": ["PICTURES_API_KEY"]
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `id` | Letters, digits, `_` and `-`, at most 64, unique in the plugin. |
| `entry` | A `.py` file inside the plugin directory. |
| `args` | Optional strings for the entry, after `--manifest <plugin.json>`. |
| `cliTypes` | `codex`, `codex_server` or, by default, both. |
| `approvalMode` | `prompt` (default) or `approve`, see below. |
| `envVars` | Names of host environment variables that the server needs. |
| `startupTimeoutSec` | 1 to 120, by default 15. |
| `toolTimeoutSec` | Limit for one tool call, 10 to 900, by default 300. |

An unknown field or an invalid value rejects the manifest.

- **Approval.** Nobody can confirm a tool call in Orbit. The tools of a `prompt`
  server therefore only reach chats that bypass approvals. Codex calls the tools
  of an `approve` server without asking, so choose it only if none of them can
  do harm.
- **Rights.** A server runs outside the Codex sandbox with the rights of the
  host, and only accounts with the `run_unsafe_cli` capability get its tools.
  Its working directory is the workspace of the chat. Keep what a tool reads and
  writes inside it, because the model chooses the arguments.
- **Description.** Return `instructions` from `initialize` and say in the first
  line when to use the tools. With some models Codex shows only this line and
  the name of the server until the model looks for a tool.
- **Python.** The host's Python runs the entry. It can import files next to it,
  files in the plugin directory and the packages from `requirements.txt`.
- **Settings.** Read `config` from the file named by `--manifest`. The next turn
  after a change of the settings starts the server again.
- **Environment.** Codex passes on only basic variables such as `PATH` and
  `HOME`. Orbit adds `CODEX_HOME`, `SSL_CERT_FILE`, `SSL_CERT_DIR`, the proxy
  variables (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` and `NO_PROXY`, also in
  lower case) and the names in `envVars`.
- **Older hosts.** Orbit before 3.2.6 ignores `mcpServers`. Pack the plugin with
  `--requires-orbit ">=3.2.6"`.
