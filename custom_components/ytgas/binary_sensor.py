"""Binary sensor platform for 烟台新奥燃气."""
from __future__ import annotations

import logging

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import YtGasEntity
from .mapping import ENTITIES, to_state

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if not data:
        _LOGGER.debug("ytgas: entry %s 尚未初始化，跳过 binary_sensor 平台", entry.entry_id)
        return
    device = data["device_info"]
    entities = [
        YtGasBinarySensor(data["coordinator"], entry, e, device)
        for e in ENTITIES
        if e["kind"] == "binary"
    ]
    async_add_entities(entities)
    _LOGGER.debug("ytgas: 注册 %d 个 binary_sensor 实体", len(entities))


class YtGasBinarySensor(YtGasEntity, BinarySensorEntity):
    """Read-only boolean derived from the flattened payload."""

    @property
    def is_on(self):
        # BinarySensorEntity needs bool; entity.native_value is None for
        # binary keys, so derive the state through the shared mapping.
        state, _ = to_state(self._entity, self._payload)
        return state == "on"
