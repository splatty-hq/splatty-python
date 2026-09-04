import pytest

import splatty


class FakeTransport:
    def __init__(self):
        self.envelopes = []
        self.log_batches = []
        self.releases = []

    def send_envelope(self, event):
        self.envelopes.append(event)
        return (202, b"")

    def send_logs(self, host, logs):
        self.log_batches.append({"host": host, "logs": list(logs)})
        return (202, b"")

    def send_release(self, release, environment):
        self.releases.append((release, environment))
        return (202, b"")

    def close_connections(self):
        pass


@pytest.fixture(autouse=True)
def clean_slate(monkeypatch):
    for name in ("SPLATTY_URL", "SPLATTY_DSN", "SPLATTY_ENVIRONMENT", "SPLATTY_RELEASE"):
        monkeypatch.delenv(name, raising=False)
    yield
    splatty.close()


@pytest.fixture
def start_splatty():
    def start(**overrides):
        splatty.close()
        options = {
            "url": "http://example.com",
            "dsn": "abc",
            "environment": "test",
            "logs": False,
        }
        options.update(overrides)
        client = splatty.init(**options)
        transport = FakeTransport()
        client.transport = transport
        return client, transport

    return start
