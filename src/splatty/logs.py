from __future__ import annotations

import logging
import re
import socket
import threading
from typing import Optional

DEFAULT_BATCH_SIZE = 100
DEFAULT_FLUSH_INTERVAL = 15.0
DEFAULT_QUEUE_LIMIT = 5_000

# Drop log entries describing requests to Splatty's own intake endpoints.
# Without this, dogfooded apps (the Splatty server logging to itself) generate
# a positive feedback loop: every shipped batch becomes a new set of request
# logs, which become another batch, etc.
INTAKE_PATH_PATTERN = re.compile(r"^/api/(?:\d+/)?(?:logs|metrics|envelope)/?$")

# LogRecord attributes that are not user-supplied extras.
_RECORD_ATTRS = frozenset(
    (
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
        "message",
        "asctime",
    )
)


def map_level(levelno: int) -> str:
    if levelno >= logging.CRITICAL:
        return "fatal"
    if levelno >= logging.ERROR:
        return "error"
    if levelno >= logging.WARNING:
        return "warn"
    if levelno >= logging.INFO:
        return "info"
    return "debug"


class LogHandler(logging.Handler):
    """Buffers records and ships them as `log` envelope items on an interval.

    The Python counterpart of the Ruby SDK's SemanticLogger appender: a
    drop-oldest bounded queue, a background flusher thread, and a final drain
    on close so shutdown never loses the last batch.
    """

    def __init__(
        self,
        level: int = logging.NOTSET,
        batch_size: int = DEFAULT_BATCH_SIZE,
        flush_interval: float = DEFAULT_FLUSH_INTERVAL,
        queue_limit: int = DEFAULT_QUEUE_LIMIT,
        host: Optional[str] = None,
    ):
        super().__init__(level=level)
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.queue_limit = queue_limit
        self.host = host or socket.gethostname()
        self._queue: list[dict] = []
        self._queue_lock = threading.Lock()
        self._drain_lock = threading.Lock()
        self._wakeup = threading.Event()
        self._running = True
        self._dispatching = threading.local()
        self._worker = threading.Thread(
            target=self._run, name="splatty-log-flusher", daemon=True
        )
        self._worker.start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            from . import enabled

            if not self._running or not enabled():
                return
            if getattr(self._dispatching, "active", False):
                return
            if record.name == "splatty" or record.name.startswith("splatty."):
                return
            entry = self._build_entry(record)
            if self._intake_request(entry):
                return
            with self._queue_lock:
                if len(self._queue) >= self.queue_limit:
                    self._queue.pop(0)
                self._queue.append(entry)
                full = len(self._queue) >= self.batch_size
            if full:
                self._wakeup.set()
        except Exception:
            self.handleError(record)

    def flush(self) -> None:
        self._drain()

    def close(self) -> None:
        self._running = False
        self._wakeup.set()
        if self._worker.is_alive() and self._worker is not threading.current_thread():
            self._worker.join(2)
        self._drain()
        super().close()

    @property
    def size(self) -> int:
        with self._queue_lock:
            return len(self._queue)

    def _intake_request(self, entry: dict) -> bool:
        path = entry.get("path") or ""
        return bool(path) and INTAKE_PATH_PATTERN.match(path) is not None

    def _run(self) -> None:
        while self._running:
            self._wakeup.wait(self.flush_interval)
            self._wakeup.clear()
            try:
                self._drain()
            except Exception:
                pass

    def _drain(self) -> None:
        with self._drain_lock:
            while True:
                with self._queue_lock:
                    batch = self._queue[: self.batch_size * 4]
                    del self._queue[: self.batch_size * 4]
                if not batch:
                    return
                self._dispatch(batch)

    def _dispatch(self, batch: list[dict]) -> None:
        from . import client, enabled

        current = client()
        if current is None or not enabled():
            return
        self._dispatching.active = True
        try:
            current.transport.send_logs(host=self.host, logs=batch)
        finally:
            self._dispatching.active = False

    def _build_entry(self, record: logging.LogRecord) -> dict:
        from . import configuration

        config = configuration()
        fields = _stringify_fields(
            {
                key: value
                for key, value in record.__dict__.items()
                if key not in _RECORD_ATTRS
            }
        )
        return {
            "timestamp": int(record.created * 1000),
            "level": map_level(record.levelno),
            "message": _build_message(_safe_message(record), fields),
            "request_id": _extract_str(fields, "request_id"),
            "method": _extract_str(fields, "method"),
            "path": _extract_str(fields, "path"),
            "status": _extract_int(fields, "status"),
            "duration_ms": _extract_float(fields, "duration_ms")
            or _extract_float(fields, "duration"),
            "controller": _extract_str(fields, "controller"),
            "action": _extract_str(fields, "action"),
            "environment": config.environment if config else "",
            "release": (config.release if config else None) or "",
            "host": self.host,
            "fields": fields,
        }


def _safe_message(record: logging.LogRecord) -> str:
    try:
        return record.getMessage()
    except Exception:
        return str(record.msg)


def _build_message(message: str, fields: dict[str, str]) -> str:
    sql = fields.get("sql", "").strip()
    if not sql:
        return message
    return sql if not message else f"{message} — {sql}"


def _stringify_fields(source: dict) -> dict[str, str]:
    return {
        str(key): value if isinstance(value, str) else repr(value)
        for key, value in source.items()
    }


def _extract_str(fields: dict[str, str], key: str) -> str:
    return fields.pop(key, "")


def _extract_int(fields: dict[str, str], key: str) -> int:
    value = fields.pop(key, None)
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _extract_float(fields: dict[str, str], key: str) -> Optional[float]:
    if key not in fields:
        return None
    value = fields.pop(key)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
