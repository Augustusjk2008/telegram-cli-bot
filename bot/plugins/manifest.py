from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from .models import (
    PluginActionSpec,
    PluginConfigFieldOption,
    PluginConfigFieldSpec,
    PluginConfigSchemaSpec,
    PluginConfigSectionSpec,
    PluginFileHandlerSpec,
    PluginHostLimits,
    PluginManifest,
    PluginMcpServerSpec,
    PluginPermissions,
    PluginRuntimeSpec,
    PluginViewSpec,
)

MAX_PLUGIN_READ_BYTES = 256 * 1024 * 1024
PLUGIN_ICON_EXTENSIONS = {".svg", ".png", ".webp"}
PLUGIN_VIEW_RENDERERS = frozenset({"waveform", "table", "tree", "document", "hex", "media"})
PLUGIN_MCP_SERVER_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
PLUGIN_MCP_CLI_TYPES = frozenset({"codex", "codex_server"})
PLUGIN_MCP_APPROVAL_MODES = frozenset({"approve", "prompt"})
DEFAULT_PLUGIN_MCP_CLI_TYPES = ("codex", "codex_server")


def _expect_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} 必须是对象")
    return value


def _normalize_extension(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        raise ValueError("插件扩展名不能为空")
    return text if text.startswith(".") else f".{text}"


def _normalize_choice(value: Any, label: str, allowed: set[str], default: str) -> str:
    text = str(value or "").strip() or default
    if text not in allowed:
        raise ValueError(f"{label} 仅支持: {', '.join(sorted(allowed))}")
    return text


def _parse_relative_plugin_file(
    value: Any,
    label: str,
    *,
    suffixes: set[str] | None = None,
) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} 必须是插件目录内的相对路径")
    text = value.strip().replace("\\", "/")
    path = PurePosixPath(text)
    if (
        not text
        or path.is_absolute()
        or ":" in text
        or any(part in {"", ".", ".."} for part in text.split("/"))
    ):
        raise ValueError(f"{label} 必须是插件目录内的相对路径: {value}")
    if suffixes is not None and path.suffix.lower() not in suffixes:
        raise ValueError(f"{label} 仅支持: {', '.join(sorted(suffixes))}")
    return path.as_posix()


def _parse_icon(value: Any) -> str:
    if value is None or value == "":
        return ""
    return _parse_relative_plugin_file(value, "icon", suffixes=PLUGIN_ICON_EXTENSIONS)


def _parse_bounded_int(value: Any, default: int, minimum: int, maximum: int, label: str) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} 必须是整数")
    if value < minimum or value > maximum:
        raise ValueError(f"{label} 必须在 {minimum} 到 {maximum} 之间")
    return value


