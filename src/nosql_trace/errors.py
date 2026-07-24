import re

_URI_USERINFO_RE = re.compile(r"://[^@/\s]+@")


def _redact_uri_userinfo(message: str) -> str:
    return _URI_USERINFO_RE.sub("://***@", message)


class AgentLogError(Exception):
    """Base class for all nosql_trace errors."""


class ConfigurationError(AgentLogError):
    """Raised by configure() for invalid configuration. The one call site
    allowed to raise into caller code."""


class DeliveryError(AgentLogError):
    """Raised internally by sinks to signal a delivery failure; caught and
    classified (transient vs permanent) by the flush worker. Never escapes
    to application code."""

    def __init__(self, message: str, *, transient: bool):
        super().__init__(_redact_uri_userinfo(message))
        self.transient = transient
