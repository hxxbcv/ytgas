"""Minimal config_entries stub for offline tests (never shipped)."""


class ConfigEntry:
    def __init__(self, entry_id="entry1", domain="ytgas", data=None, options=None, title="", unique_id=None, source="user"):
        self.entry_id = entry_id
        self.domain = domain
        self.data = dict(data or {})
        self.options = dict(options or {})
        self.title = title
        self.unique_id = unique_id
        self.source = source
        self.disabled_by = None
        self._unload = []
        self._listeners = []

    def async_on_unload(self, func):
        self._unload.append(func)
        return func

    def add_update_listener(self, func):
        self._listeners.append(func)
        return lambda: None


class AbortFlow(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class _ConfigEntries:
    def __init__(self):
        self.entries = {}

    def async_get_entry(self, entry_id):
        return self.entries.get(entry_id)

    async def async_forward_entry_setups(self, entry, platforms):
        return True

    async def async_unload_platforms(self, entry, platforms):
        return True

    async def async_reload(self, entry_id):
        return True


class ConfigFlow:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    def __init__(self, *args, **kwargs):
        self.hass = None
        self.context = {}
        self.source = "user"
        self.unique_id = None
        self._configured_unique_ids = set()

    @staticmethod
    def async_show_form(step_id, data_schema=None, errors=None, description_placeholders=None, **kwargs):
        return {"type": "form", "step_id": step_id, "data_schema": data_schema,
                "errors": errors or {}, "description_placeholders": description_placeholders or {}}

    @staticmethod
    def async_abort(reason, **kwargs):
        raise AbortFlow(reason)

    async def async_set_unique_id(self, unique_id, **kwargs):
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self, **kwargs):
        configured = getattr(self, "_configured_unique_ids", set())
        if self.unique_id in configured:
            raise AbortFlow("already_configured")
        return None

    def async_create_entry(self, title="", data=None, **kwargs):
        return {"type": "create_entry", "title": title, "data": data or {}}

    def async_update_reload_and_abort(self, entry, data=None, data_updates=None, **kwargs):
        return {"type": "abort_reauth_successful", "entry": entry,
                "data_updates": data_updates or data or {}}


class OptionsFlow:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    def __init__(self, *args, **kwargs):
        self.config_entry = None

    @staticmethod
    def async_show_form(step_id, data_schema=None, errors=None, **kwargs):
        return {"type": "form", "step_id": step_id, "data_schema": data_schema, "errors": errors or {}}

    @staticmethod
    def async_create_entry(title="", data=None, **kwargs):
        return {"type": "create_entry", "title": title, "data": data or {}}


SOURCE_REAUTH = "reauth"
SOURCE_USER = "user"
