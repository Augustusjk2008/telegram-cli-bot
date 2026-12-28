"""Evaluation calls in Orbit's own usage and cost statistics, by the rules of a chat turn.

The Cost page shows them as an entry of their own beside the Bots, under the account that started
the run. Both statistics keep their own switches, and neither can fail a question.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from bot.codex_usage import (
    record_claude_rate_limit_capture, record_codex_rate_limit_capture,
    start_claude_rate_limit_capture, start_codex_rate_limit_capture,
)
from bot.cost_stats import record_turn_cost

from .adapters.commands import Command
from .adapters.protocol import Invocation
from .targets import Target

# No Bot can have this name. The Cost page calls it 模型评测.
COST_NAME = "@benchmark"


async def start_quota(target: Target, command: Command) -> Any:
    if not target.uses_account:
        return None
    start = start_codex_rate_limit_capture if target.kind == "codex" else start_claude_rate_limit_capture
    return await start(env=command.env, command=command.argv)


async def record_quota(target: Target, capture: Any, invocation: Invocation) -> None:
    if target.kind == "claude":
        await record_claude_rate_limit_capture(capture, invocation.parsed)
    else:
        # An ephemeral Codex thread leaves no rollout to search, so only the account itself is asked.
        await record_codex_rate_limit_capture(capture, SimpleNamespace(session_id=None))


async def record_cost(target: Target, invocation: Invocation, *, attempt_id: str, run_id: str, user: str) -> None:
    cost = invocation.cost
    if cost is None or target.kind not in ("codex", "claude"):
        return
    await record_turn_cost(
        invocation_id=attempt_id, provider=target.kind, cli_type=target.kind, bot_alias=COST_NAME,
        agent_id="benchmark", user=user, model=str(cost.get("model") or ""), currency=cost["currency"],
        total=cost["total"], is_partial=bool(cost.get("is_partial")), source=cost.get("source"),
        conversation_id=run_id, turn_id=attempt_id,
    )
