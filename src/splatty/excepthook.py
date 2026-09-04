from __future__ import annotations

import sys
import threading
from typing import Optional

_previous_excepthook = None
_previous_threading_excepthook = None
_installed = False


def install() -> None:
    """Reports crashes that escape every other integration.

    Wraps `sys.excepthook` and `threading.excepthook`; the previous hooks still
    run afterwards, so crash output and exit semantics are unchanged.
    """
    global _previous_excepthook, _previous_threading_excepthook, _installed
    if _installed:
        return
    _previous_excepthook = sys.excepthook
    _previous_threading_excepthook = threading.excepthook
    sys.excepthook = _excepthook
    threading.excepthook = _threading_excepthook
    _installed = True


def uninstall() -> None:
    global _previous_excepthook, _previous_threading_excepthook, _installed
    if not _installed:
        return
    sys.excepthook = _previous_excepthook
    threading.excepthook = _previous_threading_excepthook
    _previous_excepthook = None
    _previous_threading_excepthook = None
    _installed = False


def _report(exception: Optional[BaseException], mechanism: str, level: str) -> None:
    import splatty

    if exception is None or not splatty.enabled():
        return
    try:
        splatty.capture_exception(exception, level=level, tags={"mechanism": mechanism})
        splatty.flush()
    except Exception:
        # A failure to report must not mask the original crash.
        pass


def _excepthook(exc_type, exc_value, exc_tb) -> None:
    _report(exc_value, "excepthook", "fatal")
    if _previous_excepthook is not None:
        _previous_excepthook(exc_type, exc_value, exc_tb)


def _threading_excepthook(args) -> None:
    _report(args.exc_value, "threading.excepthook", "error")
    if _previous_threading_excepthook is not None:
        _previous_threading_excepthook(args)
