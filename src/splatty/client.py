from __future__ import annotations

from typing import Optional

from .configuration import Configuration
from .event import build_exception_event, build_message_event
from .scrubber import Scrubber
from .transport import Transport


class Client:
    def __init__(self, configuration: Configuration):
        self.configuration = configuration
        self.transport = Transport(configuration)
        self._scrubber = Scrubber(configuration)

    def capture_exception(self, exception: BaseException, **scope) -> Optional[str]:
        event = build_exception_event(exception, self.configuration, scope=scope)
        return self._deliver(event)

    def capture_message(self, message: object, level: str = "info", **scope) -> Optional[str]:
        event = build_message_event(message, self.configuration, level=level, scope=scope)
        return self._deliver(event)

    def announce_release(self) -> None:
        release = self.configuration.release
        if not release:
            return
        self.transport.send_release(release, self.configuration.environment)

    def close(self) -> None:
        self.transport.close_connections()

    def _deliver(self, event: dict) -> Optional[str]:
        event = self._process(event)
        if not event:
            return None
        self.transport.send_envelope(event)
        return event.get("event_id")

    def _process(self, event: dict) -> Optional[dict]:
        event = self._scrubber.scrub(event)
        hook = self.configuration.before_send
        if hook is None:
            return event
        return hook(event)
