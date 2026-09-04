import sys
import types

import pytest

import splatty
from splatty import celery as celery_integration


class FakeSignal:
    def __init__(self):
        self.receivers = []

    def connect(self, receiver, weak=None):
        self.receivers.append(receiver)

    def disconnect(self, receiver):
        self.receivers.remove(receiver)

    def send(self, **kwargs):
        for receiver in list(self.receivers):
            receiver(**kwargs)


@pytest.fixture
def fake_celery(monkeypatch):
    signal = FakeSignal()
    celery = types.ModuleType("celery")
    signals = types.ModuleType("celery.signals")
    signals.task_failure = signal
    celery.signals = signals
    monkeypatch.setitem(sys.modules, "celery", celery)
    monkeypatch.setitem(sys.modules, "celery.signals", signals)
    yield signal
    celery_integration.uninstall()


def fake_task(name="app.tasks.send_email", queue="mailers", retries=2):
    request = types.SimpleNamespace(
        delivery_info={"routing_key": queue}, retries=retries
    )
    return types.SimpleNamespace(name=name, request=request)


def boom():
    try:
        raise RuntimeError("task failed")
    except RuntimeError as e:
        return e


def test_init_connects_when_celery_is_loaded(fake_celery, start_splatty):
    _, transport = start_splatty()
    assert fake_celery.receivers

    fake_celery.send(
        sender=fake_task(),
        task_id="tid-1",
        exception=boom(),
        args=(1,),
        kwargs={"to": "x"},
    )

    assert len(transport.envelopes) == 1
    event = transport.envelopes[0]
    assert event["tags"] == {
        "job_backend": "celery",
        "job_class": "app.tasks.send_email",
        "job_queue": "mailers",
    }
    assert event["transaction"] == "app.tasks.send_email"
    assert event["extra"]["job_id"] == "tid-1"
    assert event["extra"]["job_retry_count"] == 2
    assert event["extra"]["job_args"] == '[[1], {"to": "x"}]'


def test_close_disconnects(fake_celery, start_splatty):
    start_splatty()
    assert fake_celery.receivers
    splatty.close()
    assert fake_celery.receivers == []


def test_install_without_celery_is_noop(monkeypatch):
    monkeypatch.delitem(sys.modules, "celery", raising=False)
    celery_integration.install()
    assert celery_integration._connected is False


def test_handler_survives_bare_sender(fake_celery, start_splatty):
    _, transport = start_splatty()
    fake_celery.send(sender=None, task_id=None, exception=boom(), args=None, kwargs=None)
    assert len(transport.envelopes) == 1
    assert transport.envelopes[0]["tags"] == {"job_backend": "celery"}
