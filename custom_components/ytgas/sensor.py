"""Sensor platform for 烟台新奥燃气."""
from __future__ import annotations

import logging

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import YtGasEntity
from .mapping import ENTITIES

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if not data:
        _LOGGER.debug("ytgas: entry %s 尚未初始化，跳过 sensor 平台", entry.entry_id)
        return
    device = data["device_info"]
    entities = [
        YtGasSensor(data["coordinator"], entry, e, device)
        for e in ENTITIES
        if e["kind"] == "sensor"
    ]
    async_add_entities(entities)
    _LOGGER.debug("ytgas: 注册 %d 个 sensor 实体", len(entities))


class YtGasSensor(YtGasEntity, SensorEntity):
    """One read-only status field."""

    def __init__(self, coordinator, entry, entity: dict, device) -> None:
        super().__init__(coordinator, entry, entity, device)
        if entity.get("precision") is not None:
            self._attr_suggested_display_precision = entity["precision"]

    @property
    def native_value(self):
        try:
            return super().native_value
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("ytgas: 解析 %s 失败: %s", self._entity.get("key"), type(err).__name__)
            return None
