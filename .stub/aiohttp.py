"""Minimal aiohttp stub for offline tests (never shipped)."""


class ClientError(Exception):
    pass


class ClientConnectorError(ClientError):
    pass


class ClientConnectionError(ClientError):
    pass


class ServerDisconnectedError(ClientError):
    pass


class ServerTimeoutError(ClientError):
    pass


class ClientTimeout:
    def __init__(self, total=None, *args, **kwargs):
        self.total = total
