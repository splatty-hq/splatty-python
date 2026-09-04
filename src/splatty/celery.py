from __future__ import annotations

import sys
from typing import Optional

from .jobs import encode_args

_connected = False


def install() -> None:
    """Reports failed Celery tasks via the `task_failure` signal.

    Only installs when Celery is already imported by the host app — Splatty
    never imports Celery on its own, mirroring how the Ruby SDK only hooks the
    job backends it finds loaded.
    """
    global _connected
    if _connected:
        return
    task_failure = _task_failure_signal()
    if task_failure is None:
        return
    task_failure.connect(_on_task_failure, weak=False)
    _connected = True


def uninstall() -> None:
    global _connected
    if not _connected:
        return
    task_failure = _task_failure_signal()
    if task_failure is not None:
        task_failure.disconnect(_on_task_failure)
    _connected = False


def _task_failure_signal():
    if "celery" not in sys.modules:
        return None
    try:
        from celery import signals
    except ImportError:
        return None
    return getattr(signals, "task_failure", None)


def _on_task_failure(
    sender=None, task_id=None, exception=None, args=None, kwargs=None, einfo=None, **_rest
) -> None:
    import splatty

    if exception is None or not splatty.enabled():
        return
    splatty.capture_exception(exception, **job_scope(sender, task_id, args, kwargs))


def job_scope(sender, task_id, args, kwargs) -> dict:
    task_name = getattr(sender, "name", None)

    tags = {"job_backend": "celery"}
    if task_name:
        tags["job_class"] = str(task_name)
    queue = _queue_of(sender)
    if queue:
        tags["job_queue"] = queue

    extra = {}
    if task_id:
        extra["job_id"] = str(task_id)
    retries = _retries_of(sender)
    if retries is not None:
        extra["job_retry_count"] = retries
    encoded = encode_args([list(args or []), dict(kwargs or {})])
    if encoded is not None:
        extra["job_args"] = encoded

    scope = {"tags": tags, "extra": extra}
    if task_name:
        scope["transaction"] = str(task_name)
    return scope


def _queue_of(sender) -> Optional[str]:
    request = getattr(sender, "request", None)
    delivery_info = getattr(request, "delivery_info", None)
    if isinstance(delivery_info, dict):
        routing_key = delivery_info.get("routing_key")
        if routing_key:
            return str(routing_key)
    return None


def _retries_of(sender) -> Optional[int]:
    request = getattr(sender, "request", None)
    retries = getattr(request, "retries", None)
    return retries if isinstance(retries, int) else None
