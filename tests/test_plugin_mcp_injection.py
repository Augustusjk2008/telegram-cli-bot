from __future__ import annotations

import base64
import importlib.util
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from bot.cli_params import CliParamsConfig
from bot.codex_server.params import convert_params
from bot.codex_server.runtime import _config_fingerprint
from bot.plugins.manifest import load_plugin_manifest
from bot.plugins.manifest_payloads import build_manifest_payload, build_manifest_signature
from bot.plugins.market.package import build_package, extract_package
from bot.plugins.market.publish import verify_package
from bot.plugins.mcp_injection import inject_plugin_mcp_params, plugin_mcp_server_key
from bot.web.api_service import _effective_cli_params

REPO_ROOT = Path(__file__).resolve().parents[1]
DRAGON_PLUGIN_DIR = REPO_ROOT / "examples" / "plugins" / "dragon-imagegen"
DRAGON_MCP_PATH = DRAGON_PLUGIN_DIR / "backend" / "mcp_server.py"

# 1x1 transparent PNG
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _load_dragon_mcp():
    spec = importlib.util.spec_from_file_location("dragon_mcp_server_under_test", DRAGON_MCP_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_basic_plugin(
    root: Path,
    plugin_id: str,
    *,
    enabled: bool = True,
    mcp_servers=None,
    config: dict | None = None,
) -> Path:
    plugin_dir = root / plugin_id
    (plugin_dir / "backend").mkdir(parents=True, exist_ok=True)
    (plugin_dir / "backend" / "main.py").write_text("print('main')\n", encoding="utf-8")
    (plugin_dir / "backend" / "mcp_server.py").write_text("print('mcp')\n", encoding="utf-8")
    payload: dict = {
        "schemaVersion": 2,
        "id": plugin_id,
        "name": plugin_id,
        "version": "0.1.0",
        "description": "demo",
        "enabled": enabled,
        "config": config or {},
        "runtime": {
            "type": "python",
            "entry": "backend/main.py",
            "protocol": "jsonrpc-stdio",
            "permissions": {"workspaceRead": True},
        },
        "views": [],
        "fileHandlers": [],
    }
    if mcp_servers is not None:
        payload["mcpServers"] = mcp_servers
    manifest_path = plugin_dir / "plugin.json"
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path


def test_manifest_mcp_servers_valid_and_default(tmp_path: Path) -> None:
    default_manifest_path = _write_basic_plugin(tmp_path, "no-mcp")
    default_manifest = load_plugin_manifest(default_manifest_path)
    assert default_manifest.mcp_servers == ()
    assert "mcpServers" not in build_manifest_payload(default_manifest)

    mcp_manifest_path = _write_basic_plugin(
        tmp_path,
        "with-mcp",
        mcp_servers=[
            {
                "id": "demo_tool",
                "entry": "backend/mcp_server.py",
                "args": ["--mode", 2],
                "cliTypes": ["codex", "CODEX_SERVER", "codex"],
                "approvalMode": "prompt",
                "startupTimeoutSec": 20,
                "toolTimeoutSec": 180,
            }
        ],
    )
    manifest = load_plugin_manifest(mcp_manifest_path)
    assert len(manifest.mcp_servers) == 1
    spec = manifest.mcp_servers[0]
    assert spec.id == "demo_tool"
    assert spec.entry == "backend/mcp_server.py"
    assert spec.args == ("--mode", "2")
    assert spec.cli_types == ("codex", "codex_server")
    assert spec.approval_mode == "prompt"
    assert spec.startup_timeout_sec == 20
    assert spec.tool_timeout_sec == 180

    payload = build_manifest_payload(manifest)
    assert payload["mcpServers"][0]["id"] == "demo_tool"
    sig_before = build_manifest_signature(manifest)

    raw = json.loads(mcp_manifest_path.read_text(encoding="utf-8"))
    raw["mcpServers"][0]["toolTimeoutSec"] = 240
    mcp_manifest_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    updated = load_plugin_manifest(mcp_manifest_path)
    assert build_manifest_signature(updated) != sig_before


@pytest.mark.parametrize(
    "bad_mcp",
    [
        "not-a-list",
        [{"id": "bad id!", "entry": "backend/mcp_server.py"}],
        [
            {"id": "dup", "entry": "backend/mcp_server.py"},
            {"id": "dup", "entry": "backend/mcp_server.py"},
        ],
        [{"id": "ok", "entry": "../escape.py"}],
        [{"id": "ok", "entry": "/abs/path.py"}],
        [{"id": "ok", "entry": "backend/run.sh"}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "args": [{"nested": True}]}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "cliTypes": []}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "cliTypes": ["claude"]}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "approvalMode": "auto"}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "startupTimeoutSec": 0}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "startupTimeoutSec": 121}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "startupTimeoutSec": True}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "toolTimeoutSec": 9}],
        [{"id": "ok", "entry": "backend/mcp_server.py", "toolTimeoutSec": 901}],
    ],
)
def test_manifest_mcp_servers_rejects_invalid_entries(tmp_path: Path, bad_mcp) -> None:
    manifest_path = _write_basic_plugin(tmp_path, f"bad-{abs(hash(str(bad_mcp))) % 100000}", mcp_servers=bad_mcp)
    with pytest.raises(ValueError):
        load_plugin_manifest(manifest_path)


