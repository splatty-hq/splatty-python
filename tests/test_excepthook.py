import sys
import threading
import types

import pytest

import splatty


def raised():
    try:
        raise RuntimeError("uncaught")
    except RuntimeError as e:
        return e


@pytest.fixture
def quiet_hooks():
    calls = []
    previous_sys = sys.excepthook
    previous_threading = threading.excepthook
    sys.excepthook = lambda *args: calls.append(("sys", args))
    threading.excepthook = lambda args: calls.append(("threading", args))
    yield calls
    splatty.close()
    sys.excepthook = previous_sys
    threading.excepthook = previous_threading


def test_excepthook_reports_and_chains(quiet_hooks, start_splatty):
    _, transport = start_splatty(capture_unhandled=True)
    error = raised()
    sys.excepthook(type(error), error, error.__traceback__)

    assert len(transport.envelopes) == 1
    event = transport.envelopes[0]
    assert event["level"] == "fatal"
    assert event["tags"] == {"mechanism": "excepthook"}
    assert [c[0] for c in quiet_hooks] == ["sys"]


def test_threading_excepthook_reports_and_chains(quiet_hooks, start_splatty):
    _, transport = start_splatty(capture_unhandled=True)
    error = raised()
    args = types.SimpleNamespace(
        exc_type=type(error), exc_value=error, exc_traceback=error.__traceback__, thread=None
    )
    threading.excepthook(args)

    assert len(transport.envelopes) == 1
    event = transport.envelopes[0]
    assert event["level"] == "error"
    assert event["tags"] == {"mechanism": "threading.excepthook"}
    assert [c[0] for c in quiet_hooks] == ["threading"]


def test_not_installed_by_default(quiet_hooks, start_splatty):
    _, transport = start_splatty()
    error = raised()
    sys.excepthook(type(error), error, error.__traceback__)
    assert transport.envelopes == []


def test_close_restores_previous_hooks(quiet_hooks, start_splatty):
    from splatty import excepthook

    start_splatty(capture_unhandled=True)
    assert sys.excepthook is excepthook._excepthook
    splatty.close()
    assert sys.excepthook is not excepthook._excepthook
    error = raised()
    sys.excepthook(type(error), error, error.__traceback__)
    assert [c[0] for c in quiet_hooks] == ["sys"]
