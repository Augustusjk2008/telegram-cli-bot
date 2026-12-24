"""Find out what a service offers from its address and key, without running a model.

Requests that name no model and carry no text show whether an interface exists: it complains
about the empty request, while a missing one answers "not found".
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import ssl
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, ClientConnectorCertificateError, ClientSSLError

from .catalog import (
    EFFORTS,
    PRESETS,
    PROTOCOL_ANTHROPIC,
    PROTOCOL_CHAT,
    PROTOCOL_RESPONSES,
    ProviderModel,
    describe_model,
    is_chat_model,
    model_version,
)
from .store import ProviderError


REQUEST_TIMEOUT_SECONDS = 15.0
MAX_ANSWER_BYTES = 8 * 1024 * 1024
# A longer list is narrowed to the newest models of the families used for programming.
SHORT_LIST = 24

_REQUEST_PATH = re.compile(r"/(?:chat/completions|completions|responses|messages|models|embeddings)$")
_VERSION_PATH = re.compile(r"/v\d+[a-z0-9]*$")
_PATHS = {PROTOCOL_CHAT: "/chat/completions", PROTOCOL_RESPONSES: "/responses", PROTOCOL_ANTHROPIC: "/v1/messages"}
_FAMILIES = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    r"claude-.*opus", r"claude-.*sonnet", r"claude-.*haiku", r"claude-.*fable", r"gpt-\d", r"glm-", r"deepseek-",
    r"kimi-", r"minimax-m", r"qwen", r"gemini-", r"grok-",
))
_PER_FAMILY = 5
_DATED_COPY = re.compile(r"[-@](?:20\d{6}|20\d\d-\d\d-\d\d)$")
_CHAT_ENDPOINT_TYPES = frozenset({"openai", "openai-response", "openai-response-compact", "anthropic", "gemini"})
_CONTEXT_FIELDS = ("context_length", "context_window", "max_model_len", "max_input_tokens", "max_context_length")


@dataclass(frozen=True)
class ServiceOffer:
    endpoints: dict[str, str]
    # Everything the service lists, and the IDs worth offering at first.
    models: tuple[ProviderModel, ...]
    selected: tuple[str, ...]
    preset: str = ""


@dataclass(frozen=True)
class _Answer:
    status: int = 0
    data: Any = None
    # Why nothing answered at all.
    problem: str = ""

    @property
    def refused(self) -> bool:
        return self.status in (401, 403)

    @property
    def exists(self) -> bool:
        return self.data is not None and self.status not in (0, 401, 403, 404, 405, 501)


def normalize_address(value: Any) -> str:
    """Accept what people copy: a host, a base address or the address of a request."""
    text = str(value or "").strip().strip("\"'").rstrip("/")
    if not text:
        raise ProviderError("provider_address_required", "请填写接口地址")
    if "://" not in text:
        text = f"{'http' if _is_local(text.split('/', 1)[0].rsplit(':', 1)[0]) else 'https'}://{text}"
    try:
        parsed = urlsplit(text)
        valid = parsed.scheme in ("http", "https") and bool(parsed.hostname) and parsed.port != 0
    except ValueError:
        valid = False
    if not valid or parsed.username is not None or re.search(r"\s", text):
        raise ProviderError("provider_address_invalid", "接口地址格式不正确")
    path = _REQUEST_PATH.sub("", parsed.path.rstrip("/")).rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc.lower(), path, "", ""))


def _is_local(host: str | None) -> bool:
    host = (host or "").strip("[]")
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return "." not in host or host.endswith(".local")


def preset_of_address(address: str) -> str:
    """The preset a hand-typed address belongs to: its own addresses are known to be right."""
    host = urlsplit(address).hostname
    return next((
        preset.id for preset in PRESETS.values()
        if any(urlsplit(endpoint).hostname == host for endpoint in preset.endpoints.values())
    ), "")


def candidate_addresses(address: str) -> dict[str, list[str]]:
    """Where each interface may be, given one address of a service."""
    without_version = _VERSION_PATH.sub("", address)
    root = without_version.removesuffix("/anthropic")
    versioned = [address] if without_version != address else []
    # The common layouts: ``/v1`` for OpenAI's interfaces, ``/anthropic`` for the other one.
    openai = [*versioned, f"{root}/v1", root]
    return {
        PROTOCOL_CHAT: list(dict.fromkeys(openai)),
        PROTOCOL_RESPONSES: list(dict.fromkeys(openai)),
        PROTOCOL_ANTHROPIC: list(dict.fromkeys([without_version, root, f"{root}/anthropic"])),
    }


def _headers(protocol: str, key: str, own_api: bool) -> dict[str, str]:
    headers = {"User-Agent": "Orbit-Safe-Claw", "Accept": "application/json"}
    if protocol == PROTOCOL_ANTHROPIC:
        headers["anthropic-version"] = "2023-06-01"
        if own_api:
            return {**headers, "x-api-key": key}
    return {**headers, "Authorization": f"Bearer {key}"}


async def _ask(session: ClientSession, url: str, headers: Mapping[str, str], *, body: Any = None) -> _Answer:
    try:
        async with session.request("GET" if body is None else "POST", url, headers=headers, json=body) as response:
            raw, status = bytearray(), response.status
            async for part in response.content.iter_chunked(65_536):
                raw += part
                if len(raw) > MAX_ANSWER_BYTES:
                    break
    except asyncio.TimeoutError:
        return _Answer(problem="连接超时")
    except (ClientConnectorCertificateError, ClientSSLError, ssl.SSLError):
        return _Answer(problem="安全证书无效")
    except (ClientError, OSError, ValueError) as exc:
        refused = isinstance(getattr(exc, "os_error", exc), ConnectionRefusedError)
        return _Answer(problem="连接被拒绝" if refused else "无法连接")
    try:
        data = json.loads(raw)
    except ValueError:
        return _Answer(status)
    if status == 200 and isinstance(data, dict) and data.get("success") is False:
        # Some services wrap every answer and put the real status inside.
        code = data.get("code")
        status = code if isinstance(code, int) and 400 <= code < 600 else 400
    return _Answer(status, data)


def _stated_efforts(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The depths that OpenRouter names for each of its models."""
    reasoning = row.get("reasoning")
    names = reasoning.get("supported_efforts") if isinstance(reasoning, dict) else None
    return tuple(effort for effort in EFFORTS if effort in names) if isinstance(names, list) else ()