def test_plugin_mcp_server_key_rules() -> None:
    assert plugin_mcp_server_key("dragon-imagegen", "dragon_imagegen") == "orbit_plugin_dragon_imagegen"
    assert plugin_mcp_server_key("my-plugin", "search") == "orbit_plugin_my_plugin_search"


def test_inject_plugin_mcp_params_and_codex_server_fingerprint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    plugins_root = tmp_path / "plugins"
    dragon_manifest = _write_basic_plugin(
        plugins_root,
        "dragon-imagegen",
        enabled=True,
        config={"model": "dragon-6.3a"},
        mcp_servers=[
            {
                "id": "dragon_imagegen",
                "entry": "backend/mcp_server.py",
                "cliTypes": ["codex", "codex_server"],
                "approvalMode": "approve",
                "startupTimeoutSec": 15,
                "toolTimeoutSec": 300,
            }
        ],
    )
    _write_basic_plugin(
        plugins_root,
        "disabled-plugin",
        enabled=False,
        mcp_servers=[{"id": "off", "entry": "backend/mcp_server.py"}],
    )
    broken_dir = plugins_root / "broken-plugin"
    broken_dir.mkdir(parents=True)
    (broken_dir / "plugin.json").write_text("{invalid json", encoding="utf-8")

    base_params = CliParamsConfig()
    for cli_type in ("codex", "codex_server"):
        injected = inject_plugin_mcp_params(base_params, cli_type, plugins_root=plugins_root)
        extra_args = injected.get_params(cli_type)["extra_args"]
        joined = "\n".join(extra_args)
        assert "mcp_servers.orbit_plugin_dragon_imagegen.command=" in joined
        assert "mcp_servers.orbit_plugin_dragon_imagegen.enabled=true" in joined
        assert "mcp_servers.orbit_plugin_dragon_imagegen.startup_timeout_sec=15" in joined
        assert "mcp_servers.orbit_plugin_dragon_imagegen.tool_timeout_sec=300" in joined
        assert 'mcp_servers.orbit_plugin_dragon_imagegen.default_tools_approval_mode="approve"' in joined
        assert str(dragon_manifest.resolve()).replace("\\", "\\\\") in joined
        assert "disabled-plugin" not in joined

        # Idempotent on repeated injection
        twice = inject_plugin_mcp_params(injected, cli_type, plugins_root=plugins_root)
        assert twice.get_params(cli_type)["extra_args"] == extra_args

    # Non-codex CLI untouched
    claude_injected = inject_plugin_mcp_params(base_params, "claude", plugins_root=plugins_root)
    assert claude_injected is base_params

    # _effective_cli_params skips remote workspaces
    monkeypatch.setattr("bot.plugins.paths.get_tcb_home_root", lambda: tmp_path)
    monkeypatch.setattr("bot.plugins.mcp_injection.default_plugins_root", lambda: plugins_root)
    local_profile = SimpleNamespace(cli_type="codex_server", remote_workspace=None)
    local_params = _effective_cli_params(local_profile, base_params, "")
    assert "orbit_plugin_dragon_imagegen" in "\n".join(local_params.get_params("codex_server")["extra_args"])

    remote_profile = SimpleNamespace(cli_type="codex_server", remote_workspace={"host": "example"})
    monkeypatch.setattr(
        "bot.web.api_service._prepare_remote_chat_for_api",
        lambda _profile: SimpleNamespace(cli_args=lambda _cli: []),
    )
    remote_params = _effective_cli_params(remote_profile, base_params, "")
    assert "orbit_plugin_dragon_imagegen" not in "\n".join(remote_params.get_params("codex_server")["extra_args"])

    # convert_params and _config_fingerprint track plugin.json changes
    monkeypatch.setattr("bot.codex_server.params.resolve_cli_executable", lambda _cmd, _cwd: sys.executable)
    server_params = convert_params(sys.executable, str(tmp_path), local_params)
    fp_before = _config_fingerprint(server_params, {"HOME": str(tmp_path)})
    raw = json.loads(dragon_manifest.read_text(encoding="utf-8"))
    raw["config"]["model"] = "dragon-6.2s"
    dragon_manifest.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    fp_after = _config_fingerprint(server_params, {"HOME": str(tmp_path)})
    assert fp_after != fp_before


