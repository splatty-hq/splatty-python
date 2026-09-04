from __future__ import annotations

import os
import platform
import socket
import traceback
import uuid
from datetime import datetime, timezone
from types import TracebackType
from typing import Optional

from .configuration import Configuration
from .line_cache import LineCache

_line_cache = LineCache()

_LIBRARY_PATH_MARKERS = ("/site-packages/", "/dist-packages/", "/lib/python")


def line_cache() -> LineCache:
    return _line_cache


def build_exception_event(
    exception: BaseException, configuration: Configuration, scope: Optional[dict] = None
) -> dict:
    scope = scope or {}
    event = _base_payload(configuration, scope)
    event["level"] = scope.get("level") or "error"
    event["exception"] = {"values": _exception_chain(exception, configuration)}
    return event


def build_message_event(
    message: object,
    configuration: Configuration,
    level: str = "info",
    scope: Optional[dict] = None,
) -> dict:
    scope = scope or {}
    event = _base_payload(configuration, scope)
    event["level"] = str(level)
    event["message"] = {"formatted": str(message)}
    return event


def _base_payload(configuration: Configuration, scope: dict) -> dict:
    payload = {
        "event_id": uuid.uuid4().hex,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platform": "python",
        "environment": configuration.environment,
        "release": configuration.release,
        "server_name": configuration.server_name or socket.gethostname(),
        "sdk": _sdk(),
        "transaction": scope.get("transaction"),
        "tags": scope.get("tags") or {},
        "extra": scope.get("extra") or {},
        "contexts": _contexts(scope),
        "request": scope.get("request"),
    }
    return {key: value for key, value in payload.items() if value is not None}


def _sdk() -> dict:
    from .version import SDK_NAME, VERSION

    return {"name": SDK_NAME, "version": VERSION}


def _contexts(scope: dict) -> dict:
    return {
        "runtime": {"name": "python", "version": platform.python_version()},
        **(scope.get("contexts") or {}),
    }


def _exception_chain(exception: BaseException, configuration: Configuration) -> list[dict]:
    chain: list[dict] = []
    current: Optional[BaseException] = exception
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.insert(0, _exception_value(current, configuration))
        current = _cause_of(current)
    return chain


def _cause_of(exception: BaseException) -> Optional[BaseException]:
    if exception.__cause__ is not None:
        return exception.__cause__
    if not exception.__suppress_context__:
        return exception.__context__
    return None


def _exception_value(exception: BaseException, configuration: Configuration) -> dict:
    return {
        "type": type(exception).__name__,
        "value": str(exception),
        "stacktrace": {"frames": _frames(exception.__traceback__, configuration)},
    }


def _frames(tb: Optional[TracebackType], configuration: Configuration) -> list[dict]:
    return [
        _frame(frame, lineno, configuration) for frame, lineno in traceback.walk_tb(tb)
    ]


def _frame(frame, lineno: int, configuration: Configuration) -> dict:
    filename = frame.f_code.co_filename
    built = {
        "filename": _short_filename(filename),
        "abs_path": filename,
        "function": frame.f_code.co_name,
        "lineno": lineno,
        "in_app": _in_app(filename),
    }
    context = _line_cache.context(filename, lineno, configuration.context_lines)
    if context:
        built.update(context)
    return built


def _app_roots() -> tuple[str, ...]:
    return ("/app/", os.getcwd() + os.sep)


def _short_filename(path: Optional[str]) -> Optional[str]:
    if not path:
        return path
    for root in _app_roots():
        if path.startswith(root):
            return path[len(root) :]
    return path


def _in_app(path: Optional[str]) -> bool:
    if not path:
        return False
    if not path.startswith(_app_roots()):
        return False
    return not any(marker in path for marker in _LIBRARY_PATH_MARKERS)
