from __future__ import annotations

import logging
import os
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

DEFAULT_URL = "https://splatty.app"

_internal_logger = logging.getLogger("splatty")


class Configuration:
    def __init__(
        self,
        *,
        url: Optional[str] = None,
        dsn: Optional[str] = None,
        environment: Optional[str] = None,
        release: Optional[str] = None,
        enabled: bool = True,
        logs: bool = True,
        capture_unhandled: bool = False,
        send_default_pii: bool = False,
        context_lines: int = 5,
        server_name: Optional[str] = None,
        open_timeout: float = 5.0,
        read_timeout: float = 10.0,
        logger: Optional[logging.Logger] = None,
        before_send: Optional[Callable[[dict], Optional[dict]]] = None,
    ):
        self.url = url or os.environ.get("SPLATTY_URL") or DEFAULT_URL
        self.dsn = dsn or os.environ.get("SPLATTY_DSN")
        self.environment = (
            environment or os.environ.get("SPLATTY_ENVIRONMENT") or "development"
        )
        self.release = release or os.environ.get("SPLATTY_RELEASE")
        self.enabled = enabled
        self.logs = logs
        self.capture_unhandled = capture_unhandled
        self.send_default_pii = send_default_pii
        self.context_lines = context_lines
        self.server_name = server_name
        self.open_timeout = open_timeout
        self.read_timeout = read_timeout
        self.logger = logger
        self.before_send = before_send

    def validate(self) -> None:
        if not self.enabled:
            return
        if not self.url:
            return self.disable("config.url is required")
        if not self.dsn:
            return self.disable("config.dsn is required")
        try:
            parsed = urlsplit(self.url)
            valid = bool(parsed.scheme and parsed.hostname)
        except ValueError as e:
            return self.disable(f"config.url is invalid: {e}")
        if not valid:
            return self.disable("config.url must include scheme + host")

    def disable(self, message: str) -> None:
        self.enabled = False
        self.warn(f"[Splatty] disabled: {message}")

    def warn(self, message: str, *args: Any) -> None:
        (self.logger or _internal_logger).warning(message, *args)

    def is_enabled(self) -> bool:
        return bool(self.enabled and self.dsn and self.url)

    def envelope_url(self) -> str:
        return f"{self.url.rstrip('/')}/api/envelope"

    def dsn_key(self) -> str:
        return self.dsn or ""