def parse_models(data: Any) -> tuple[ProviderModel, ...]:
    rows = data if isinstance(data, list) else next(
        (data[name] for name in ("data", "models") if isinstance(data.get(name), list)), (),
    ) if isinstance(data, dict) else ()
    models: dict[str, ProviderModel] = {}
    for row in rows:
        row = {"id": row} if isinstance(row, str) else row
        if not isinstance(row, dict):
            continue
        model_id = str(row.get("id") or row.get("name") or "").strip()
        kinds = row.get("supported_endpoint_types")
        if isinstance(kinds, list) and kinds and not _CHAT_ENDPOINT_TYPES.intersection(map(str, kinds)):
            continue
        if not model_id or not is_chat_model(model_id):
            continue
        name = str(row.get("display_name") or row.get("name") or "").strip()
        context = next((row[field] for field in _CONTEXT_FIELDS if type(row.get(field)) is int and row[field] > 0), None)
        models.setdefault(
            model_id, describe_model(model_id, "" if name == model_id else name, context, _stated_efforts(row)),
        )
    return tuple(models.values())


def preselect(models: Sequence[ProviderModel], preferred: Sequence[str] = ()) -> tuple[str, ...]:
    """The models to offer at first: a gateway may list hundreds."""
    names = [model.id for model in models]
    wanted = [name for name in preferred if name in names]
    if wanted:
        return tuple(wanted)
    if len(names) <= SHORT_LIST:
        return tuple(names)
    offered = set(names)
    # A dated copy adds nothing next to the plain name of the same model.
    plain = [name for name in names if _DATED_COPY.sub("", name) not in offered - {name}]
    chosen: list[str] = []
    for family in _FAMILIES:
        members = [name for name in plain if family.search(name.rsplit("/", 1)[-1]) and name not in chosen]
        newest = max((model_version(name) for name in members), default=())
        chosen += sorted((name for name in members if model_version(name) == newest), key=len)[:_PER_FAMILY]
    return tuple(chosen) or tuple(names[:SHORT_LIST])


