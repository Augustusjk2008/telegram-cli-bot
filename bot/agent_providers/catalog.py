"""Preset services, the agents they can serve and what is known about their models."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType


OFFICIAL = "official"
# Assumed when neither the preset, the service nor the user states a context size.
DEFAULT_CONTEXT_WINDOW = 200_000

# How an agent talks to a service. ``chat`` and ``responses`` addresses already contain the
# version segment; the ``anthropic`` address is the part before ``/v1/messages``.
PROTOCOL_CHAT = "chat"
PROTOCOL_RESPONSES = "responses"
PROTOCOL_ANTHROPIC = "anthropic"
PROTOCOLS = (PROTOCOL_CHAT, PROTOCOL_RESPONSES, PROTOCOL_ANTHROPIC)

CLAUDE_ROLES = ("opus", "sonnet", "haiku", "fable")


@dataclass(frozen=True)
class AgentInfo:
    id: str
    name: str
    cli_types: tuple[str, ...]
    # In order of preference; empty when the agent only works with its own service.
    protocols: tuple[str, ...]
    # The vendor's own account; empty for agents that are only used with an API key.
    account: str = ""


AGENTS: Mapping[str, AgentInfo] = MappingProxyType({
    info.id: info
    for info in (
        AgentInfo("claude", "Claude Code", ("claude",), (PROTOCOL_ANTHROPIC,), "Claude 账号"),
        AgentInfo("codex", "Codex", ("codex", "codex_server"), (PROTOCOL_RESPONSES,), "ChatGPT 账号"),
        AgentInfo("opencode", "OpenCode", ("opencode",), (PROTOCOL_CHAT, PROTOCOL_RESPONSES, PROTOCOL_ANTHROPIC)),
        AgentInfo("deepseek", "DeepSeek Harness", ("deepseek",), (PROTOCOL_CHAT, PROTOCOL_RESPONSES, PROTOCOL_ANTHROPIC)),
        AgentInfo("antigravity", "Antigravity", ("antigravity",), (), "Google 账号"),
    )
})
AGENT_BY_CLI_TYPE: Mapping[str, str] = MappingProxyType({
    cli_type: info.id for info in AGENTS.values() for cli_type in info.cli_types
})
# Agents whose Bots choose a service through Orbit's own ``provider`` parameter. OpenCode and
# DeepSeek Harness hold many services at once and list them in their own catalogs.
MANAGED_CLI_TYPES = frozenset({"claude", "codex", "codex_server"})


@dataclass(frozen=True)
class ProviderModel:
    id: str
    name: str = ""
    context: int | None = None
    efforts: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProviderPreset:
    id: str
    name: str
    endpoints: Mapping[str, str]
    key_url: str
    models: tuple[ProviderModel, ...] = ()
    default_model: str = ""
    # Used instead of ``default_model`` for one agent.
    agent_models: Mapping[str, str] = field(default_factory=dict)
    # Claude Code picks models by role; a missing role uses the main model.
    claude_roles: Mapping[str, str] = field(default_factory=dict)
    claude_env: Mapping[str, str] = field(default_factory=dict)
    # The vendor's own API: prices and model names are the ones the agent already knows.
    first_party_agent: str = ""
    # Address that answers ``GET`` with the model list and refuses a wrong key.
    models_url: str = ""
    # Asked as well when the model list is open to everybody.
    key_check_url: str = ""


# The thinking depths that every agent has a name for, weakest first.
EFFORTS = ("low", "medium", "high", "xhigh", "max")
_LOW_HIGH_MAX = ("low", "high", "max")

PRESETS: Mapping[str, ProviderPreset] = MappingProxyType({
    preset.id: preset
    for preset in (
        ProviderPreset(
            id="rnncode",
            name="RNN Code",
            endpoints={
                PROTOCOL_CHAT: "https://www.rnncode.cn/v1",
                PROTOCOL_RESPONSES: "https://www.rnncode.cn/v1",
                PROTOCOL_ANTHROPIC: "https://www.rnncode.cn",
            },
            key_url="https://www.rnncode.cn/console/token",
            models_url="https://www.rnncode.cn/v1/models",
        ),
        ProviderPreset(
            id="deepseek",
            name="DeepSeek",
            endpoints={
                PROTOCOL_CHAT: "https://api.deepseek.com",
                PROTOCOL_RESPONSES: "https://api.deepseek.com",
                PROTOCOL_ANTHROPIC: "https://api.deepseek.com/anthropic",
            },
            key_url="https://platform.deepseek.com/api_keys",
            models=(
                ProviderModel("deepseek-flash", "DeepSeek Flash", 1_048_576, _LOW_HIGH_MAX),
                ProviderModel("deepseek-v4-pro", "DeepSeek V4 Pro", 1_048_576, _LOW_HIGH_MAX),
            ),
            default_model="deepseek-flash",
            # The vendor maps Claude's own names the same way.
            claude_roles={
                "opus": "deepseek-v4-pro",
                "fable": "deepseek-v4-pro",
                "sonnet": "deepseek-flash",
                "haiku": "deepseek-flash",
            },
            models_url="https://api.deepseek.com/models",
        ),
        ProviderPreset(
            id="glm",
            name="智谱 GLM",
            endpoints={
                PROTOCOL_CHAT: "https://open.bigmodel.cn/api/coding/paas/v4",
                PROTOCOL_RESPONSES: "https://open.bigmodel.cn/api/v1",
                PROTOCOL_ANTHROPIC: "https://open.bigmodel.cn/api/anthropic",
            },
            key_url="https://open.bigmodel.cn/usercenter/proj-mgmt/apikeys",
            models=(
                ProviderModel("glm-5.4", "GLM-5.4", 512_000, _LOW_HIGH_MAX),
                ProviderModel("glm-5.3-flash", "GLM-5.3-Flash", 512_000, _LOW_HIGH_MAX),
            ),
            default_model="glm-5.4",
            claude_roles={"haiku": "glm-5.3-flash"},
            claude_env={"API_TIMEOUT_MS": "3000000"},
            models_url="https://open.bigmodel.cn/api/coding/paas/v4/models",
        ),
        ProviderPreset(
            id="kimi",
            name="Kimi",
            endpoints={
                PROTOCOL_CHAT: "https://api.moonshot.cn/v1",
                PROTOCOL_RESPONSES: "https://api.moonshot.cn/v1",
                PROTOCOL_ANTHROPIC: "https://api.moonshot.cn/anthropic",
            },
            key_url="https://platform.kimi.com/console/api-keys",
            models=(
                ProviderModel("kimi-k3.1-pro", "Kimi K3.1 Pro", 1_048_576, _LOW_HIGH_MAX),
                ProviderModel("kimi-k3", "Kimi K3", 1_048_576, _LOW_HIGH_MAX),
            ),
            default_model="kimi-k3.1-pro",
            # The vendor's Claude Code guide uses this name, its Codex guide the other one.
            agent_models={"claude": "kimi-k3"},
            models_url="https://api.moonshot.cn/v1/models",
        ),
        ProviderPreset(
            id="openrouter",
            name="OpenRouter",
            endpoints={
                PROTOCOL_CHAT: "https://openrouter.ai/api/v1",
                PROTOCOL_RESPONSES: "https://openrouter.ai/api/v1",
                PROTOCOL_ANTHROPIC: "https://openrouter.ai/api",
            },
            key_url="https://openrouter.ai/settings/keys",
            models=(
                ProviderModel("~anthropic/claude-opus-latest", "Claude Opus", 1_000_000),
                ProviderModel("~anthropic/claude-sonnet-latest", "Claude Sonnet", 1_000_000),
                ProviderModel("~anthropic/claude-haiku-latest", "Claude Haiku", 1_000_000),
                ProviderModel("~openai/gpt-sol-latest", "GPT Sol", 1_050_000),
            ),
            default_model="~openai/gpt-sol-latest",
            agent_models={"claude": "~anthropic/claude-opus-latest"},
            claude_roles={
                "opus": "~anthropic/claude-opus-latest",
                "sonnet": "~anthropic/claude-sonnet-latest",
                "haiku": "~anthropic/claude-haiku-latest",
            },
            models_url="https://openrouter.ai/api/v1/models",
            key_check_url="https://openrouter.ai/api/v1/key",
        ),
        ProviderPreset(
            id="openai-api",
            name="OpenAI API",
            endpoints={
                PROTOCOL_CHAT: "https://api.openai.com/v1",
                PROTOCOL_RESPONSES: "https://api.openai.com/v1",
            },
            key_url="https://platform.openai.com/api-keys",
            first_party_agent="codex",
            models_url="https://api.openai.com/v1/models",
        ),
        ProviderPreset(
            id="anthropic-api",
            name="Anthropic API",
            endpoints={PROTOCOL_ANTHROPIC: "https://api.anthropic.com"},
            key_url="https://platform.claude.com/settings/keys",
            models=(
                ProviderModel("claude-opus-5-6", "Claude Opus 5.6", 1_000_000),
                ProviderModel("claude-sonnet-5-6", "Claude Sonnet 5.6", 1_000_000),
                ProviderModel("claude-haiku-5-5", "Claude Haiku 5.5", 1_000_000),
                ProviderModel("claude-fable-5-2", "Claude Fable 5.2", 1_000_000),
            ),
            default_model="claude-opus-5-6",
            first_party_agent="claude",
            models_url="https://api.anthropic.com/v1/models",
        ),
    )
})

# Context sizes and thinking levels published by the vendors, for services that resell the
# models without stating either. Matched against the last part of the model name.
_KNOWN_MODELS: tuple[tuple[re.Pattern[str], int | None, tuple[str, ...]], ...] = (
    (re.compile(r"deepseek-(?:v4|flash|pro)"), 1_048_576, _LOW_HIGH_MAX),
    (re.compile(r"glm-5\.[34]"), 512_000, _LOW_HIGH_MAX),
    (re.compile(r"glm-5\.2"), 512_000, ("high", "max")),
    (re.compile(r"kimi-k3\.2-flash"), 1_048_576, EFFORTS),
    (re.compile(r"kimi-k3"), 1_048_576, _LOW_HIGH_MAX),
    (re.compile(r"minimax-m(?:4|3\.1)", re.IGNORECASE), 524_288, EFFORTS),
)

# The most that a model writes for one answer, thinking included, as its vendor publishes it. The first that fits counts.
_MOST_OUTPUT: tuple[tuple[re.Pattern[str], int], ...] = tuple((re.compile(pattern, re.IGNORECASE), most) for pattern, most in (
    (r"claude-opus-4[.-]1\b", 32_000),
    (r"claude-(?:opus|sonnet|haiku)-4[.-]5\b", 64_000),
    (r"claude-(?:(?:opus|sonnet)-4[.-][6-9]\b|(?:opus|sonnet|haiku|fable)-(?:5|latest)\b)", 128_000),
    (r"gpt-(?:[56]\b(?!.*-chat)|(?:astra|sol|terra|luna)-latest)", 128_000),
    (r"deepseek-(?:v4|flash|pro)", 384_000),
    (r"glm-5", 128_000),
    (r"kimi-k3", 1_048_576),
    (r"minimax-m4", 262_144),
    (r"minimax-m3", 524_288),
    (r"gemini-(?:[34]|helium)", 65_536),
    (r"qwen3\.[78]", 131_072),
))

# Models that answer chats, as opposed to the embedding, image and speech models that
# services list next to them.
_NON_CHAT_MODEL = re.compile(
    r"embed|whisper|tts|dall-e|image|moderation|rerank|realtime|audio|transcribe|sora|video|"
    r"speech|babbage|davinci|ocr|:batch$",
    re.IGNORECASE,
)


def describe_model(
    model_id: str, name: str = "", context: int | None = None, efforts: tuple[str, ...] = (),
) -> ProviderModel:
    """Fill what the vendors publish about a model where the service that lists it says nothing."""
    clean_id = str(model_id or "").strip()
    short = clean_id.rsplit("/", 1)[-1]
    for pattern, known_context, known_efforts in _KNOWN_MODELS:
        if pattern.match(short):
            return ProviderModel(clean_id, name, context or known_context, efforts or known_efforts)
    return ProviderModel(clean_id, name, context, efforts)


def most_output(model_id: str) -> int | None:
    """The most tokens that a model writes for one answer, or ``None`` while Orbit does not know."""
    short = str(model_id or "").rsplit("/", 1)[-1]
    return next((most for pattern, most in _MOST_OUTPUT if pattern.match(short)), None)


def is_chat_model(model_id: str) -> bool:
    return not _NON_CHAT_MODEL.search(str(model_id or ""))


# The names a vendor gives its own models, which its account and its API both take.
_OWN_MODEL: Mapping[str, re.Pattern[str]] = MappingProxyType({
    "claude": re.compile(r"claude-|(?:best|default|opusplan|%s)(?:\[1m\])?$" % "|".join(CLAUDE_ROLES), re.IGNORECASE),
    "codex": re.compile(r"(?:gpt|codex|chatgpt)-|o\d", re.IGNORECASE),
})


def is_own_model(agent_id: str, model_id: str) -> bool:
    pattern = _OWN_MODEL.get(agent_id)
    return pattern is not None and pattern.match(model_id) is not None


# The models an agent was made for, best first within the newest version.
_AGENT_FAMILIES: Mapping[str, tuple[re.Pattern[str], ...]] = MappingProxyType({
    "claude": tuple(re.compile(rf"claude-(?:[\d.-]+-)?{role}\b") for role in ("opus", "sonnet")),
    "codex": (re.compile(r"gpt-\d+(?:\.\d+)?(?:-(?:sol|codex))?$"), re.compile(r"gpt-\d")),
})
_SMALL_MODEL = re.compile(r"\b(?:mini|nano|lite|haiku|flash|luna)\b", re.IGNORECASE)


def model_version(model_id: str) -> tuple[int, ...]:
    """The numbers of a model name, without a release date, to find the newest of a family."""
    short = str(model_id or "").rsplit("/", 1)[-1]
    return tuple(int(part) for part in re.findall(r"\d+", short) if len(part) < 4)[:3]


def newest_of_family(models: Sequence[ProviderModel], pattern: re.Pattern[str]) -> str:
    names = [model.id for model in models if pattern.search(model.id.rsplit("/", 1)[-1])]
    # The plain name of a version before its dated or tagged copies.
    return max(names, key=lambda name: (model_version(name), -len(name)), default="")


def suggest_model(agent_id: str, models: Sequence[ProviderModel], preset_id: str = "") -> str:
    """The model an agent starts with at a service until somebody chooses another."""
    offered = {model.id for model in models}
    preset = PRESETS.get(preset_id)
    if preset is not None:
        for name in (preset.agent_models.get(agent_id, ""), preset.default_model):
            if name in offered:
                return name
    for pattern in _AGENT_FAMILIES.get(agent_id, ()):
        name = newest_of_family(models, pattern)
        if name:
            return name
    names = [model.id for model in models]
    return next((name for name in names if not _SMALL_MODEL.search(name)), names[0] if names else "")


def protocol_for_agent(agent_id: str, endpoints: Mapping[str, str], preset_id: str = "") -> str:
    """The protocol an agent uses with a service, or an empty string when they do not fit."""
    info = AGENTS.get(agent_id)
    if info is None:
        return ""
    order = info.protocols
    preset = PRESETS.get(preset_id)
    if preset is not None and preset.first_party_agent == "codex" and PROTOCOL_RESPONSES in order:
        # OpenAI serves its reasoning models with tools through Responses.
        order = (PROTOCOL_RESPONSES, *order)
    return next((protocol for protocol in order if endpoints.get(protocol)), "")
