"""DataUpdateCoordinator for 烟台新奥燃气."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    YtGasApi,
    YtGasApiError,
    YtGasAuthError,
    YtGasError,
    pick_card,
    summary_from_payloads,
)
from .const import (
    CONF_CARD_ID,
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    MAX_UPDATE_INTERVAL,
    MIN_UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)
MAX_RETRY_INTERVAL = 3600


class YtGasCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch card/user/meter data once per interval and share it to entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: YtGasApi) -> None:
        try:
            interval = int(
                entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
            )
        except (TypeError, ValueError):
            interval = DEFAULT_UPDATE_INTERVAL
        self._base_interval = min(max(interval, MIN_UPDATE_INTERVAL), MAX_UPDATE_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=self._base_interval),
            config_entry=entry,
        )
        self.api = api
        self.failures = 0
        self.card_id = entry.options.get(CONF_CARD_ID) or entry.data.get(CONF_CARD_ID)

    def _apply_backoff(self) -> None:
        delay = min(self._base_interval * (2 ** min(self.failures, 8)), MAX_RETRY_INTERVAL)
        self.update_interval = timedelta(seconds=delay)

    def _reset_backoff(self) -> None:
        self.update_interval = timedelta(seconds=self._base_interval)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            cards = await self.api.async_card_list()
            card = pick_card(cards, self.card_id)
            user_info = await self.api.async_user_info()
            meter = await self.api.async_meter_reading()
            trend: list[dict[str, Any]] = []
            try:
                trend = await self.api.async_meter_trend()
            except YtGasAuthError:
                raise
            except (YtGasApiError, YtGasError) as err:
                # 用气趋势只用于「本年度用气量」；失败时保留其余实体可用
                _LOGGER.debug("ytgas: meterTrend 获取失败: %s", type(err).__name__)
            self.failures = 0
            self._reset_backoff()
            return summary_from_payloads(card, user_info, meter, trend)
        except YtGasAuthError:
            raise ConfigEntryAuthFailed("登录已失效，请重新通过短信验证码登录") from None
        except YtGasApiError as err:
            self.failures += 1
            self._apply_backoff()
            raise UpdateFailed(f"云端返回错误: {err.code}") from None
        except (YtGasError, aiohttp.ClientError, TimeoutError, OSError) as err:
            self.failures += 1
            self._apply_backoff()
            raise UpdateFailed(f"网络错误: {type(err).__name__}") from None
