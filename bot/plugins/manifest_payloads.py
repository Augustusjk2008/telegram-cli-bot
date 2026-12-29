from __future__ import annotations

import base64
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

MAX_PLUGIN_ICON_BYTES = 128 * 1024
_ICON_MIME_TYPES = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webp": "image/webp",
}


@lru_cache(maxsize=128)
def _encode_icon(path: str, mtime_ns: int, size: int) -> str:
    data = Path(path).read_bytes()
    if len(data) > MAX_PLUGIN_ICON_BYTES:
        return ""
    mime = _ICON_MIME_TYPES[Path(path).suffix.lower()]
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def build_icon_data_url(manifest) -> str:
    """Inline the manifest icon so `<img>` renders it without an authenticated fetch."""
    if not manifest.icon:
        return ""
    root = manifest.root.resolve()
    try:
        path = (root / manifest.icon).resolve()
        path.relative_to(root)
        stat = path.stat()
    except (OSError, ValueError):
        return ""
    if not path.is_file() or stat.st_size > MAX_PLUGIN_ICON_BYTES:
        return ""
    try:
        return _encode_icon(str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return ""


def serialize_permissions(manifest) -> dict[str, Any]:
    return {
        "workspaceRead": manifest.runtime.permissions.workspace_read,
        "workspaceList": manifest.runtime.permissions.workspace_list,
        "workspaceWrite": manifest.runtime.permissions.workspace_write,
        "tempArtifacts": manifest.runtime.permissions.temp_artifacts,
    }


def serialize_limits(manifest) -> dict[str, Any]:
    limits = manifest.runtime.limits
    return {
        "readBytes": limits.read_bytes,
        "writeBytes": limits.write_bytes,
        "directoryEntries": limits.directory_entries,
        "artifactBytes": limits.artifact_bytes,
        "artifactCount": limits.artifact_count,
        "totalArtifactBytes": limits.total_artifact_bytes,
    }


def serialize_config_schema(manifest) -> dict[str, Any] | None:
    if manifest.config_schema is None:
        return None
    return {
        "title": manifest.config_schema.title,
        "sections": [
            {
                "id": section.id,
                "title": section.title,
                "description": section.description,
                "fields": [
                    {
                        "key": field.key,
                        "label": field.label,
                        "type": field.field_type,
                        "default": field.default,
                        "description": field.description,
                        "placeholder": field.placeholder,
                        "minimum": field.minimum,
                        "maximum": field.maximum,
                        "step": field.step,
                        "options": [
                            {"value": option.value, "label": option.label}
                            for option in field.options
                        ],
                    }
                    for field in section.fields
                ],
            }
            for section in manifest.config_schema.sections
        ],
    }


def serialize_action(action) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": action.id,
        "label": action.label,
        "target": action.target,
        "location": action.location,
        "variant": action.variant,
        "disabled": action.disabled,
        "payload": dict(action.payload or {}),
    }
    if action.icon:
        payload["icon"] = action.icon
    if action.tooltip:
        payload["tooltip"] = action.tooltip
    if action.confirm is not None:
        payload["confirm"] = dict(action.confirm)
    if action.host_action is not None:
        payload["hostAction"] = dict(action.host_action)
    return payload


def serialize_mcp_servers(manifest) -> list[dict[str, Any]]:
    return [
        {
            "id": server.id,
            "entry": server.entry,
            "args": list(server.args),
            "cliTypes": list(server.cli_types),
            "approvalMode": server.approval_mode,
            "envVars": list(server.env_vars),
            "startupTimeoutSec": server.startup_timeout_sec,
            "toolTimeoutSec": server.tool_timeout_sec,
        }
        for server in manifest.mcp_servers
    ]


def build_manifest_signature(manifest) -> str:
    manifest_path = manifest.root / "plugin.json"
    try:
        stat = manifest_path.stat()
    except OSError:
        return "missing"
    return json.dumps(
        {
            "root": str(manifest.root),
            "mtime_ns": stat.st_mtime_ns,
            "size": stat.st_size,
            "schema_version": manifest.schema_version,
            "name": manifest.name,
            "version": manifest.version,
            "description": manifest.description,
            "icon": manifest.icon,
            "enabled": manifest.enabled,
            "config": dict(manifest.config),
            "runtime": {
                "type": manifest.runtime.runtime_type,
                "entry": manifest.runtime.entry,
                "protocol": manifest.runtime.protocol,
                "permissions": serialize_permissions(manifest),
                "limits": serialize_limits(manifest),
            },
            "views": [(view.id, view.renderer, view.view_mode, view.data_profile) for view in manifest.views],
            "handlers": [(handler.id, handler.extensions, handler.view_id) for handler in manifest.file_handlers],
            "config_schema": serialize_config_schema(manifest),
            "catalog_actions": [serialize_action(action) for action in manifest.catalog_actions],
            "mcp_servers": serialize_mcp_servers(manifest),
        },
        ensure_ascii=False,
        sort_keys=True,
    )


def stable_config_fingerprint(manifest) -> str:
    return json.dumps(dict(manifest.config), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def build_manifest_payload(manifest) -> dict[str, Any]:
    payload = {
        "id": manifest.plugin_id,
        "schemaVersion": manifest.schema_version,
        "name": manifest.name,
        "version": manifest.version,
        "description": manifest.description,
        "enabled": manifest.enabled,
        "config": dict(manifest.config),
        "views": [
            {
                "id": view.id,
                "title": view.title,
                "renderer": view.renderer,
                "viewMode": view.view_mode,
                "dataProfile": view.data_profile,
            }
            for view in manifest.views
        ],
        "fileHandlers": [
            {
                "id": handler.id,
                "label": handler.label,
                "extensions": list(handler.extensions),
                "viewId": handler.view_id,
            }
            for handler in manifest.file_handlers
        ],
        "catalogActions": [serialize_action(action) for action in manifest.catalog_actions],
        "runtime": {
            "type": manifest.runtime.runtime_type,
            "entry": manifest.runtime.entry,
            "protocol": manifest.runtime.protocol,
            "permissions": serialize_permissions(manifest),
            "limits": serialize_limits(manifest),
        },
    }
    if manifest.config_schema is not None:
        payload["configSchema"] = serialize_config_schema(manifest)
    if manifest.mcp_servers:
        payload["mcpServers"] = serialize_mcp_servers(manifest)
    icon_url = build_icon_data_url(manifest)
    if icon_url:
        payload["iconUrl"] = icon_url
    return payload
