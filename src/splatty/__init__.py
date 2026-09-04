from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from . import celery as celery_integration
from . import excepthook
from .client import Client
from .configuration import DEFAULT_URL, Configuration
from .jobs import MAX_ARGS_LENGTH, encode_args
from .line_cache import LineCache
from .logs import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_FLUSH_INTERVAL,
    DEFAULT_QUEUE_LIMIT,
    INTAKE_PATH_PATTERN,
    LogHandler,
    map_level,
)
from .scrubber import FILTERED, SENSITIVE_HEADER_PATTERN, Scrubber
from .transport import Transport
from .version import SDK_NAME, VERSION

__all__ = [
    "init",
    "capture_exception",
    "capture_message",
    "client",
    "configuration",
    "enabled",
    "flush",
    "close",
    "Client",
    "Configuration",
    "Transport",
    "Scrubber",
    "LineCache",
    "LogHandler",
    "map_level",
    "encode_args",
    "DEFAULT_URL",
    "FILTERED",
    "SENSITIVE_HEADER_PATTERN",
    "INTAKE_PATH_PATTERN",
    "MAX_ARGS_LENGTH",
    "DEFAULT_BATCH_SIZE",
    "DEFAULT_FLUSH_INTERVAL",
    "DEFAULT_QUEUE_LIMIT",
    "SDK_NAME",
    "VERSION",
]

CAPTURED_ATTR = "__splatty_captured__"

# How long `close` waits for an in-flight release announcement to land.
RELEASE_ANNOUNCEMENT_TIMEOUT = 5.0

_client: Optional[Client] = None
_log_handler: Optional[LogHandler] = None
_release_thread: Optional[threading.Thread] = None
_release_announced = False


def init(
    configure: Optional[Callable[[Configuration], None]] = None,
    *,
    log_options: Optional[dict] = None,
    **options,
) -> Client:
    """Configures the SDK and installs the integrations the config asks for.

    Never raises on bad configuration: an invalid URL or missing DSN logs one
    warning and turns every capture into a no-op, so misconfiguring Splatty
    can't stop the host app from booting.
    """
    global _client

    created_configuration = Configuration(**options)
    if configure is not None:
        configure(created_configuration)
    created_configuration.validate()

    _client = Client(created_configuration)

    if created_configuration.is_enabled():
        if created_configuration.logs:
            _install_log_handler(log_options)
        if created_configuration.capture_unhandled:
            excepthook.install()
        celery_integration.install()
        _announce_release()

    return _client


def _announce_release() -> None:
    """Tells Splatty this version is now serving, so a deploy shows up without
    waiting for the app to log or raise something first. Fire-and-forget: a
    booting process must not wait on the network, and a Splatty outage must not
    hold up the boot it is reporting. Every process of a deploy announces; the
    server keeps one deployment per release and environment.
    """
    global _release_thread, _release_announced
    if _release_announced:
        return
    if _client is None or not _client.configuration.release:
        return

    _release_announced = True
    _release_thread = threading.Thread(
        target=_announce_release_now, name="splatty-release", daemon=True
    )
    _release_thread.start()


def _announce_release_now() -> None:
    try:
        _client.announce_release()
    except Exception as e:
        _warn(f"[Splatty] release announcement failed: {type(e).__name__}: {e}")


def client() -> Optional[Client]:
    return _client


def configuration() -> Optional[Configuration]:
    return _client.configuration if _client else None


def enabled() -> bool:
    return _client is not None and _client.configuration.is_enabled()


def capture_exception(exception: BaseException, **scope) -> Optional[str]:
    if not enabled():
        return None
    if _already_captured(exception):
        return None
    _mark_captured(exception)
    return _client.capture_exception(exception, **scope)


def capture_message(message: object, level: str = "info", **scope) -> Optional[str]:
    if not enabled():
        return None
    return _client.capture_message(message, level=level, **scope)


def flush() -> None:
    """Ships anything the log handler still has queued."""
    if _log_handler is not None:
        _log_handler.flush()


def close() -> None:
    """Flushes pending logs, removes the installed integrations and drops the client."""
    global _client, _release_thread, _release_announced
    if _release_thread is not None:
        _release_thread.join(RELEASE_ANNOUNCEMENT_TIMEOUT)
        _release_thread = None
    _release_announced = False
    _uninstall_log_handler()
    excepthook.uninstall()
    celery_integration.uninstall()
    if _client is not None:
        _client.close()
        _client = None


def _already_captured(exception: BaseException) -> bool:
    return isinstance(exception, BaseException) and getattr(
        exception, CAPTURED_ATTR, False
    )


def _mark_captured(exception: BaseException) -> None:
    if not isinstance(exception, BaseException):
        return
    try:
        setattr(exception, CAPTURED_ATTR, True)
    except Exception:
        pass


def _install_log_handler(log_options: Optional[dict]) -> None:
    global _log_handler
    if _log_handler is not None:
        return
    _log_handler = LogHandler(**(log_options or {}))
    logging.getLogger().addHandler(_log_handler)


def _uninstall_log_handler() -> None:
    global _log_handler
    if _log_handler is None:
        return
    logging.getLogger().removeHandler(_log_handler)
    # Close before dropping the client so the final batch can still be sent.
    _log_handler.close()
    _log_handler = None


def log_handler() -> Optional[LogHandler]:
    return _log_handler


def _warn(message: str) -> None:
    config = configuration()
    if config is not None:
        config.warn(message)
    else:
        logging.getLogger("splatty").warning(message)
