"""Config flow for 烟台新奥燃气 (SMS verification-code login)."""
from __future__ import annotations

import logging
import re
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import selector

from .api import YtGasApi, YtGasApiError, YtGasAuthError, YtGasError
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_AUTH_TOKEN,
    CONF_CARD_ID,
    CONF_MOBILE,
    CONF_PLAT_UID,
    CONF_SMS_CODE,
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    MAX_UPDATE_INTERVAL,
    MIN_UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)
MOBILE_PATTERN = r"1[3-9]\d{9}"


class YtGasConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Two-step SMS login: phone number -> verification code."""

    VERSION = 1

    def __init__(self) -> None:
        self._mobile: str = ""
        self._api: YtGasApi | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Step 1: ask for the mobile number and send a login code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mobile = str(user_input[CONF_MOBILE]).strip()
            if not re.fullmatch(MOBILE_PATTERN, mobile):
                errors["base"] = "invalid_mobile"
                return self.async_show_form(
                    step_id="user",
                    data_schema=vol.Schema(
                        {
                            vol.Required(CONF_MOBILE): selector.TextSelector(
                                selector.TextSelectorConfig(
                                    type=selector.TextSelectorType.TEL
                                )
                            )
                        }
                    ),
                    errors=errors,
                )
            await self.async_set_unique_id(mobile)
            if self.source != config_entries.SOURCE_REAUTH:
                self._abort_if_unique_id_configured()
            session = async_get_clientsession(self.hass)
            self._api = YtGasApi(session)
            try:
                await self._send_code(mobile)
            except YtGasAuthError:
                errors["base"] = "auth"
            except YtGasApiError as err:
                _LOGGER.warning("ytgas send code failed: %s", err)
                errors["base"] = "sms_failed"
            except (YtGasError, aiohttp.ClientError, TimeoutError, OSError) as err:
                _LOGGER.warning("ytgas send code network error: %s", type(err).__name__)
                errors["base"] = "cannot_connect"
            else:
                self._mobile = mobile
                return await self.async_step_sms()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MOBILE): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.TEL)
                    )
                }
            ),
            errors=errors,
        )

    async def _send_code(self, mobile: str) -> None:
        """Send the SMS login code and record whether the gateway accepted it."""
        if self._api is None:
            raise YtGasError("api not initialised")
        await self._api.async_send_login_code(mobile)

    async def async_step_sms(self, user_input: dict[str, Any] | None = None):
        """Step 2: ask for the code and complete the login."""
        errors: dict[str, str] = {}
        if user_input is not None:
            code = str(user_input[CONF_SMS_CODE]).strip()
            try:
                data = await self._login(self._mobile, code)
            except YtGasAuthError:
                errors["base"] = "invalid_code"
            except YtGasApiError as err:
                _LOGGER.warning("ytgas login failed: %s", err.code)
                errors["base"] = "invalid_code"
            except (YtGasError, aiohttp.ClientError, TimeoutError, OSError) as err:
                _LOGGER.warning("ytgas login network error: %s", type(err).__name__)
                errors["base"] = "cannot_connect"
            else:
                return await self._create_or_update_entry(data)
        return self.async_show_form(
            step_id="sms",
            data_schema=vol.Schema(
                {vol.Required(CONF_SMS_CODE): str}
            ),
            errors=errors,
            description_placeholders={"mobile": self._mask(self._mobile)},
        )

    async def _login(self, mobile: str, code: str) -> dict[str, Any]:
        api = self._api
        if api is None:
            raise YtGasError("api not initialised")
        return await api.async_login(mobile, code)

    @staticmethod
    def _mask(mobile: str) -> str:
        if not re.fullmatch(MOBILE_PATTERN, mobile):
            return "****" if mobile else ""
        return f"{mobile[:3]}****{mobile[-4:]}"

    async def _create_or_update_entry(self, login_data: dict[str, Any]):
        api = self._api
        if api is None:
            return self.async_abort(reason="reauth_failed")
        entry = None
        if self.source == config_entries.SOURCE_REAUTH:
            entry = getattr(self, "_reauth_entry", None)
            if entry is None:
                entry_id = self.context.get("entry_id")
                entry = (
                    self.hass.config_entries.async_get_entry(entry_id)
                    if entry_id
                    else None
                )
            if entry is None:
                return self.async_abort(reason="reauth_failed")
        new_data = {
            CONF_MOBILE: self._mobile,
            CONF_ACCESS_TOKEN: api.access_token,
            CONF_AUTH_TOKEN: api.auth_token,
            CONF_PLAT_UID: api.plat_uid,
        }
        if entry is not None:
            return self.async_update_reload_and_abort(entry, data_updates=new_data)
        await self.async_set_unique_id(self._mobile)
        self._abort_if_unique_id_configured()
        masked = self._mask(self._mobile)
        return self.async_create_entry(title=f"烟台新奥燃气 {masked}", data=new_data)

    async def async_step_reauth(self, entry_data: dict[str, Any]):
        """Re-authenticate when the stored token expires.

        No side effects here (no SMS is sent): HA may dispatch this step
        whenever an entry fails to load, so we only remember the entry and
        show a confirmation screen first.
        """
        self._entry_data = dict(entry_data or {})
        entry_id = self.context.get("entry_id")
        entry = self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        if entry is not None:
            self._reauth_entry = entry
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        """Ask the user to confirm re-authentication before sending a code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            entry_data = dict(getattr(self, "_entry_data", None) or {})
            if not entry_data:
                entry_data = dict(self.context.get("entry_data") or {})
            if not entry_data and getattr(self, "_reauth_entry", None) is not None:
                entry_data = dict(self._reauth_entry.data)
            mobile = str(entry_data.get(CONF_MOBILE, "")).strip()
            if not re.fullmatch(MOBILE_PATTERN, mobile):
                return await self.async_step_user()
            if self._api is None:
                self._api = YtGasApi(async_get_clientsession(self.hass))
            try:
                await self._send_code(mobile)
            except YtGasAuthError:
                errors["base"] = "auth"
            except YtGasApiError as err:
                _LOGGER.warning("ytgas reauth send code failed: %s", err.code)
                errors["base"] = "sms_failed"
            except (YtGasError, aiohttp.ClientError, TimeoutError, OSError) as err:
                _LOGGER.warning("ytgas reauth send code network error: %s", type(err).__name__)
                errors["base"] = "cannot_connect"
            else:
                self._mobile = mobile
                await self.async_set_unique_id(mobile)
                return await self.async_step_sms()
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders={"mobile": self._reauth_mobile()}
        )

    def _reauth_mobile(self) -> str:
        """Best-effort masked mobile for the reauth confirmation screen."""
        for source in (
            getattr(self, "_entry_data", None),
            getattr(self, "_reauth_entry", None) and self._reauth_entry.data,
            self.context.get("entry_data"),
        ):
            if isinstance(source, dict) and source.get(CONF_MOBILE):
                return self._mask(str(source[CONF_MOBILE]))
        return ""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        # HA >= 2024.12 constructs OptionsFlow without args and injects
        # config_entry itself; the optional arg keeps 2024.11 working too.
        return YtGasOptionsFlow(config_entry)


class YtGasOptionsFlow(config_entries.OptionsFlow):
    """Polling interval / card selection options."""

    def __init__(self, entry: config_entries.ConfigEntry | None = None) -> None:
        self._entry = entry

    @property
    def entry(self) -> config_entries.ConfigEntry:
        if self._entry is None:
            self._entry = getattr(self, "config_entry", None)
        return self._entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_UPDATE_INTERVAL,
                        default=self.entry.options.get(
                            CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
                        ),
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_UPDATE_INTERVAL, max=MAX_UPDATE_INTERVAL),
                    ),
                    vol.Optional(
                        CONF_CARD_ID,
                        default=self.entry.options.get(
                            CONF_CARD_ID, self.entry.data.get(CONF_CARD_ID, "")
                        ),
                    ): str,
                }
            ),
        )
