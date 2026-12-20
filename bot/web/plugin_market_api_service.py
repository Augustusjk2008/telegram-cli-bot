"""Permission checks and error mapping for the plugin market Web API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from bot.plugins.market.service import PluginMarketError, PluginMarketService
from bot.web.api_common import AuthContext, WebApiError, _require_capability
from bot.web.auth_store import CAP_ADMIN_OPS, CAP_RUN_PLUGINS, CAP_VIEW_PLUGINS


def _web_error(exc: PluginMarketError) -> WebApiError:
    return WebApiError(exc.status, exc.code, exc.message, exc.data)


def _can_upload(auth: AuthContext) -> bool:
    return CAP_ADMIN_OPS in auth.capabilities and CAP_RUN_PLUGINS in auth.capabilities


async def get_plugin_market(service: PluginMarketService, auth: AuthContext, *, refresh: bool = False) -> dict[str, Any]:
    _require_capability(auth, CAP_VIEW_PLUGINS)
    return await service.catalog(
        refresh=refresh,
        can_install=CAP_RUN_PLUGINS in auth.capabilities,
        can_upload=_can_upload(auth),
    )


def start_plugin_market_operation(service: PluginMarketService, auth: AuthContext, body: dict[str, Any]) -> dict[str, Any]:
    _require_capability(auth, CAP_RUN_PLUGINS)
    items = body.get("items")
    if items is None and isinstance(body.get("pluginId"), str):
        items = [{"pluginId": body["pluginId"], "version": body.get("version")}]
    try:
        return service.start_install(items, actor=auth.account_id)
    except PluginMarketError as exc:
        raise _web_error(exc) from exc


def get_active_plugin_market_operation(service: PluginMarketService, auth: AuthContext) -> dict[str, Any] | None:
    _require_capability(auth, CAP_VIEW_PLUGINS)
    return service.active_operation()


def get_plugin_market_operation(service: PluginMarketService, auth: AuthContext, operation_id: str) -> dict[str, Any]:
    _require_capability(auth, CAP_VIEW_PLUGINS)
    try:
        return service.get_operation(operation_id)
    except PluginMarketError as exc:
        raise _web_error(exc) from exc


def require_plugin_package_upload(auth: AuthContext) -> None:
    """An uploaded package installs code that no market index vouches for, so only admins may."""
    _require_capability(auth, CAP_RUN_PLUGINS)
    _require_capability(auth, CAP_ADMIN_OPS)


async def upload_plugin_market_package(
    service: PluginMarketService,
    auth: AuthContext,
    filename: str,
    chunks: AsyncIterator[bytes],
    *,
    expected_bytes: int | None,
) -> dict[str, Any]:
    require_plugin_package_upload(auth)
    try:
        return await service.start_upload(filename, chunks, expected_bytes=expected_bytes, actor=auth.account_id)
    except PluginMarketError as exc:
        raise _web_error(exc) from exc
