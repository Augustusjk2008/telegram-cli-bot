"""Routes of Orbit Benchmark. Runs and their results belong to the account that started them."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from aiohttp import web

from bot.benchmarks import ladder, reports
from bot.benchmarks.records import RunSettings
from bot.benchmarks.targets import TargetChoice
from bot.web.api_common import WebApiError
from bot.web.auth_store import CAP_RUN_BENCHMARKS


# What a model has made runs its own scripts and nothing else: no network, no way to this page or its session.
_WORK_HEADERS = {
    "Content-Security-Policy": "; ".join((
        "default-src 'none'", "sandbox allow-scripts", "script-src 'unsafe-inline' 'unsafe-eval' data: blob:",
        "style-src 'unsafe-inline' data:", "img-src data: blob:", "font-src data:", "media-src data: blob:",
        "worker-src data: blob:", "form-action 'none'", "base-uri 'none'", "frame-ancestors 'self'",
    )),
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
}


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

    async def runner(request: web.Request) -> str:
        return (await server._with_capability(request, CAP_RUN_BENCHMARKS)).account_id

    async def report(read, *args: Any, **options: Any) -> web.Response:
        return _ok(await asyncio.to_thread(read, await server.benchmarks.store(), *args, **options))

    async def catalog(request: web.Request) -> web.Response:
        await owner(request)
        store = await server.benchmarks.store()
        return _ok(reports.catalog(store.bank))

    async def cli_options(request: web.Request) -> web.Response:
        return _ok(await server.benchmarks.cli_options(await runner(request)))

    async def preflight(request: web.Request) -> web.Response:
        account = await runner(request)
        try:
            plan = _plan(**await server._parse_json(request))
        except (TypeError, ValueError) as exc:
            raise _invalid() from exc
        return _ok(await server.benchmarks.preflight(account, *plan))

    async def start_run(request: web.Request) -> web.Response:
        account = await runner(request)
        body = await server._parse_json(request)
        if set(body) != {"revision"} or not isinstance(body["revision"], str):
            raise _invalid()
        return _ok({"id": await server.benchmarks.start_checked(account, body["revision"])})

    async def list_runs(request: web.Request) -> web.Response:
        limit, offset = _number(request, "limit", 50, 200), _number(request, "offset", 0, 10**6)
        return await report(reports.list_runs, await owner(request), limit=limit, offset=offset)

    async def get_run(request: web.Request) -> web.Response:
        known = _number(request, "revision", None, 2**53)
        return await report(reports.run_report, await owner(request), request.match_info["run_id"], known_revision=known)

    async def get_instance(request: web.Request) -> web.Response:
        return await report(reports.instance_report, await owner(request), request.match_info["instance_id"])

    async def list_works(request: web.Request) -> web.Response:
        return await report(reports.works, await owner(request))

    async def get_work(request: web.Request) -> web.Response:
        account, store = await owner(request), await server.benchmarks.store()
        page = await asyncio.to_thread(reports.read_work, store, account, request.match_info["instance_id"])
        return web.Response(body=page, content_type="text/html", charset="utf-8", headers=_WORK_HEADERS)

    async def rate_work(request: web.Request) -> web.Response:
        account, instance_id = await owner(request), request.match_info["instance_id"]
        body = await server._parse_json(request)
        store = await server.benchmarks.store()
        try:
            await asyncio.to_thread(store.rate, account, instance_id, **body)
        except (TypeError, ValueError) as exc:
            raise _invalid("评分必须是 0 到 100 的整数") from exc
        return _ok({"id": instance_id})

    async def sandbox(request: web.Request) -> web.Response:
        return _ok(await server.benchmarks.sandbox(await runner(request)))

    async def download_sandbox(request: web.Request) -> web.Response:
        return _ok(await server.benchmarks.download_sandbox(await runner(request)))

    async def cancel_run(request: web.Request) -> web.Response:
        account, run_id = await owner(request), request.match_info["run_id"]
        await server.benchmarks.cancel(account, run_id)
        return await report(reports.run_report, account, run_id)

    async def resume_run(request: web.Request) -> web.Response:
        account, run_id = await runner(request), request.match_info["run_id"]
        await server.benchmarks.resume(account, run_id)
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

    async def get_ladder(request: web.Request) -> web.Response:
        return await report(ladder.read, await owner(request))

    async def change_ladder(request: web.Request) -> web.Response:
        account, target_id = await owner(request), request.match_info["target_id"]
        store = await server.benchmarks.store()
        if request.method == "DELETE":
            await asyncio.to_thread(ladder.leave, store, account, target_id)
        else:
            body = await server._parse_json(request)
            if set(body) != {"accept_unanswered"} or not isinstance(body["accept_unanswered"], bool):
                raise _invalid()
            await asyncio.to_thread(ladder.enter, store, account, target_id, **body)
        return _ok({"id": target_id})

    async def set_ladder_weights(request: web.Request) -> web.Response:
        account = await owner(request)
        body = await server._parse_json(request)
        store = await server.benchmarks.store()
        try:
            await asyncio.to_thread(ladder.set_weights, store, account, body)
        except ValueError as exc:
            raise _invalid("权重必须是整数，合计 100") from exc
        return await report(ladder.read, account)

    app.router.add_get("/api/benchmarks/catalog", catalog)
    app.router.add_get("/api/benchmarks/ladder", get_ladder)
    app.router.add_put("/api/benchmarks/ladder/weights", set_ladder_weights)
    app.router.add_put("/api/benchmarks/ladder/targets/{target_id}", change_ladder)
    app.router.add_delete("/api/benchmarks/ladder/targets/{target_id}", change_ladder)
    app.router.add_get("/api/benchmarks/clis", cli_options)
    app.router.add_post("/api/benchmarks/preflight", preflight)
    app.router.add_get("/api/benchmarks/runs", list_runs)
    app.router.add_post("/api/benchmarks/runs", start_run)
    app.router.add_get("/api/benchmarks/runs/{run_id}", get_run)
    app.router.add_post("/api/benchmarks/runs/{run_id}/cancel", cancel_run)
    app.router.add_post("/api/benchmarks/runs/{run_id}/resume", resume_run)
    app.router.add_patch("/api/benchmarks/runs/{run_id}", update_run)
    app.router.add_delete("/api/benchmarks/runs/{run_id}", delete_run)
    app.router.add_get("/api/benchmarks/instances/{instance_id}", get_instance)
    app.router.add_get("/api/benchmarks/works", list_works)
    app.router.add_get("/api/benchmarks/instances/{instance_id}/work", get_work)
    app.router.add_put("/api/benchmarks/instances/{instance_id}/rating", rate_work)
    app.router.add_get("/api/benchmarks/sandbox", sandbox)
    app.router.add_post("/api/benchmarks/sandbox/image", download_sandbox)
