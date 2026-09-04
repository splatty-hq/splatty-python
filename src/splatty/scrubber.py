from __future__ import annotations

import re

from .configuration import Configuration

FILTERED = "[Filtered]"
SENSITIVE_HEADER_PATTERN = re.compile(
    r"authoriz|cookie|csrf|xsrf|secret|token|password|api[-_]?key|session", re.IGNORECASE
)


class Scrubber:
    def __init__(self, configuration: Configuration):
        self.configuration = configuration

    def scrub(self, event: dict) -> dict:
        if self.configuration.send_default_pii:
            return event
        if not isinstance(event, dict):
            return event

        request = event.get("request")
        if isinstance(request, dict):
            self._scrub_headers(request.get("headers"))
        return event

    def _scrub_headers(self, headers) -> None:
        if not isinstance(headers, dict):
            return
        for name in headers:
            if SENSITIVE_HEADER_PATTERN.search(str(name)):
                headers[name] = FILTERED
