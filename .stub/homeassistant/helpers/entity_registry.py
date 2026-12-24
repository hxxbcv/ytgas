class RegistryEntry:
    def __init__(self, entity_id, unique_id, platform="ytgas", config_entry_id=None, disabled_by=None, domain="sensor"):
        self.entity_id = entity_id
        self.unique_id = unique_id
        self.platform = platform
        self.config_entry_id = config_entry_id
        self.disabled_by = disabled_by
        self.domain = domain


class Registry:
    def __init__(self):
        self.entities = {}

    def async_get_entity_id(self, domain, platform, unique_id):
        for reg in self.entities.values():
            if reg.domain == domain and reg.platform == platform and reg.unique_id == unique_id:
                return reg.entity_id
        return None

    def async_remove(self, entity_id):
        self.entities.pop(entity_id, None)


class RegistryEntryDisabler:
    INTEGRATION = "integration"
    USER = "user"


def async_get(hass):
    return getattr(hass, "entity_registry", None)
