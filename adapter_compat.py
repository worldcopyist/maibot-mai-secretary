"""Compatibility helpers for SnowLuma and legacy NapCat adapters.

SnowLuma exposes both ``adapter.snowluma.*`` and the historical
``adapter.napcat.*`` names.  Prefer the SnowLuma names when the host can see
them, and fall back to the legacy names for installations that still run the
old NapCat adapter.  The probe uses the public API registry, so an action is
never executed twice.
"""

from __future__ import annotations

import logging
from typing import Any

LOG = logging.getLogger(__name__)

_API_PREFIXES = ("snowluma", "napcat")
_NOTICE_PREFIXES = ("snowluma", "napcat", "onebot")


def _api_name(short_name: str, prefix: str, adapter_plugin_id: str) -> str:
    short = str(short_name or "").strip().strip(".")
    for known in ("adapter.snowluma.", "adapter.napcat.", "adapter.onebot."):
        if short.startswith(known):
            short = short[len(known):]
            break
    api = f"adapter.{prefix}.{short}"
    plugin_id = str(adapter_plugin_id or "").strip().strip(".")
    return f"{plugin_id}.{api}" if plugin_id else api


def _api_visible(result: Any) -> bool:
    if isinstance(result, dict):
        if result.get("success") is False:
            return False
        if result.get("api") is not None:
            return bool(result.get("api"))
        return bool(result.get("name") or result.get("full_name"))
    return result is not None


async def resolve_adapter_api(
    plugin: Any, short_name: str, *, adapter_plugin_id: str = "",
) -> str:
    """Return the SnowLuma API name when available, else the legacy NapCat name."""
    if not str(short_name or "").strip().strip("."):
        raise ValueError("适配器 API 名称不能为空")
    candidates = [
        _api_name(short_name, prefix, adapter_plugin_id)
        for prefix in _API_PREFIXES
    ]
    api_get = getattr(getattr(plugin.ctx, "api", None), "get", None)
    if callable(api_get):
        for candidate in candidates:
            try:
                result = await api_get(candidate)
            except Exception:
                LOG.debug("适配器 API 探测失败：%s", candidate, exc_info=True)
                continue
            if _api_visible(result):
                return candidate
    return candidates[-1]


async def call_adapter_api(
    plugin: Any, short_name: str, *, adapter_plugin_id: str = "", **kwargs: Any,
) -> Any:
    """Call a SnowLuma adapter API, falling back to its NapCat-compatible name."""
    api_name = await resolve_adapter_api(plugin, short_name, adapter_plugin_id=adapter_plugin_id)
    return await plugin.ctx.api.call(api_name, **kwargs)


def notice_type(additional: Any) -> str:
    if not isinstance(additional, dict):
        return ""
    for prefix in _NOTICE_PREFIXES:
        value = additional.get(f"{prefix}_notice_type")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def notice_sub_type(additional: Any) -> str:
    if not isinstance(additional, dict):
        return ""
    for prefix in _NOTICE_PREFIXES:
        value = additional.get(f"{prefix}_notice_sub_type")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def notice_payload(additional: Any) -> dict[str, Any]:
    if not isinstance(additional, dict):
        return {}
    for prefix in _NOTICE_PREFIXES:
        value = additional.get(f"{prefix}_notice_payload")
        if isinstance(value, dict):
            return value
    return {}