def test_dragon_imagegen_package_pack_verify_extract(tmp_path: Path) -> None:
    out_dir = tmp_path / "packages"
    pkg_path, metadata = build_package(
        DRAGON_PLUGIN_DIR,
        out_dir,
        platform_name="any",
        orbit_requirement=">=3.2.6",
    )
    verified = verify_package(pkg_path)
    assert verified["pluginId"] == "dragon-imagegen"
    assert verified["version"] == "0.2.0"
    assert verified["requires"]["orbit"] == ">=3.2.6"
    assert metadata.platform == "any"

    extracted = extract_package(pkg_path, tmp_path / "unpacked")
    assert extracted.manifest.plugin_id == "dragon-imagegen"
    assert len(extracted.manifest.mcp_servers) == 1
    assert extracted.manifest.mcp_servers[0].id == "dragon_imagegen"
    assert extracted.manifest.config_schema is not None
    assert [s.id for s in extracted.manifest.config_schema.sections] == ["generation", "routing"]
    field_keys = {
        field.key
        for section in extracted.manifest.config_schema.sections
        for field in section.fields
    }
    assert field_keys == {
        "defaultSize",
        "defaultQuality",
        "defaultOutputFormat",
        "defaultBackground",
        "model",
        "overwriteExisting",
        "outputDir",
    }
    assert "apiKey" not in extracted.manifest.config
    assert "baseUrl" not in extracted.manifest.config
    assert extracted.manifest.config["defaultBackground"] == "auto"
    assert extracted.manifest.config["overwriteExisting"] is False
    assert (extracted.root / "backend" / "mcp_server.py").is_file()
    assert (extracted.root / "assets" / "icon.svg").is_file()


