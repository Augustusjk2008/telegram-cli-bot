#!/usr/bin/env python3
"""Zero-dependency MCP stdio server for RNN Code New-API Dragon image generation."""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import datetime
import json
import mimetypes
import os
from pathlib import Path
import re
import struct
import sys
import threading
import time
from typing import Any
import urllib.error
import urllib.request
import uuid

try:
    import tomllib  # type: ignore[import-not-found]
except ImportError:  # Python 3.10
    try:
        import tomli as tomllib  # type: ignore[import-not-found,no-redef]
    except ImportError:
        tomllib = None  # type: ignore[assignment]

SERVER_NAME = "dragon_imagegen"
SERVER_VERSION = "0.2.0"
DEFAULT_BASE_URL = "https://www.rnncode.cn/v1"
DEFAULT_MODEL = "dragon-6.3a"
DEFAULT_QUALITY = "high"
DEFAULT_SIZE = "auto"
DEFAULT_BACKGROUND = "auto"
DEFAULT_OUTPUT_FORMAT = "png"
DEFAULT_OVERWRITE = False
DEFAULT_OUTPUT_DIR = "generated_images"
REQUEST_TIMEOUT_SEC = 270
MAX_REFERENCE_IMAGES = 16
MAX_SIZE_EDGE = 3840
MIN_SIZE_PIXELS = 655_360
MAX_SIZE_PIXELS = 8_294_400

ALLOWED_SIZES = {"auto", "1024x1024", "1024x1536", "1536x1024"}
ALLOWED_QUALITIES = {"auto", "low", "medium", "high"}
ALLOWED_BACKGROUNDS = {"auto", "opaque", "transparent"}
ALLOWED_FORMATS = {"png", "webp", "jpeg"}
ALLOWED_ACTIONS = {"auto", "generate", "edit"}
ALLOWED_MODERATIONS = {"auto", "low"}

_WRITE_LOCK = threading.Lock()
_MANIFEST_PATH: Path | None = None
_TOML_BASIC_ESCAPES = {
    "b": "\b",
    "t": "\t",
    "n": "\n",
    "f": "\f",
    "r": "\r",
    '"': '"',
    "\\": "\\",
}


def _strip_toml_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for index, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "#":
            return line[:index]
    return line