def _parse_mcp_servers(value: Any) -> tuple[PluginMcpServerSpec, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError("mcpServers 必须是数组")
    servers: list[PluginMcpServerSpec] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(value):
        label = f"mcpServers[{index}]"
        current = _expect_mapping(item, label)
        server_id = str(current.get("id") or "").strip()
        if not PLUGIN_MCP_SERVER_ID_RE.match(server_id):
            raise ValueError(f"{label}.id 无效: {server_id}")
        if server_id in seen_ids:
            raise ValueError(f"重复的 mcpServers.id: {server_id}")
        seen_ids.add(server_id)

        entry = _parse_relative_plugin_file(current.get("entry"), f"{label}.entry", suffixes={".py"})

        args_raw = current.get("args")
        if args_raw is None:
            parsed_args: tuple[str, ...] = ()
        elif not isinstance(args_raw, list):
            raise ValueError(f"{label}.args 必须是数组")
        else:
            args_list: list[str] = []
            for arg in args_raw:
                if arg is None or isinstance(arg, (bool, dict, list)):
                    raise ValueError(f"{label}.args 元素必须是标量值")
                args_list.append(str(arg))
            parsed_args = tuple(args_list)

        cli_types_raw = current.get("cliTypes")
        if cli_types_raw is None:
            cli_types = DEFAULT_PLUGIN_MCP_CLI_TYPES
        elif not isinstance(cli_types_raw, list) or not cli_types_raw:
            raise ValueError(f"{label}.cliTypes 必须是非空数组")
        else:
            normalized_types: list[str] = []
            for raw_type in cli_types_raw:
                if not isinstance(raw_type, str):
                    raise ValueError(f"{label}.cliTypes 仅支持: {', '.join(sorted(PLUGIN_MCP_CLI_TYPES))}")
                cli_name = raw_type.strip().lower()
                if cli_name not in PLUGIN_MCP_CLI_TYPES:
                    raise ValueError(f"{label}.cliTypes 仅支持: {', '.join(sorted(PLUGIN_MCP_CLI_TYPES))}")
                if cli_name not in normalized_types:
                    normalized_types.append(cli_name)
            cli_types = tuple(normalized_types)

        approval_mode = _normalize_choice(
            current.get("approvalMode"),
            f"{label}.approvalMode",
            set(PLUGIN_MCP_APPROVAL_MODES),
            "approve",
        )
        startup_timeout_sec = _parse_bounded_int(
            current.get("startupTimeoutSec"),
            15,
            1,
            120,
            f"{label}.startupTimeoutSec",
        )
        tool_timeout_sec = _parse_bounded_int(
            current.get("toolTimeoutSec"),
            300,
            10,
            900,
            f"{label}.toolTimeoutSec",
        )
        servers.append(
            PluginMcpServerSpec(
                id=server_id,
                entry=entry,
                args=parsed_args,
                cli_types=cli_types,
                approval_mode=approval_mode,
                startup_timeout_sec=startup_timeout_sec,
                tool_timeout_sec=tool_timeout_sec,
            )
        )
    return tuple(servers)


def _parse_permissions(value: Any) -> PluginPermissions:
    current = _expect_mapping(value, "runtime.permissions")
    allowed = {
        "workspaceRead": "workspace_read",
        "workspaceList": "workspace_list",
        "workspaceWrite": "workspace_write",
        "tempArtifacts": "temp_artifacts",
    }
    unknown = sorted(key for key in current.keys() if key not in allowed)
    if unknown:
        raise ValueError(f"runtime.permissions 包含未知字段: {', '.join(unknown)}")
    return PluginPermissions(
        workspace_read=bool(current.get("workspaceRead", False)),
        workspace_list=bool(current.get("workspaceList", False)),
        workspace_write=bool(current.get("workspaceWrite", False)),
        temp_artifacts=bool(current.get("tempArtifacts", False)),
    )


def _parse_limit_value(value: Any, default: int, cap: int, label: str) -> int:
    if value is None or value == "":
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} 必须是整数")
    return max(1, min(number, cap))


def _parse_limits(value: Any) -> PluginHostLimits:
    hard_cap = PluginHostLimits()
    if value is None:
        return hard_cap
    current = _expect_mapping(value, "runtime.limits")
    allowed = {
        "readBytes": "read_bytes",
        "writeBytes": "write_bytes",
        "directoryEntries": "directory_entries",
        "artifactBytes": "artifact_bytes",
        "artifactCount": "artifact_count",
        "totalArtifactBytes": "total_artifact_bytes",
    }
    unknown = sorted(key for key in current.keys() if key not in allowed)
    if unknown:
        raise ValueError(f"runtime.limits 包含未知字段: {', '.join(unknown)}")
    return PluginHostLimits(
        read_bytes=_parse_limit_value(
            current.get("readBytes"),
            hard_cap.read_bytes,
            MAX_PLUGIN_READ_BYTES,
            "runtime.limits.readBytes",
        ),
        write_bytes=_parse_limit_value(
            current.get("writeBytes"),
            hard_cap.write_bytes,
            MAX_PLUGIN_READ_BYTES,
            "runtime.limits.writeBytes",
        ),
        directory_entries=_parse_limit_value(
            current.get("directoryEntries"),
            hard_cap.directory_entries,
            hard_cap.directory_entries,
            "runtime.limits.directoryEntries",
        ),
        artifact_bytes=_parse_limit_value(
            current.get("artifactBytes"),
            hard_cap.artifact_bytes,
            hard_cap.artifact_bytes,
            "runtime.limits.artifactBytes",
        ),
        artifact_count=_parse_limit_value(
            current.get("artifactCount"),
            hard_cap.artifact_count,
            hard_cap.artifact_count,
            "runtime.limits.artifactCount",
        ),
        total_artifact_bytes=_parse_limit_value(
            current.get("totalArtifactBytes"),
            hard_cap.total_artifact_bytes,
            hard_cap.total_artifact_bytes,
            "runtime.limits.totalArtifactBytes",
        ),
    )


