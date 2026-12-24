"""Redacted diagnostics for 烟台新奥燃气."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN

REDACT_KEYS = {
    "access_token", "accesstoken", "auth_token", "authtoken", "plat_uid", "platuid",
    "mobile", "phone", "telnumber", "sign", "encryptdata",
    "sms_code", "code", "user_id", "userid", "card_no", "cardno", "card_id", "cardid",
    "user_name", "username", "address", "meter_no", "meterno", "useridcard",
    "metadata", "statusinfo", "status_info",
}


def _mask_tail(value: Any) -> Any:
    """Replace a value with a redaction marker (titles may contain PII)."""
    if not isinstance(value, str):
        return value
    return "**redacted**"
SENSITIVE_ENTITY_KEYS = {
    "card_no", "user_name", "address", "meter_no", "phone", "account",
}
_EXC_CATEGORIES = {
    "YtGasAuthError": "auth",
    "YtGasApiError": "api",
    "YtGasError": "api",
    "ConfigEntryAuthFailed": "auth",
    "UpdateFailed": "update",
    "ClientError": "network",
    "ClientConnectorError": "network",
    "ServerDisconnectedError": "network",
    "TimeoutError": "timeout",
    "ServerTimeoutError": "timeout",
}


def _exception_class(exc: Any) -> str | None:
    """Exception type + category, never the raw message."""
    if exc is None:
        return None
    name = type(exc).__name__
    category = _EXC_CATEGORIES.get(name)
    if category is None:
        for base in type(exc).__mro__:
            category = _EXC_CATEGORIES.get(base.__name__)
            if category:
                break
    return f"{name} ({category or 'other'})"


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: ("**redacted**" if k.lower() in REDACT_KEYS else _redact(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    return obj


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return a redacted snapshot of the config entry and coordinator data."""
    data = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    coordinator = data.get("coordinator")
    api = data.get("api")

    redacted_entry = _redact(dict(entry.data))
    # Also redact the options for consistency.
    redacted_options = _redact(dict(entry.options))
    coordinator_data = _redact(coordinator.data) if coordinator and coordinator.data else {}

    entities: list[dict[str, Any]] = []
    registry = er.async_get(hass)
    for reg in registry.entities.values():
        if reg.config_entry_id != entry.entry_id or reg.platform != DOMAIN:
            continue
        item: dict[str, Any] = {
            "entity_id": reg.entity_id,
            "unique_id": reg.unique_id,
            "disabled_by": str(reg.disabled_by) if reg.disabled_by else None,
        }
        if reg.unique_id.split("_", 1)[-1] in SENSITIVE_ENTITY_KEYS:
            item["state"] = "**redacted**"
        entities.append(item)

    return {
        "entry": {
            "data": redacted_entry,
            "options": redacted_options,
            "title": _mask_tail(entry.title),
            "unique_id": "**redacted**",
        },
        "coordinator": {
            "last_update_success": getattr(coordinator, "last_update_success", None),
            "failures": getattr(coordinator, "failures", None),
            "data": coordinator_data,
        },
        "api": {
            "has_access_token": bool(getattr(api, "access_token", "")),
            "has_auth_token": bool(getattr(api, "auth_token", "")),
        },
        "entities": entities,
        "last_exception": _exception_class(getattr(coordinator, "last_exception", None)),
    }