def test_dragon_mcp_credential_resolution_and_minimal_toml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _load_dragon_mcp()
    codex_dir = tmp_path / "codex-home"
    codex_dir.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(codex_dir))
    for var in ("DRAGON_IMAGEGEN_API_KEY", "NEWAPI_API_KEY", "OPENAI_API_KEY", "DRAGON_IMAGEGEN_BASE_URL", "NEWAPI_BASE_URL", "CUSTOM_KEY_ENV"):
        monkeypatch.delenv(var, raising=False)

    # Pure-Python minimal TOML parser handles profiles, quoted keys, comments, and inline tables
    toml_text = """
# Top comment
model_provider = "other"
profile = "work"

[profiles.work]
model_provider = "custom-gw"

[model_providers."custom-gw"]
base_url = "https://gw.example.com/v1/"
http_headers = { "Authorization" = "Bearer sk-profile-header" }

[model_providers.rnncode]
base_url = "https://www.rnncode.cn/v1"
experimental_bearer_token = "sk-rnncode-bearer"
"""
    parsed = mod._parse_toml_minimal(toml_text)
    assert parsed["profiles"]["work"]["model_provider"] == "custom-gw"
    assert parsed["model_providers"]["custom-gw"]["http_headers"]["Authorization"] == "Bearer sk-profile-header"
    assert parsed["model_providers"]["rnncode"]["experimental_bearer_token"] == "sk-rnncode-bearer"

    # Active provider via profile wins with its matched base_url
    (codex_dir / "config.toml").write_text(toml_text, encoding="utf-8")
    key, url = mod.resolve_credentials({})
    assert (key, url) == ("sk-profile-header", "https://gw.example.com/v1")

    # Falls back to [model_providers.rnncode] when active provider has no key
    (codex_dir / "config.toml").write_text(
        """
model_provider = "empty"

[model_providers.empty]
base_url = "https://empty.example.com/v1"

[model_providers.rnncode]
base_url = "https://www.rnncode.cn/v1/"
experimental_bearer_token = "sk-rnncode-only"
""",
        encoding="utf-8",
    )
    key, url = mod.resolve_credentials({})
    assert (key, url) == ("sk-rnncode-only", "https://www.rnncode.cn/v1")

    # Fallback to auth.json
    (codex_dir / "config.toml").unlink()
    (codex_dir / "auth.json").write_text(json.dumps({"OPENAI_API_KEY": "sk-from-auth"}), encoding="utf-8")
    key, url = mod.resolve_credentials({})
    assert (key, url) == ("sk-from-auth", "https://www.rnncode.cn/v1")

    # Env var overrides config.toml and auth.json
    monkeypatch.setenv("NEWAPI_API_KEY", "sk-from-env")
    key, url = mod.resolve_credentials({})
    assert (key, url) == ("sk-from-env", "https://www.rnncode.cn/v1")

    # Legacy plugin.json apiKey/baseUrl are ignored in 0.2.0
    key, url = mod.resolve_credentials({"apiKey": "sk-legacy-ignored", "baseUrl": "https://legacy.example.com/v1/"})
    assert (key, url) == ("sk-from-env", "https://www.rnncode.cn/v1")


