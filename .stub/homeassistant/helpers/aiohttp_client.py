def async_get_clientsession(hass):
    return getattr(hass, "session", None)