def _parse_config_schema(value: Any) -> PluginConfigSchemaSpec:
    current = _expect_mapping(value, "configSchema")
    sections_raw = current.get("sections") or []
    if not isinstance(sections_raw, list):
        raise ValueError("configSchema.sections 必须是数组")

    sections: list[PluginConfigSectionSpec] = []
    seen_section_ids: set[str] = set()
    for section_item in sections_raw:
        section = _expect_mapping(section_item, "configSchema.section")
        section_id = str(section.get("id") or "").strip()
        if not section_id:
            raise ValueError("configSchema.section.id 不能为空")
        if section_id in seen_section_ids:
            raise ValueError(f"重复的 configSchema.section.id: {section_id}")
        seen_section_ids.add(section_id)

        fields_raw = section.get("fields") or []
        if not isinstance(fields_raw, list):
            raise ValueError("configSchema.section.fields 必须是数组")
        seen_field_keys: set[str] = set()
        fields: list[PluginConfigFieldSpec] = []
        for field_item in fields_raw:
            field_spec = _parse_config_field(field_item)
            if field_spec.key in seen_field_keys:
                raise ValueError(f"重复的 configSchema.field.key: {field_spec.key}")
            seen_field_keys.add(field_spec.key)
            fields.append(field_spec)

        sections.append(
            PluginConfigSectionSpec(
                id=section_id,
                title=str(section.get("title") or "").strip(),
                description=str(section.get("description") or "").strip(),
                fields=tuple(fields),
            )
        )

    return PluginConfigSchemaSpec(
        title=str(current.get("title") or "").strip(),
        sections=tuple(sections),
    )


def _parse_config_field(value: Any) -> PluginConfigFieldSpec:
    current = _expect_mapping(value, "configSchema.field")
    field_type = _normalize_choice(
        current.get("type"),
        "configSchema.field.type",
        {"boolean", "string", "integer", "number", "select"},
        "",
    )
    key = str(current.get("key") or "").strip()
    label = str(current.get("label") or "").strip()
    if not key:
        raise ValueError("configSchema.field.key 不能为空")
    if not label:
        raise ValueError(f"configSchema.field.label 不能为空: {key}")
    options: list[PluginConfigFieldOption] = []
    if field_type == "select":
        options_raw = current.get("options") or []
        if not isinstance(options_raw, list) or not options_raw:
            raise ValueError(f"configSchema.field.options 不能为空: {key}")
        for option_item in options_raw:
            option = _expect_mapping(option_item, "configSchema.field.option")
            value_text = str(option.get("value") or "").strip()
            label_text = str(option.get("label") or "").strip()
            if not value_text or not label_text:
                raise ValueError(f"configSchema.field.option 无效: {key}")
            options.append(PluginConfigFieldOption(value=value_text, label=label_text))

    def _maybe_number(raw_value: Any, label_text: str) -> float | None:
        if raw_value is None or raw_value == "":
            return None
        if isinstance(raw_value, (int, float)):
            return float(raw_value)
        raise ValueError(f"{label_text} 必须是数字")

    return PluginConfigFieldSpec(
        key=key,
        label=label,
        field_type=field_type,
        default=current.get("default"),
        description=str(current.get("description") or "").strip(),
        placeholder=str(current.get("placeholder") or "").strip(),
        minimum=_maybe_number(current.get("minimum"), f"configSchema.field.minimum[{key}]"),
        maximum=_maybe_number(current.get("maximum"), f"configSchema.field.maximum[{key}]"),
        step=_maybe_number(current.get("step"), f"configSchema.field.step[{key}]"),
        options=tuple(options),
    )


def _parse_action(value: Any, *, label: str) -> PluginActionSpec:
    current = _expect_mapping(value, label)
    action_id = str(current.get("id") or "").strip()
    action_label = str(current.get("label") or "").strip()
    if not action_id:
        raise ValueError(f"{label}.id 不能为空")
    if not action_label:
        raise ValueError(f"{label}.label 不能为空: {action_id}")
    return PluginActionSpec(
        id=action_id,
        label=action_label,
        target=_normalize_choice(current.get("target"), f"{label}.target", {"plugin", "host"}, "plugin"),
        location=_normalize_choice(current.get("location"), f"{label}.location", {"catalog", "toolbar", "row", "node"}, "catalog"),
        icon=str(current.get("icon") or "").strip(),
        tooltip=str(current.get("tooltip") or "").strip(),
        variant=_normalize_choice(current.get("variant"), f"{label}.variant", {"default", "primary", "danger"}, "default"),
        disabled=bool(current.get("disabled", False)),
        payload=dict(_expect_mapping(current.get("payload") or {}, f"{label}.payload")),
        host_action=dict(_expect_mapping(current.get("hostAction"), f"{label}.hostAction")) if current.get("hostAction") is not None else None,
        confirm=dict(_expect_mapping(current.get("confirm"), f"{label}.confirm")) if current.get("confirm") is not None else None,
    )