def test_dragon_mcp_stdio_sse_and_secret_redaction(tmp_path: Path) -> None:
    captured: dict = {}
    b64_png = base64.b64encode(TINY_PNG).decode("ascii")
    secret_key = "sk-super-secret-dragon-key"

    class MockResponsesHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            captured["path"] = self.path
            captured["auth"] = self.headers.get("Authorization")
            captured["body"] = body
            if body.get("model") == "force-error":
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(f'{{"error":"bad key {secret_key}"}}'.encode("utf-8"))
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            event = {
                "type": "response.image_generation_call.completed",
                "result": b64_png,
                "revised_prompt": "a tiny dragon",
            }
            chunks = [
                ": ping keepalive\n\n",
                f"data: {json.dumps(event)}\n\n",
                "data: [DONE]\n\n",
            ]
            for chunk in chunks:
                self.wfile.write(chunk.encode("utf-8"))
                self.wfile.flush()

        def log_message(self, _format, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), MockResponsesHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        codex_dir = tmp_path / "codex-home"
        codex_dir.mkdir()
        (codex_dir / "config.toml").write_text(
            f"""
model_provider = "rnncode"

[model_providers.rnncode]
base_url = "http://127.0.0.1:{port}/v1"
experimental_bearer_token = "{secret_key}"
""",
            encoding="utf-8",
        )
        manifest_copy = tmp_path / "plugin.json"
        raw_manifest = json.loads((DRAGON_PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
        raw_manifest["config"]["outputDir"] = "out_imgs"
        manifest_copy.write_text(json.dumps(raw_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        workspace = tmp_path / "ws"
        workspace.mkdir()
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "generate_image", "arguments": {"prompt": "draw a dragon"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "generate_image", "arguments": {"prompt": "fail", "model": "force-error"}},
            },
        ]
        env = dict(os.environ)
        env["CODEX_HOME"] = str(codex_dir)
        for var in ("DRAGON_IMAGEGEN_API_KEY", "NEWAPI_API_KEY", "OPENAI_API_KEY", "DRAGON_IMAGEGEN_BASE_URL", "NEWAPI_BASE_URL"):
            env.pop(var, None)

        proc = subprocess.run(
            [sys.executable, "-u", str(DRAGON_MCP_PATH), "--manifest", str(manifest_copy)],
            input="\n".join(json.dumps(item) for item in requests) + "\n",
            text=True,
            capture_output=True,
            cwd=str(workspace),
            env=env,
            timeout=30,
            check=True,
        )
        responses = {json.loads(line)["id"]: json.loads(line) for line in proc.stdout.splitlines() if line.strip()}
        assert responses[1]["result"]["serverInfo"]["name"] == "dragon_imagegen"
        assert responses[2]["result"]["tools"][0]["name"] == "generate_image"

        call_ok = responses[3]["result"]
        assert call_ok["isError"] is False
        meta = json.loads(call_ok["content"][0]["text"])
        assert meta["ok"] is True
        assert meta["model"] == "dragon-6.3a"
        assert meta["width"] == 1 and meta["height"] == 1
        saved = Path(meta["saved_path"])
        assert saved.is_file()
        assert saved.parent == workspace / "out_imgs"
        assert saved.read_bytes() == TINY_PNG
        assert secret_key not in proc.stdout
        assert secret_key not in proc.stderr

        call_err = responses[4]["result"]
        assert call_err["isError"] is True
        assert "[REDACTED]" in call_err["content"][0]["text"]
        assert secret_key not in call_err["content"][0]["text"]
        assert "input_fidelity" not in json.dumps(captured["body"])
    finally:
        server.shutdown()
        server.server_close()


def test_dragon_mcp_v02_defaults_and_extended_parameters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _load_dragon_mcp()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NEWAPI_API_KEY", "sk-test-v02")
    monkeypatch.setenv("NEWAPI_BASE_URL", "https://example.invalid/v1")

    # Size validation: allows presets and valid WIDTHxHEIGHT, rejects invalid specs
    assert mod._validate_size("auto") == "auto"
    assert mod._validate_size("2048x1152") == "2048x1152"
    for bad_size in ("1000x1000", "4096x2048", "3200x800", "512x512", "wide"):
        with pytest.raises(ValueError):
            mod._validate_size(bad_size)

    # Validation guards for output_compression, action, moderation
    with pytest.raises(ValueError):
        mod.handle_generate_image({"prompt": "x", "output_format": "png", "output_compression": 80}, plugin_config={})
    with pytest.raises(ValueError):
        mod.handle_generate_image({"prompt": "x", "output_format": "webp", "output_compression": 101}, plugin_config={})
    with pytest.raises(ValueError):
        mod.handle_generate_image({"prompt": "x", "output_format": "webp", "output_compression": True}, plugin_config={})
    with pytest.raises(ValueError):
        mod.handle_generate_image({"prompt": "x", "action": "invalid"}, plugin_config={})
    with pytest.raises(ValueError):
        mod.handle_generate_image({"prompt": "x", "moderation": "none"}, plugin_config={})

    # Verify payload forwarding + defaultBackground + overwriteExisting=false (-v2 naming)
    captured_payloads: list[dict] = []

    def fake_call(payload: dict, _base_url: str, _api_key: str):
        captured_payloads.append(payload)
        return base64.b64encode(TINY_PNG).decode("ascii"), "done"

    monkeypatch.setattr(mod, "call_newapi_responses", fake_call)

    mask_file = tmp_path / "mask.png"
    mask_file.write_bytes(TINY_PNG)
    existing = tmp_path / "out.webp"
    existing.write_bytes(b"original")

    meta = mod.handle_generate_image(
        {
            "prompt": "edit area",
            "output_path": "out.webp",
            "size": "2048x1152",
            "output_format": "webp",
            "output_compression": 80,
            "moderation": "low",
            "action": "edit",
            "mask_image_path": "mask.png",
        },
        plugin_config={
            "defaultBackground": "transparent",
            "overwriteExisting": False,
        },
    )
    assert meta["used_mask"] is True
    assert Path(meta["saved_path"]).name == "out-v2.webp"
    assert existing.read_bytes() == b"original"

    tool_spec = captured_payloads[0]["tools"][0]
    assert tool_spec["size"] == "2048x1152"
    assert tool_spec["background"] == "transparent"
    assert tool_spec["output_format"] == "webp"
    assert tool_spec["output_compression"] == 80
    assert tool_spec["moderation"] == "low"
    assert tool_spec["action"] == "edit"
    assert tool_spec["input_image_mask"]["image_url"].startswith("data:image/png;base64,")
    assert "input_fidelity" not in tool_spec
