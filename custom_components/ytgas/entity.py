"""Shared entity base for 烟台新奥燃气."""
from __future__ import annotations

import logging

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .mapping import BINARY_KEYS, to_state

_LOGGER = logging.getLogger(__name__)


def entity_unique_id(entry_id: str, key: str) -> str:
    """Registry unique_id for one flattened field."""
    return f"{entry_id}_{key}"


class YtGasEntity(CoordinatorEntity):
    """Base entity bound to one flattened card field."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, entity: dict, device: DeviceInfo) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._entity = entity
        self._attr_unique_id = entity_unique_id(entry.entry_id, entity["key"])
        self._attr_entity_registry_enabled_default = not entity.get("disabled", False)
        self._attr_name = entity["name"]
        if entity.get("translation_key"):
            self._attr_translation_key = entity["translation_key"]
        self._attr_should_poll = False
        if entity.get("unit"):
            self._attr_native_unit_of_measurement = entity["unit"]
        if entity.get("device_class"):
            self._attr_device_class = entity["device_class"]
        if entity.get("state_class"):
            self._attr_state_class = entity["state_class"]
        self._attr_icon = entity.get("icon")
        self._ytgas_attrs: dict = {}
        self._attr_device_info = device

    @property
    def _payload(self) -> dict:
        data = self.coordinator.data
        return data if isinstance(data, dict) else {}

    @property
    def coordinator_ok(self) -> bool:
        return bool(getattr(self.coordinator, "last_update_success", False))

    @property
    def available(self) -> bool:
        # 仅当云端最近一次轮询成功时可用；字段缺失时显示"未知"而不是"不可用"。
        return self.coordinator_ok

    @property
    def native_value(self):
        if self._entity["key"] in BINARY_KEYS:
            return None
        state, _attrs = to_state(self._entity, self._payload)
        return state

    @property
    def extra_state_attributes(self) -> dict:
        _state, attrs = to_state(self._entity, self._payload)
        base = dict(getattr(self, "_attr_extra_state_attributes", None) or {})
        base.update(self._ytgas_attrs)
        base.update(attrs)
        return base
