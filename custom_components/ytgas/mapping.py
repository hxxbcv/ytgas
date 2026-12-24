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
        "key": "last_reading_period",
        "translation_key": "last_reading_period",
        "name": "最近抄表时间",
        "kind": "sensor",
        "icon": "mdi:calendar-clock",
    },
    {
        "key": "last_usage",
        "translation_key": "last_usage",
        "name": "本期用气量",
        "kind": "sensor",
        "unit": "m³",
        "device_class": "gas",
        "state_class": "total_increasing",
        "precision": 2,
        "icon": "mdi:gas-cylinder",
    },
    {
        "key": "last_fee",
        "translation_key": "last_fee",
        "name": "本期气费",
        "kind": "sensor",
        "unit": "CNY",
        "device_class": "monetary",
        "state_class": "total_increasing",
        "precision": 2,
        "icon": "mdi:cash-check",
    },
    {
        "key": "year_usage",
        "translation_key": "year_usage",
        "name": "本年度用气量",
        "kind": "sensor",
        "unit": "m³",
        "device_class": "gas",
        "state_class": "total",
        "precision": 2,
        "icon": "mdi:calendar-month",
    },
    {
        "key": "year_fee",
        "translation_key": "year_fee",
        "name": "本年度燃气费",
        "kind": "sensor",
        "unit": "CNY",
        "device_class": "monetary",
        "state_class": "total",
        "precision": 2,
        "icon": "mdi:receipt-text",
    },
    {
        "key": "average_usage",
        "translation_key": "average_usage",
        "name": "月均气量",
        "kind": "sensor",
        "unit": "m³",
        "device_class": "gas",
        "state_class": "measurement",
        "precision": 2,
        "icon": "mdi:chart-line",
    },
    {
        "key": "branch",
        "translation_key": "branch",
        "name": "所属营业厅",
        "kind": "sensor",
        "icon": "mdi:office-building",
    },
    {
        "key": "reading_mode",
        "translation_key": "reading_mode",
        "name": "抄表方式",
        "kind": "sensor",
        "icon": "mdi:book-open-page-variant",
    },
    {
        "key": "lighter_date",
        "translation_key": "lighter_date",
        "name": "点火日期",
        "kind": "sensor",
        "icon": "mdi:fire-circle",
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
    if key in (
        "balance",
        "owe",
        "gas_price",
        "last_reading",
        "last_usage",
        "last_fee",
        "average_usage",
        "year_usage",
        "year_fee",
    ):
        if value is not None:
            try:
                value = float(value)
            except (TypeError, ValueError):
                pass
    return value, {}
