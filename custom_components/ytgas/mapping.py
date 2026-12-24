"""Entity definitions for 烟台新奥燃气.

Every entity reads one flattened key produced by
``api.summary_from_payloads`` (or an attribute that the coordinator stores).
The definitions are deliberately conservative: only fields that the H5
front end actually renders are exposed.
"""
from __future__ import annotations

from .const import ATTR_RAW_VALUE

# kind: "sensor" | "binary"
ENTITIES: list[dict] = [
    {
        "key": "balance",
        "translation_key": "balance",
        "name": "燃气余额",
        "kind": "sensor",
        "unit": "CNY",
        "device_class": "monetary",
        "state_class": "total",
        "precision": 2,
        "icon": "mdi:cash",
    },
    {
        "key": "owe",
        "translation_key": "owe",
        "name": "欠费金额",
        "kind": "sensor",
        "unit": "CNY",
        "device_class": "monetary",
        "state_class": "total",
        "precision": 2,
        "icon": "mdi:cash-minus",
    },
    {
        "key": "last_reading",
        "translation_key": "last_reading",
        "name": "最新抄表读数",
        "kind": "sensor",
        "unit": "m³",
        "device_class": "gas",
        "state_class": "total_increasing",
        "icon": "mdi:meter-gas",
    },
    {
        "key": "gas_price",
        "translation_key": "gas_price",
        "name": "燃气单价",
        "kind": "sensor",
        "unit": "CNY/m³",
        "precision": 2,
        "icon": "mdi:currency-cny",
    },
    {
        "key": "status",
        "translation_key": "status",
        "name": "用气状态",
        "kind": "sensor",
        "icon": "mdi:fire",
    },
    {
        "key": "card_no",
        "translation_key": "card_no",
        "name": "燃气户号",
        "kind": "sensor",
        "icon": "mdi:card-account-details",
    },
    {
        "key": "user_name",
        "translation_key": "user_name",
        "name": "户主姓名",
        "kind": "sensor",
        "icon": "mdi:account",
    },
    {
        "key": "address",
        "translation_key": "address",
        "name": "用气地址",
        "kind": "sensor",
        "icon": "mdi:home-map-marker",
    },
    {
        "key": "meter_no",
        "translation_key": "meter_no",
        "name": "表号",
        "kind": "sensor",
        "icon": "mdi:barcode",
    },
    {
        "key": "last_reading_period",
        "translation_key": "last_reading_period",
        "name": "最近抄表时间",
        "kind": "sensor",
        "icon": "mdi:calendar-clock",
    },
    {
        "key": "is_owe",
        "translation_key": "is_owe",
        "name": "是否欠费",
        "kind": "binary",
        "device_class": "problem",
        "icon": "mdi:alert-circle",
    },
]

SENSOR_KEYS = {e["key"] for e in ENTITIES if e["kind"] == "sensor"}
BINARY_KEYS = {e["key"] for e in ENTITIES if e["kind"] == "binary"}


def expected_domains() -> dict[str, str]:
    """unique_id key -> HA platform domain (used for orphan cleanup)."""
    return {e["key"]: ("binary_sensor" if e["kind"] == "binary" else "sensor") for e in ENTITIES}


def to_state(entity: dict, payload: dict) -> tuple[object, dict]:
    """Return (state, attributes) for one entity from the flattened payload."""
    key = entity["key"]
    if key == "is_owe":
        owe = payload.get("owe")
        try:
            value = float(owe) if owe is not None else 0.0
        except (TypeError, ValueError):
            value = 0.0
        return ("on" if value > 0 else "off"), {ATTR_RAW_VALUE: owe}
    value = payload.get(key)
    if key in ("balance", "owe", "gas_price", "last_reading"):
        if value is not None:
            try:
                value = float(value)
            except (TypeError, ValueError):
                pass
    return value, {}
