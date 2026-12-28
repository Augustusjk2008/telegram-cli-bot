"""Routes of Orbit Benchmark. A run follows the rights on its Bot, its results belong to the account alone."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from aiohttp import web

from bot.benchmarks import reports
from bot.benchmarks.records import RunSettings
from bot.benchmarks.targets import TargetChoice
from bot.web.api_common import WebApiError
from bot.web.auth_store import CAP_RUN_BENCHMARKS


def _ok(data: Any) -> web.Response:
    return web.json_response({"ok": True, "data": data}, dumps=lambda obj: json.dumps(obj, ensure_ascii=False))


def _invalid(message: str = "评测设置无效") -> WebApiError:
    return WebApiError(400, "benchmark_invalid_selection", message)


def _plan(suite_id: str, targets: list[dict[str, Any]], question_ids: list[str] | None = None,
          settings: dict[str, Any] | None = None) -> tuple[str, list[str] | None, list[TargetChoice], RunSettings]:
    """Names only. An unknown field, such as a path or an argument for the CLI, is an error."""
    names = [suite_id, *(question_ids or ())]
    if not isinstance(targets, list) or not isinstance(question_ids, (list, type(None))) or not all(
        isinstance(name, str) for name in names
    ):
        raise ValueError("invalid selection")
    return suite_id, question_ids, [TargetChoice(**target) for target in targets], RunSettings(**settings or {})


def _number(request: web.Request, name: str, default: int | None, limit: int) -> int | None:
    text = request.query.get(name)
    if text is None:
        return default
    if not text.isascii() or not text.isdigit() or int(text) > limit:
        raise _invalid(f"{name} 无效")
    return int(text)


def register(app: web.Application, server) -> None:
    async def owner(request: web.Request) -> str:
        """Reading, stopping and deleting one's own runs stays possible without the right to start one."""
        account = (await server._with_auth(request)).account_id
        await asyncio.to_thread(server.benchmarks.permissions.account, account)
        return account

    async def bot_owner(request: web.Request) -> tuple[str, str]:
        auth = await server._with_capability(request, CAP_RUN_BENCHMARKS)
        return auth.account_id, request.match_info["alias"].strip().lower()

    async def report(read, *args: Any, **options: Any) -> web.Response:
        return _ok(await asyncio.to_thread(read, await server.benchmarks.store(), *args, **options))

    async def catalog(request: web.Request) -> web.Response:
        await owner(request)
        store = await server.benchmarks.store()
        return _ok(reports.catalog(store.bank))

    async def preflight(request: web.Request) -> web.Response:
        account, alias = await bot_owner(request)
        try:
            plan = _plan(**await server._parse_json(request))
        except (TypeError, ValueError) as exc:
            raise _invalid() from exc
        return _ok(await server.benchmarks.preflight(account, alias, *plan))

    async def start_run(request: web.Request) -> web.Response:
        account, alias = await bot_owner(request)
        body = await server._parse_json(request)
        if set(body) != {"revision"} or not isinstance(body["revision"], str):
            raise _invalid()
        return _ok({"id": await server.benchmarks.start_checked(account, alias, body["revision"])})

    async def list_runs(request: web.Request) -> web.Response:
        limit, offset = _number(request, "limit", 50, 200), _number(request, "offset", 0, 10**6)
        return await report(reports.list_runs, await owner(request), limit=limit, offset=offset)

    async def get_run(request: web.Request) -> web.Response:
        known = _number(request, "revision", None, 2**53)
        return await report(reports.run_report, await owner(request), request.match_info["run_id"], known_revision=known)

    async def get_instance(request: web.Request) -> web.Response:
        return await report(reports.instance_report, await owner(request), request.match_info["instance_id"])

    async def cancel_run(request: web.Request) -> web.Response:
        account, run_id = await owner(request), request.match_info["run_id"]
        await server.benchmarks.cancel(account, run_id)
        return await report(reports.run_report, account, run_id)

    async def update_run(request: web.Request) -> web.Response:
        account, run_id = await owner(request), request.match_info["run_id"]
        body = await server._parse_json(request)
        if set(body) != {"pinned"} or not isinstance(body["pinned"], bool):
            raise _invalid()
        store = await server.benchmarks.store()
        await asyncio.to_thread(store.set_pinned, account, run_id, body["pinned"])
        return await report(reports.run_report, account, run_id)

    async def delete_run(request: web.Request) -> web.Response:
        account, run_id = await owner(request), request.match_info["run_id"]
        store = await server.benchmarks.store()
        await asyncio.to_thread(store.delete_run, account, run_id)
        return _ok({"id": run_id})

    app.router.add_get("/api/benchmarks/catalog", catalog)
    app.router.add_post("/api/bots/{alias}/benchmarks/preflight", preflight)
    app.router.add_post("/api/bots/{alias}/benchmarks/runs", start_run)
    app.router.add_get("/api/benchmarks/runs", list_runs)
    app.router.add_get("/api/benchmarks/runs/{run_id}", get_run)
    app.router.add_post("/api/benchmarks/runs/{run_id}/cancel", cancel_run)
    app.router.add_patch("/api/benchmarks/runs/{run_id}", update_run)
    app.router.add_delete("/api/benchmarks/runs/{run_id}", delete_run)
    app.router.add_get("/api/benchmarks/instances/{instance_id}", get_instance)
