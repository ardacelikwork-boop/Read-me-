"""Errors shared by the local stock and local membership modules (V9.1, split out of localinv.py)."""
from opsadmin import Forbidden, Invalid, NotFound, OpsError, Stale


class Conflict(OpsError):
    status = 409


class NeedsOwner(Exception):
    """A verified Shopify event that must not be guessed at: the inbox dead-letters it at once with a critical alert."""
    permanent = True

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def E(code, msg, status=422, fields=None):
    cls = {403: Forbidden, 404: NotFound, 409: Conflict}.get(status, Invalid)
    if status == 409 and code == "stale":
        cls = Stale
    e = cls(code, msg, fields or {})
    e.status = status
    return e
