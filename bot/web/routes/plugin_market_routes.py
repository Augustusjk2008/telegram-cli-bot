from __future__ import annotations

from aiohttp import web


def register(app: web.Application, server) -> None:
    app.router.add_get("/api/plugin-market", server.get_plugin_market)
    app.router.add_post("/api/plugin-market/operations", server.post_plugin_market_operation)
    app.router.add_get("/api/plugin-market/operations/active", server.get_active_plugin_market_operation)
    app.router.add_get("/api/plugin-market/operations/{operation_id}", server.get_plugin_market_operation)
    app.router.add_post("/api/plugin-market/packages", server.post_plugin_market_package)
