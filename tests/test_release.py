import splatty
from splatty import Transport


def announce_recorder(monkeypatch):
    announced = []

    def record(self, release, environment):
        announced.append((release, environment))
        return (202, b"")

    monkeypatch.setattr(Transport, "send_release", record)
    return announced


def test_release_announced_on_init(monkeypatch):
    announced = announce_recorder(monkeypatch)
    splatty.init(url="http://example.com", dsn="abc", environment="prod", release="1.2.3", logs=False)
    splatty.close()
    assert announced == [("1.2.3", "prod")]


def test_no_announcement_without_release(monkeypatch):
    announced = announce_recorder(monkeypatch)
    splatty.init(url="http://example.com", dsn="abc", logs=False)
    splatty.close()
    assert announced == []


def test_no_announcement_when_disabled(monkeypatch):
    announced = announce_recorder(monkeypatch)
    splatty.init(url="http://example.com", dsn="abc", release="1.2.3", enabled=False, logs=False)
    splatty.close()
    assert announced == []


def test_close_allows_a_new_announcement(monkeypatch):
    announced = announce_recorder(monkeypatch)
    splatty.init(url="http://example.com", dsn="abc", release="1.2.3", logs=False)
    splatty.close()
    splatty.init(url="http://example.com", dsn="abc", release="1.2.4", logs=False)
    splatty.close()
    assert announced == [("1.2.3", "development"), ("1.2.4", "development")]


def test_announcement_failure_is_swallowed(monkeypatch, caplog):
    def explode(self, release, environment):
        raise OSError("network down")

    monkeypatch.setattr(Transport, "send_release", explode)
    with caplog.at_level("WARNING", logger="splatty"):
        splatty.init(url="http://example.com", dsn="abc", release="1.2.3", logs=False)
        splatty.close()
    assert "release announcement failed" in caplog.text