def _split_toml_key_path(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in {" ", "\t"}:
            i += 1
            continue
        if ch == ".":
            part = "".join(buf).strip()
            if part:
                parts.append(part)
            buf = []
            i += 1
            continue
        if ch == '"':
            val, i = _parse_toml_basic_string(text, i)
            parts.append(val)
            buf = []
            while i < n and text[i] in {" ", "\t"}:
                i += 1
            if i < n and text[i] == ".":
                i += 1
            continue
        if ch == "'":
            end = text.find("'", i + 1)
            if end == -1:
                break
            parts.append(text[i + 1 : end])
            buf = []
            i = end + 1
            while i < n and text[i] in {" ", "\t"}:
                i += 1
            if i < n and text[i] == ".":
                i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_toml_basic_string(text: str, start: int) -> tuple[str, int]:
    out: list[str] = []
    i = start + 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 1
            if i >= n:
                break
            esc = text[i]
            if esc in _TOML_BASIC_ESCAPES:
                out.append(_TOML_BASIC_ESCAPES[esc])
                i += 1
            elif esc == "u" and i + 4 < n:
                hex_part = text[i + 1 : i + 5]
                try:
                    out.append(chr(int(hex_part, 16)))
                    i += 5
                except ValueError:
                    out.append(esc)
                    i += 1
            elif esc == "U" and i + 8 < n:
                hex_part = text[i + 1 : i + 9]
                try:
                    out.append(chr(int(hex_part, 16)))
                    i += 9
                except ValueError:
                    out.append(esc)
                    i += 1
            else:
                out.append(esc)
                i += 1
            continue
        if ch == '"':
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return "".join(out), n


def _find_top_level_char(text: str, target: str) -> int:
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for index, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth = max(0, depth - 1)
        elif ch == target and depth == 0:
            return index
    return -1


def _split_top_level_commas(text: str) -> list[str]:
    items: list[str] = []
    start = 0
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for index, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            chunk = text[start:index].strip()
            if chunk:
                items.append(chunk)
            start = index + 1
    tail = text[start:].strip()
    if tail:
        items.append(tail)
    return items


def _parse_toml_value(raw_value: str) -> Any:
    val = raw_value.strip()
    if not val:
        return ""
    if val.startswith('"'):
        parsed, _ = _parse_toml_basic_string(val, 0)
        return parsed
    if val.startswith("'"):
        end = val.find("'", 1)
        return val[1:end] if end != -1 else val[1:]
    if val.startswith("{") and val.endswith("}"):
        table: dict[str, Any] = {}
        inner = val[1:-1].strip()
        for entry in _split_top_level_commas(inner):
            eq_idx = _find_top_level_char(entry, "=")
            if eq_idx == -1:
                continue
            key_path = _split_toml_key_path(entry[:eq_idx].strip())
            _set_nested_value(table, key_path, _parse_toml_value(entry[eq_idx + 1 :]))
        return table
    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    return val


def _set_nested_value(target: dict[str, Any], path: list[str], value: Any) -> None:
    if not path:
        return
    node = target
    for key in path[:-1]:
        existing = node.get(key)
        if not isinstance(existing, dict):
            existing = {}
            node[key] = existing
        node = existing
    node[path[-1]] = value


def _parse_toml_minimal(text: str) -> dict[str, Any]:
    """Minimal pure-Python TOML subset parser for Python 3.10 without tomli."""
    data: dict[str, Any] = {}
    current = data
    for raw_line in text.splitlines():
        line = _strip_toml_comment(raw_line).strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]") and not line.startswith("[["):
            section_path = _split_toml_key_path(line[1:-1].strip())
            node = data
            for key in section_path:
                existing = node.get(key)
                if not isinstance(existing, dict):
                    existing = {}
                    node[key] = existing
                node = existing
            current = node
            continue
        if line.startswith("[["):
            current = {}
            continue
        eq_idx = _find_top_level_char(line, "=")
        if eq_idx == -1:
            continue
        key_path = _split_toml_key_path(line[:eq_idx].strip())
        _set_nested_value(current, key_path, _parse_toml_value(line[eq_idx + 1 :]))
    return data


def _load_toml_file(path: Path) -> dict[str, Any]:
    raw_bytes = path.read_bytes()
    if tomllib is not None:
        parsed = tomllib.loads(raw_bytes.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    return _parse_toml_minimal(raw_bytes.decode("utf-8"))


def codex_home() -> Path:
    env_home = os.environ.get("CODEX_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser()
    return Path.home() / ".codex"


def load_plugin_config(manifest_path: Path | None = None) -> dict[str, Any]:
    path = manifest_path if manifest_path is not None else _MANIFEST_PATH
    if path is None or not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    cfg = raw.get("config") if isinstance(raw, dict) else None
    return dict(cfg) if isinstance(cfg, dict) else {}


def _clean_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _normalize_base_url(value: Any) -> str:
    text = _clean_text(value).rstrip("/")
    return text


def _extract_bearer(value: Any) -> str:
    text = _clean_text(value)
    if not text:
        return ""
    if text.lower().startswith("bearer "):
        return text[7:].strip()
    return text


def _provider_api_key(table: Any) -> str:
    if not isinstance(table, dict):
        return ""
    bearer = _clean_text(table.get("experimental_bearer_token"))
    if bearer:
        return bearer
    env_key = _clean_text(table.get("env_key"))
    if env_key:
        env_val = _clean_text(os.environ.get(env_key))
        if env_val:
            return env_val
    headers = table.get("http_headers")
    if isinstance(headers, dict):
        for name, value in headers.items():
            if str(name).strip().lower() == "authorization":
                token = _extract_bearer(value)
                if token:
                    return token
    return ""


def _load_codex_config() -> dict[str, Any]:
    config_file = codex_home() / "config.toml"
    if not config_file.is_file():
        return {}
    try:
        return _load_toml_file(config_file)
    except Exception:
        return {}


def resolve_credentials(_plugin_config: dict[str, Any] | None = None) -> tuple[str, str]:
    """Return (api_key, base_url) from env or Codex config (never from plugin.json)."""
    env_base_url = _normalize_base_url(
        os.environ.get("DRAGON_IMAGEGEN_BASE_URL") or os.environ.get("NEWAPI_BASE_URL")
    )

    codex_cfg = _load_codex_config()
    providers = codex_cfg.get("model_providers")
    providers_map = providers if isinstance(providers, dict) else {}

    active_provider = ""
    profile_name = _clean_text(codex_cfg.get("profile"))
    profiles = codex_cfg.get("profiles")
    if profile_name and isinstance(profiles, dict):
        profile_table = profiles.get(profile_name)
        if isinstance(profile_table, dict):
            active_provider = _clean_text(profile_table.get("model_provider"))
    if not active_provider:
        active_provider = _clean_text(codex_cfg.get("model_provider"))

    active_table = providers_map.get(active_provider) if active_provider else None
    active_url = _normalize_base_url(active_table.get("base_url")) if isinstance(active_table, dict) else ""
    rnncode_table = providers_map.get("rnncode")
    rnncode_url = _normalize_base_url(rnncode_table.get("base_url")) if isinstance(rnncode_table, dict) else ""

    def fallback_base_url() -> str:
        return env_base_url or active_url or rnncode_url or DEFAULT_BASE_URL

    # 1. Environment variables
    for var in ("DRAGON_IMAGEGEN_API_KEY", "NEWAPI_API_KEY", "OPENAI_API_KEY"):
        env_key = _clean_text(os.environ.get(var))
        if env_key:
            return env_key, fallback_base_url()

    # 2. Codex active provider (respecting profile override)
    active_key = _provider_api_key(active_table)
    if active_key:
        return active_key, env_base_url or active_url or DEFAULT_BASE_URL

    # 3. Codex [model_providers.rnncode]
    rnncode_key = _provider_api_key(rnncode_table)
    if rnncode_key:
        return rnncode_key, env_base_url or rnncode_url or DEFAULT_BASE_URL

    # 4. Fallback to ~/.codex/auth.json
    auth_file = codex_home() / "auth.json"
    if auth_file.is_file():
        try:
            data = json.loads(auth_file.read_text(encoding="utf-8"))
        except Exception:
            raise RuntimeError(f"无法解析 {auth_file.name} 中的 OPENAI_API_KEY / Failed to read auth.json.") from None
        auth_key = _clean_text(data.get("OPENAI_API_KEY")) if isinstance(data, dict) else ""
        if auth_key:
            return auth_key, fallback_base_url()

    raise RuntimeError(
        "未找到可用的 RNN Code / New-API 密钥。请在 Orbit 中绑定 RNN Code（rnncode）供应商"
        "（也可设置环境变量 DRAGON_IMAGEGEN_API_KEY / NEWAPI_API_KEY / OPENAI_API_KEY）。"
        " No API key found."
    )


def _redact_secret(text: str, secret: str) -> str:
    if not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def detect_mime(path: Path, raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed and guessed.startswith("image/"):
        return guessed
    return "image/png"


def detect_dimensions(raw: bytes) -> tuple[int | None, int | None]:
    if len(raw) >= 24 and raw.startswith(b"\x89PNG\r\n\x1a\n") and raw[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw[16:24])
        return w, h
    if len(raw) >= 10 and raw[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", raw[6:10])
        return w, h
    if len(raw) >= 30 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        chunk = raw[12:16]
        if chunk == b"VP8X":
            w = 1 + int.from_bytes(raw[24:27], "little")
            h = 1 + int.from_bytes(raw[27:30], "little")
            return w, h
        if chunk == b"VP8 " and raw[23:26] == b"\x9d\x01\x2a":
            w, h = struct.unpack("<HH", raw[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L" and raw[20:21] == b"\x2f":
            bits = struct.unpack("<I", raw[21:25])[0]
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return w, h
    if len(raw) >= 4 and raw[:2] == b"\xff\xd8":
        i = 2
        n = len(raw)
        while i + 9 < n:
            if raw[i] != 0xFF:
                i += 1
                continue
            while i < n and raw[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = raw[i]
            i += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if i + 2 > n:
                break
            seg_len = struct.unpack(">H", raw[i : i + 2])[0]
            if seg_len < 2:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 7 <= n:
                    h, w = struct.unpack(">HH", raw[i + 3 : i + 7])
                    return w, h
                break
            i += seg_len
    return None, None


def resolve_output_path(
    output_path: str,
    output_format: str,
    overwrite: bool,
    *,
    default_output_dir: str = "",
) -> Path:
    ext = "jpg" if output_format == "jpeg" else output_format
    if output_path and output_path.strip():
        target = Path(output_path.strip()).expanduser()
        if not target.is_absolute():
            target = Path.cwd() / target
    else:
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        short_id = uuid.uuid4().hex[:8]
        raw_dir = (default_output_dir or "").strip() or DEFAULT_OUTPUT_DIR
        out_dir = Path(raw_dir).expanduser()
        if not out_dir.is_absolute():
            out_dir = Path.cwd() / out_dir
        target = out_dir / f"dragon-img-{ts}-{short_id}.{ext}"

    if not overwrite and target.exists():
        stem = target.stem
        suffix = target.suffix or f".{ext}"
        parent = target.parent
        version = 2
        while True:
            candidate = parent / f"{stem}-v{version}{suffix}"
            if not candidate.exists():
                target = candidate
                break
            version += 1
    return target


def extract_image_from_event(ev: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    b64_result: str | None = None
    revised_prompt: str | None = None
    err_msg: str | None = None

    ev_type = ev.get("type", "")
    if ev_type == "error":
        err_obj = ev.get("error") or ev
        err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
    elif ev_type == "response.failed":
        resp = ev.get("response") or {}
        err_obj = resp.get("error") or resp.get("incomplete_details") or ev
        err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)

    if ev_type == "response.image_generation_call.completed":
        if ev.get("result"):
            b64_result = ev["result"]
        if ev.get("revised_prompt"):
            revised_prompt = ev["revised_prompt"]

    item = ev.get("item")
    if isinstance(item, dict) and item.get("type") == "image_generation_call":
        if item.get("result"):
            b64_result = item["result"]
        if item.get("revised_prompt"):
            revised_prompt = item["revised_prompt"]

    if ev_type == "response.completed":
        resp = ev.get("response") or {}
        for out in resp.get("output") or []:
            if isinstance(out, dict) and out.get("type") == "image_generation_call":
                if out.get("result"):
                    b64_result = out["result"]
                if out.get("revised_prompt"):
                    revised_prompt = out["revised_prompt"]

    return b64_result, revised_prompt, err_msg


def call_newapi_responses(payload: dict[str, Any], base_url: str, api_key: str) -> tuple[str, str | None]:
    url = f"{base_url.rstrip('/')}/responses"
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": f"orbit-{SERVER_NAME}-mcp/{SERVER_VERSION}",
    }

    last_err: Exception | None = None
    for attempt in range(2):
        req = urllib.request.Request(url, data=body_bytes, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
                b64_result: str | None = None
                revised_prompt: str | None = None
                err_msg: str | None = None
                content_type = (resp.headers.get("Content-Type") or "").lower()

                if "text/event-stream" in content_type or payload.get("stream"):
                    for raw_line in resp:
                        line = raw_line.decode("utf-8", "replace").strip()
                        if not line or line.startswith(":") or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str:
                            continue
                        if data_str == "[DONE]":
                            break
                        try:
                            ev = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(ev, dict):
                            continue
                        r_b64, r_prompt, r_err = extract_image_from_event(ev)
                        if r_b64:
                            b64_result = r_b64
                        if r_prompt:
                            revised_prompt = r_prompt
                        if r_err:
                            err_msg = r_err
                else:
                    raw_body = resp.read().decode("utf-8", "replace")
                    ev = json.loads(raw_body)
                    if isinstance(ev, dict):
                        for out in ev.get("output") or []:
                            if isinstance(out, dict) and out.get("type") == "image_generation_call":
                                if out.get("result"):
                                    b64_result = out["result"]
                                if out.get("revised_prompt"):
                                    revised_prompt = out["revised_prompt"]

                if err_msg and not b64_result:
                    raise RuntimeError(f"Upstream image generation error: {_redact_secret(err_msg, api_key)}")
                if not b64_result:
                    raise RuntimeError("Upstream response completed without image_generation_call result data.")
                return b64_result, revised_prompt

        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", "replace")[:800]
            except Exception:
                pass
            safe_body = _redact_secret(err_body, api_key)
            if exc.code in (502, 503, 504) and attempt == 0:
                last_err = RuntimeError(f"HTTP {exc.code}: {safe_body}")
                time.sleep(2)
                continue
            raise RuntimeError(f"New-API HTTP {exc.code}: {safe_body}") from None
        except urllib.error.URLError as exc:
            safe_reason = _redact_secret(str(exc.reason), api_key)
            if attempt == 0:
                last_err = RuntimeError(safe_reason)
                time.sleep(2)
                continue
            raise RuntimeError(f"New-API network error: {safe_reason}") from None

    raise RuntimeError(f"New-API request failed: {_redact_secret(str(last_err), api_key)}")


def _validate_size(size: str) -> str:
    if size in ALLOWED_SIZES:
        return size
    match = re.fullmatch(r"(\d+)x(\d+)", size)
    if not match:
        raise ValueError(
            f"Invalid 'size': {size}. Allowed: {sorted(ALLOWED_SIZES)} or WIDTHxHEIGHT "
            "(multiples of 16, max edge 3840, ratio <= 3:1, 655360..8294400 pixels)."
        )
    w, h = int(match.group(1)), int(match.group(2))
    if w <= 0 or h <= 0:
        raise ValueError(f"Invalid 'size': {size}. Dimensions must be positive.")
    if max(w, h) > MAX_SIZE_EDGE:
        raise ValueError(f"Invalid 'size': {size}. Max edge length is {MAX_SIZE_EDGE}px.")
    if w % 16 != 0 or h % 16 != 0:
        raise ValueError(f"Invalid 'size': {size}. Both edges must be multiples of 16px.")
    if max(w, h) > 3 * min(w, h):
        raise ValueError(f"Invalid 'size': {size}. Aspect ratio must not exceed 3:1.")
    pixels = w * h
    if pixels < MIN_SIZE_PIXELS or pixels > MAX_SIZE_PIXELS:
        raise ValueError(f"Invalid 'size': {size}. Total pixels must be between {MIN_SIZE_PIXELS} and {MAX_SIZE_PIXELS}.")
    return size


def _effective_defaults(plugin_config: dict[str, Any]) -> dict[str, Any]:
    model = _clean_text(plugin_config.get("model")) or DEFAULT_MODEL
    quality = _clean_text(plugin_config.get("defaultQuality")) or DEFAULT_QUALITY
    if quality not in ALLOWED_QUALITIES:
        quality = DEFAULT_QUALITY
    size = _clean_text(plugin_config.get("defaultSize")) or DEFAULT_SIZE
    try:
        size = _validate_size(size)
    except ValueError:
        size = DEFAULT_SIZE
    background = _clean_text(plugin_config.get("defaultBackground")) or DEFAULT_BACKGROUND
    if background not in ALLOWED_BACKGROUNDS:
        background = DEFAULT_BACKGROUND
    output_format = (_clean_text(plugin_config.get("defaultOutputFormat")) or DEFAULT_OUTPUT_FORMAT).lower()
    if output_format == "jpg":
        output_format = "jpeg"
    if output_format not in ALLOWED_FORMATS:
        output_format = DEFAULT_OUTPUT_FORMAT
    raw_overwrite = plugin_config.get("overwriteExisting")
    overwrite = raw_overwrite if isinstance(raw_overwrite, bool) else DEFAULT_OVERWRITE
    output_dir = _clean_text(plugin_config.get("outputDir"))
    return {
        "model": model,
        "quality": quality,
        "size": size,
        "background": background,
        "output_format": output_format,
        "overwrite": overwrite,
        "output_dir": output_dir,
    }


def handle_generate_image(args: dict[str, Any], *, plugin_config: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(args, dict):
        raise ValueError("Tool arguments must be a JSON object.")

    cfg = plugin_config if plugin_config is not None else load_plugin_config()
    defaults = _effective_defaults(cfg)

    prompt = _clean_text(args.get("prompt"))
    if not prompt:
        raise ValueError("'prompt' is required and must be a non-empty string.")

    size = _validate_size(_clean_text(args.get("size")) or defaults["size"])

    quality = _clean_text(args.get("quality")) or defaults["quality"]
    if quality not in ALLOWED_QUALITIES:
        raise ValueError(f"Invalid 'quality': {quality}. Allowed: {sorted(ALLOWED_QUALITIES)}")

    background = _clean_text(args.get("background")) or defaults["background"]
    if background not in ALLOWED_BACKGROUNDS:
        raise ValueError(f"Invalid 'background': {background}. Allowed: {sorted(ALLOWED_BACKGROUNDS)}")

    output_format = (_clean_text(args.get("output_format")) or defaults["output_format"]).lower()
    if output_format == "jpg":
        output_format = "jpeg"
    if output_format not in ALLOWED_FORMATS:
        raise ValueError(f"Invalid 'output_format': {output_format}. Allowed: {sorted(ALLOWED_FORMATS)}")

    if background == "transparent" and output_format == "jpeg":
        raise ValueError("background='transparent' requires output_format='png' or 'webp'.")

    action = _clean_text(args.get("action"))
    if action and action not in ALLOWED_ACTIONS:
        raise ValueError(f"Invalid 'action': {action}. Allowed: {sorted(ALLOWED_ACTIONS)}")

    moderation = _clean_text(args.get("moderation"))
    if moderation and moderation not in ALLOWED_MODERATIONS:
        raise ValueError(f"Invalid 'moderation': {moderation}. Allowed: {sorted(ALLOWED_MODERATIONS)}")

    output_compression = args.get("output_compression")
    if output_compression is not None:
        if isinstance(output_compression, bool) or not isinstance(output_compression, int):
            raise ValueError("'output_compression' must be an integer between 0 and 100.")
        if output_compression < 0 or output_compression > 100:
            raise ValueError("'output_compression' must be between 0 and 100.")
        if output_format not in {"webp", "jpeg"}:
            raise ValueError("'output_compression' is only supported when output_format is 'webp' or 'jpeg'.")

    raw_overwrite = args.get("overwrite")
    overwrite = defaults["overwrite"] if raw_overwrite is None else raw_overwrite
    if not isinstance(overwrite, bool):
        raise ValueError("'overwrite' must be a boolean.")

    model = _clean_text(args.get("model")) or defaults["model"]

    ref_paths_raw = args.get("reference_image_paths") or []
    if not isinstance(ref_paths_raw, list):
        raise ValueError("'reference_image_paths' must be an array of file paths.")
    if len(ref_paths_raw) > MAX_REFERENCE_IMAGES:
        raise ValueError(f"Too many reference images ({len(ref_paths_raw)}); maximum is {MAX_REFERENCE_IMAGES}.")

    content: list[dict[str, Any]] = []
    for idx, raw_p in enumerate(ref_paths_raw):
        if not isinstance(raw_p, str) or not raw_p.strip():
            raise ValueError(f"reference_image_paths[{idx}] must be a non-empty string path.")
        ref_path = Path(raw_p.strip()).expanduser()
        if not ref_path.is_absolute():
            ref_path = Path.cwd() / ref_path
        if not ref_path.is_file():
            raise ValueError(f"Reference image not found: {ref_path}")
        raw_bytes = ref_path.read_bytes()
        mime = detect_mime(ref_path, raw_bytes)
        b64_ref = base64.b64encode(raw_bytes).decode("ascii")
        content.append({"type": "input_text", "text": f"[Reference image {idx + 1}: {ref_path.name}]"})
        content.append({"type": "input_image", "image_url": f"data:{mime};base64,{b64_ref}"})

    content.append({"type": "input_text", "text": prompt})

    # Upstream Codex image generation rejects explicit `input_fidelity` with HTTP 400.
    tool_spec: dict[str, Any] = {
        "type": "image_generation",
        "size": size,
        "quality": quality,
        "background": background,
        "output_format": output_format,
    }
    if action:
        tool_spec["action"] = action
    if moderation:
        tool_spec["moderation"] = moderation
    if output_compression is not None:
        tool_spec["output_compression"] = output_compression

    mask_path_raw = _clean_text(args.get("mask_image_path"))
    used_mask = False
    if mask_path_raw:
        mask_path = Path(mask_path_raw).expanduser()
        if not mask_path.is_absolute():
            mask_path = Path.cwd() / mask_path
        if not mask_path.is_file():
            raise ValueError(f"Mask image not found: {mask_path}")
        mask_bytes = mask_path.read_bytes()
        mask_mime = detect_mime(mask_path, mask_bytes)
        mask_b64 = base64.b64encode(mask_bytes).decode("ascii")
        tool_spec["input_image_mask"] = {"image_url": f"data:{mask_mime};base64,{mask_b64}"}
        used_mask = True

    payload: dict[str, Any] = {
        "model": model,
        "instructions": (
            "Call the image_generation tool once to generate or edit the requested image "
            "accurately following all prompt and reference image constraints."
        ),
        "input": [{"role": "user", "content": content}],
        "tools": [tool_spec],
        "tool_choice": {"type": "image_generation"},
        "stream": True,
    }

    api_key, base_url = resolve_credentials(cfg)
    b64_result, revised_prompt = call_newapi_responses(payload, base_url, api_key)

    img_bytes = base64.b64decode(b64_result)
    target_path = resolve_output_path(
        _clean_text(args.get("output_path")),
        output_format,
        overwrite,
        default_output_dir=defaults["output_dir"],
    )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.parent / f".{target_path.name}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        tmp_path.write_bytes(img_bytes)
        os.replace(tmp_path, target_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    width, height = detect_dimensions(img_bytes)
    result_meta: dict[str, Any] = {
        "ok": True,
        "saved_path": str(target_path),
        "width": width,
        "height": height,
        "bytes": len(img_bytes),
        "format": output_format,
        "model": model,
        "reference_count": len(ref_paths_raw),
    }
    if used_mask:
        result_meta["used_mask"] = True
    if revised_prompt:
        result_meta["revised_prompt"] = revised_prompt
    return result_meta


def build_tool_def(plugin_config: dict[str, Any] | None = None) -> dict[str, Any]:
    defaults = _effective_defaults(plugin_config if plugin_config is not None else load_plugin_config())
    default_dir_desc = defaults["output_dir"] or DEFAULT_OUTPUT_DIR
    return {
        "name": "generate_image",
        "description": (
            "Generate or edit raster images using RNN Code New-API Dragon models (default: "
            f"{defaults['model']}) through /v1/responses. Supports multi-image references via "
            "reference_image_paths, optional mask inpainting via mask_image_path, action (auto/generate/edit), "
            "output_compression (webp/jpeg), moderation (auto/low), transparent backgrounds, "
            f"and saves the generated image into the current workspace ({default_dir_desc}/ when output_path is omitted)."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["prompt"],
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Detailed prompt describing the image to generate or the edits to apply.",
                },
                "output_path": {
                    "type": "string",
                    "description": (
                        "Optional destination path to save the generated image (relative paths resolve from cwd). "
                        f"If omitted, saves under {default_dir_desc}/ in the current workspace."
                    ),
                },
                "reference_image_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Optional list of local image file paths (character sheets, style refs, or source images "
                        "to edit; up to 16 images; relative paths resolve from cwd)."
                    ),
                },
                "mask_image_path": {
                    "type": "string",
                    "description": (
                        "Optional local PNG mask image path with alpha channel for targeted inpainting/edits "
                        "(relative paths resolve from cwd)."
                    ),
                },
                "action": {
                    "type": "string",
                    "enum": ["auto", "generate", "edit"],
                    "description": "Optional explicit action: 'generate', 'edit', or 'auto'.",
                },
                "size": {
                    "type": "string",
                    "default": defaults["size"],
                    "description": (
                        "Output dimensions: 'auto', '1024x1024', '1024x1536', '1536x1024', or valid WIDTHxHEIGHT "
                        "(multiples of 16, max edge 3840, ratio <= 3:1, 655360..8294400 pixels). "
                        "Note: upstream ChatGPT Codex /responses currently clamps rendered output around 1536px max edge."
                    ),
                },
                "quality": {
                    "type": "string",
                    "enum": ["auto", "low", "medium", "high"],
                    "default": defaults["quality"],
                    "description": "Rendering quality.",
                },
                "background": {
                    "type": "string",
                    "enum": ["auto", "opaque", "transparent"],
                    "default": defaults["background"],
                    "description": "Background mode; use 'transparent' for transparent PNG/WebP assets.",
                },
                "output_format": {
                    "type": "string",
                    "enum": ["png", "webp", "jpeg"],
                    "default": defaults["output_format"],
                    "description": "Output image file format.",
                },
                "output_compression": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "Optional compression quality (0-100) for 'webp' or 'jpeg' output only.",
                },
                "moderation": {
                    "type": "string",
                    "enum": ["auto", "low"],
                    "description": "Optional content moderation strictness: 'auto' (default) or 'low'.",
                },
                "overwrite": {
                    "type": "boolean",
                    "default": defaults["overwrite"],
                    "description": "Whether to overwrite output_path if it already exists; if false, appends -v2/-v3.",
                },
                "model": {
                    "type": "string",
                    "default": defaults["model"],
                    "description": f"RNN Code New-API Dragon model (default: {defaults['model']}).",
                },
            },
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": False,
        },
    }


def _send_json(obj: dict[str, Any]) -> None:
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    with _WRITE_LOCK:
        sys.stdout.write(line)
        sys.stdout.flush()


def _send_result(req_id: Any, result: dict[str, Any]) -> None:
    _send_json({"jsonrpc": "2.0", "id": req_id, "result": result})


def _send_error(req_id: Any, code: int, message: str) -> None:
    _send_json({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}})


def _run_tool_call(req_id: Any, params: dict[str, Any]) -> None:
    name = (params or {}).get("name")
    arguments = (params or {}).get("arguments") or {}
    if name != "generate_image":
        _send_result(
            req_id,
            {
                "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
                "isError": True,
            },
        )
        return
    try:
        meta = handle_generate_image(arguments)
        _send_result(
            req_id,
            {
                "content": [{"type": "text", "text": json.dumps(meta, ensure_ascii=False)}],
                "isError": False,
            },
        )
    except Exception as exc:
        _send_result(
            req_id,
            {
                "content": [{"type": "text", "text": f"generate_image failed: {exc}"}],
                "isError": True,
            },
        )


def _parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--manifest", default="")
    args, _unknown = parser.parse_known_args(argv)
    return args


def main(argv: list[str] | None = None) -> None:
    global _MANIFEST_PATH
    cli_args = _parse_cli_args(argv)
    if cli_args.manifest:
        _MANIFEST_PATH = Path(cli_args.manifest).expanduser()

    executor = ThreadPoolExecutor(max_workers=4)
    try:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue

            req_id = msg.get("id")
            method = msg.get("method", "")
            params = msg.get("params") or {}

            if req_id is None:
                continue

            if method == "initialize":
                proto = params.get("protocolVersion") or "2025-03-26"
                _send_result(
                    req_id,
                    {
                        "protocolVersion": proto,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    },
                )
            elif method == "ping":
                _send_result(req_id, {})
            elif method == "tools/list":
                _send_result(req_id, {"tools": [build_tool_def()]})
            elif method == "tools/call":
                executor.submit(_run_tool_call, req_id, params)
            else:
                _send_error(req_id, -32601, f"Method not found: {method}")
    finally:
        executor.shutdown(wait=True)


if __name__ == "__main__":
    main()