async def _list_models(session: ClientSession, url: str, headers: Mapping[str, str]) -> _Answer:
    answer = await _ask(session, url, headers)
    if answer.refused:
        raise ProviderError("provider_key_rejected", "服务商拒绝了这个 API Key")
    return answer


def _unreachable(answer: _Answer, address: str) -> ProviderError:
    host = urlsplit(address).netloc
    return ProviderError("provider_unreachable", f"{host}：{answer.problem or '没有响应'}", status=502)


async def _check_preset(session: ClientSession, preset_id: str, key: str, preferred: Sequence[str]) -> ServiceOffer:
    preset = PRESETS[preset_id]
    own_api = preset.first_party_agent == "claude"
    headers = _headers(PROTOCOL_ANTHROPIC if own_api else PROTOCOL_CHAT, key, own_api)
    urls = [preset.models_url, *([preset.key_check_url] if preset.key_check_url else [])]
    answers = await asyncio.gather(*(_list_models(session, url, headers) for url in urls))
    if not answers[0].status:
        raise _unreachable(answers[0], preset.models_url)
    listed = {model.id: model for model in parse_models(answers[0].data)} if answers[0].status == 200 else {}
    known = {model.id for model in preset.models}
    # A listed name wins over a published one that has gone; without a list all of them stay.
    models = [
        replace(model, efforts=listed[model.id].efforts or model.efforts) for model in preset.models if model.id in listed
    ] or list(preset.models)
    models += [model for model in listed.values() if model.id not in known]
    selected = preselect(models, [model.id for model in models if model.id in known] or preferred)
    return ServiceOffer(dict(preset.endpoints), tuple(models), selected, preset_id)


async def _check_address(session: ClientSession, address: str, key: str) -> ServiceOffer:
    candidates = candidate_addresses(address)
    list_urls = [f"{base}/models" for base in candidates[PROTOCOL_CHAT]]
    requests = [_ask(session, url, _headers(PROTOCOL_CHAT, key, False)) for url in list_urls]
    routes = [(protocol, base) for protocol, bases in candidates.items() for base in bases]
    requests += [
        _ask(session, f"{base}{_PATHS[protocol]}", _headers(protocol, key, False), body={}) for protocol, base in routes
    ]
    answers = await asyncio.gather(*requests)
    if not any(answer.status for answer in answers):
        raise _unreachable(answers[0], address)
    lists, posts = answers[:len(list_urls)], answers[len(list_urls):]
    endpoints: dict[str, str] = {}
    for (protocol, base), answer in zip(routes, posts):
        if answer.exists:
            endpoints.setdefault(protocol, base)
    if not endpoints:
        if any(answer.refused for answer in answers):
            raise ProviderError("provider_key_rejected", "服务商拒绝了这个 API Key")
        raise ProviderError("provider_interface_missing", "该地址没有找到可用的模型接口")
    models = next((found for found in (parse_models(item.data) for item in lists if item.status == 200) if found), ())
    return ServiceOffer(endpoints, models, preselect(models))


async def check_service(
    key: str, *, preset_id: str = "", address: str = "", preferred: Sequence[str] = (),
) -> ServiceOffer:
    """Ask a service for its interfaces and models; raises ``ProviderError`` when it refuses."""
    if address:
        address = normalize_address(address)
        preset_id = preset_of_address(address)
    elif preset_id not in PRESETS:
        raise ProviderError("provider_preset_unknown", "未知的供应商")
    target = address or PRESETS[preset_id].models_url
    timeout = ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)
    # A proxy is for the outside world, not for a model on this machine or network.
    async with ClientSession(timeout=timeout, trust_env=not _is_local(urlsplit(target).hostname)) as session:
        if preset_id:
            return await _check_preset(session, preset_id, key, preferred)
        return await _check_address(session, address, key)