def load_plugin_manifest(path: Path) -> PluginManifest:
    raw = _expect_mapping(json.loads(path.read_text(encoding="utf-8")), str(path))
    try:
        schema_version = int(raw.get("schemaVersion") or 0)
    except (TypeError, ValueError):
        raise ValueError(f"不支持的插件 schemaVersion: {raw.get('schemaVersion')}")
    if schema_version != 2:
        raise ValueError(f"不支持的插件 schemaVersion: {raw.get('schemaVersion')}")

    runtime_raw = _expect_mapping(raw.get("runtime"), "runtime")
    views_raw = raw.get("views") or []
    handlers_raw = raw.get("fileHandlers") or []
    if not isinstance(views_raw, list):
        raise ValueError("views 必须是数组")
    if not isinstance(handlers_raw, list):
        raise ValueError("fileHandlers 必须是数组")

    permissions = _parse_permissions(runtime_raw.get("permissions") or {})
    limits = _parse_limits(runtime_raw.get("limits"))

    views: list[PluginViewSpec] = []
    seen_view_ids: set[str] = set()
    allowed_renderers = set(PLUGIN_VIEW_RENDERERS)
    for item in views_raw:
        current = _expect_mapping(item, "view")
        view_id = str(current.get("id") or "").strip()
        if not view_id:
            raise ValueError("view.id 不能为空")
        if view_id in seen_view_ids:
            raise ValueError(f"重复的 view.id: {view_id}")
        seen_view_ids.add(view_id)
        views.append(
            PluginViewSpec(
                id=view_id,
                title=str(current.get("title") or "").strip(),
                renderer=_normalize_choice(current.get("renderer"), "view.renderer", allowed_renderers, ""),
                view_mode=_normalize_choice(current.get("viewMode"), "view.viewMode", {"snapshot", "session"}, "snapshot"),
                data_profile=_normalize_choice(current.get("dataProfile"), "view.dataProfile", {"light", "heavy"}, "light"),
            )
        )

    file_handlers: list[PluginFileHandlerSpec] = []
    for item in handlers_raw:
        current = _expect_mapping(item, "fileHandler")
        view_id = str(current.get("viewId") or "").strip()
        if view_id not in seen_view_ids:
            raise ValueError(f"fileHandler.viewId 未定义: {view_id}")
        extensions_raw = current.get("extensions") or []
        if not isinstance(extensions_raw, list):
            raise ValueError("fileHandler.extensions 必须是数组")
        file_handlers.append(
            PluginFileHandlerSpec(
                id=str(current.get("id") or "").strip(),
                label=str(current.get("label") or "").strip(),
                extensions=tuple(_normalize_extension(value) for value in extensions_raw),
                view_id=view_id,
            )
        )

    config_schema = _parse_config_schema(raw.get("configSchema")) if raw.get("configSchema") is not None else None
    catalog_actions_raw = raw.get("catalogActions") or []
    if not isinstance(catalog_actions_raw, list):
        raise ValueError("catalogActions 必须是数组")
    catalog_actions = tuple(
        _parse_action(item, label="catalogActions.item")
        for item in catalog_actions_raw
    )
    mcp_servers = _parse_mcp_servers(raw.get("mcpServers"))

    return PluginManifest(
        root=path.parent.resolve(),
        plugin_id=str(raw.get("id") or "").strip(),
        schema_version=schema_version,
        name=str(raw.get("name") or "").strip(),
        version=str(raw.get("version") or "").strip(),
        description=str(raw.get("description") or "").strip(),
        enabled=bool(raw.get("enabled", True)),
        config=dict(_expect_mapping(raw.get("config") or {}, "config")),
        runtime=PluginRuntimeSpec(
            runtime_type=str(runtime_raw.get("type") or "").strip(),
            entry=str(runtime_raw.get("entry") or "").strip(),
            protocol=str(runtime_raw.get("protocol") or "").strip(),
            permissions=permissions,
            limits=limits,
        ),
        views=tuple(views),
        file_handlers=tuple(file_handlers),
        config_schema=config_schema,
        catalog_actions=catalog_actions,
        icon=_parse_icon(raw.get("icon")),
        mcp_servers=mcp_servers,
    )
