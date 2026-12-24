"""烟台新奥燃气 read-only integration for Home Assistant."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo

from .api import YtGasApi
from .const import CONF_ACCESS_TOKEN, CONF_AUTH_TOKEN, CONF_MOBILE, CONF_PLAT_UID, DOMAIN
from .coordinator import YtGasCoordinator
from .mapping import ENTITIES, expected_domains

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one 燃气 account."""
    session = async_get_clientsession(hass)
    api = YtGasApi(
        session,
        access_token=entry.data.get(CONF_ACCESS_TOKEN, ""),
        auth_token=entry.data.get(CONF_AUTH_TOKEN, ""),
        plat_uid=entry.data.get(CONF_PLAT_UID, ""),
    )
    coordinator = YtGasCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()

    mobile = str(entry.data.get(CONF_MOBILE, ""))
    masked = mobile[-4:] if len(mobile) >= 4 else ""
    device_info = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=f"烟台新奥燃气 {masked}".strip(),
        manufacturer="烟台新奥燃气",
        model="微营业厅 H5",
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "coordinator": coordinator,
        "api": api,
        "device_info": device_info,
    }
    await _async_cleanup_orphans(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.info(
        "烟台新奥燃气 (尾号 %s) 已加载：实体 %d 个，原始字段 %d 个，实体平台 %s",
        masked,
        len(ENTITIES),
        len(coordinator.data or {}),
        ", ".join(str(p) for p in PLATFORMS),
    )
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_cleanup_orphans(hass: HomeAssistant, entry: ConfigEntry) -> int:
    """Remove registry entities whose unique_id/platform no longer exist."""
    registry = er.async_get(hass)
    expected = expected_domains()
    removed: list[str] = []
    prefix = f"{entry.entry_id}_"
    for reg in list(registry.entities.values()):
        if reg.config_entry_id != entry.entry_id or reg.platform != DOMAIN:
            continue
        if not reg.unique_id.startswith(prefix):
            continue
        key = reg.unique_id[len(prefix):]
        if key not in expected or expected[key] != reg.domain:
            removed.append(reg.entity_id)
            registry.async_remove(reg.entity_id)
    if removed:
        _LOGGER.info("ytgas: 清理 %d 个孤儿实体：%s", len(removed), ", ".join(removed))
    return len(removed)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Best-effort logout when the entry is removed."""
    session = async_get_clientsession(hass)
    api = YtGasApi(
        session,
        access_token=entry.data.get(CONF_ACCESS_TOKEN, ""),
        auth_token=entry.data.get(CONF_AUTH_TOKEN, ""),
        plat_uid=entry.data.get(CONF_PLAT_UID, ""),
    )
    try:
        await api.async_logout()
    except Exception as err:  # noqa: BLE001 - logout is best-effort
        _LOGGER.debug("ytgas: logout on removal failed: %s", type(err).__name__)
