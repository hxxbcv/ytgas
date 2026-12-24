class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator


class DataUpdateCoordinator:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, hass=None, logger=None, name=None, update_interval=None, config_entry=None, **kwargs):
        self.hass = hass
        self.logger = logger
        self.name = name
        self.update_interval = update_interval
        self.config_entry = config_entry
        self.data = None
        self.last_update_success = True
        self.last_exception = None
        self.failures = 0

    async def _async_update_data(self):
        raise NotImplementedError

    async def async_config_entry_first_refresh(self):
        try:
            self.data = await self._async_update_data()
            self.last_update_success = True
            self.last_exception = None
        except Exception as err:  # noqa: BLE001 - mirrors HA behaviour
            self.last_update_success = False
            self.last_exception = err
            if type(err).__name__ == "ConfigEntryAuthFailed":
                raise
            raise

    async def async_refresh(self):
        await self.async_config_entry_first_refresh()


class UpdateFailed(Exception):
    pass
