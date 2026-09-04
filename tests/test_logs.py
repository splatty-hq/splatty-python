import logging
import threading
import time

import pytest

import splatty
from splatty import LogHandler, map_level


@pytest.fixture
def handler(start_splatty):
    _, transport = start_splatty()
    handler = LogHandler(host="test-host", flush_interval=3600)
    yield handler, transport
    handler.close()


def make_logger(handler):
    logger = logging.getLogger(f"myapp.{id(handler)}")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addHandler(handler)
    return logger


def batch_of(transport, index=0):
    return transport.log_batches[index]["logs"]


def test_flush_ships_queued_entries(handler):
    handler, transport = handler
    logger = make_logger(handler)
    logger.info("one")
    logger.info("two")
    assert handler.size == 2
    handler.flush()
    assert handler.size == 0
    assert len(transport.log_batches) == 1
    assert [e["message"] for e in batch_of(transport)] == ["one", "two"]
    assert transport.log_batches[0]["host"] == "test-host"


def test_entry_shape_and_field_extraction(handler):
    handler, transport = handler
    logger = make_logger(handler)
    logger.info(
        "Completed",
        extra={
            "request_id": "r1",
            "method": "GET",
            "path": "/users",
            "status": 200,
            "duration_ms": 12.5,
            "controller": "UsersController",
            "action": "index",
            "custom": {"a": 1},
        },
    )
    handler.flush()

    entry = batch_of(transport)[0]
    assert entry["message"] == "Completed"
    assert entry["level"] == "info"
    assert entry["request_id"] == "r1"
    assert entry["method"] == "GET"
    assert entry["path"] == "/users"
    assert entry["status"] == 200
    assert entry["duration_ms"] == 12.5
    assert entry["controller"] == "UsersController"
    assert entry["action"] == "index"
    assert entry["environment"] == "test"
    assert entry["host"] == "test-host"
    assert entry["fields"] == {"custom": "{'a': 1}"}
    assert isinstance(entry["timestamp"], int)


def test_sql_field_is_appended_to_message(handler):
    handler, transport = handler
    logger = make_logger(handler)
    logger.debug("User Load", extra={"sql": "SELECT * FROM users"})
    handler.flush()
    assert batch_of(transport)[0]["message"] == "User Load — SELECT * FROM users"


def test_level_mapping():
    assert map_level(logging.DEBUG) == "debug"
    assert map_level(logging.INFO) == "info"
    assert map_level(logging.WARNING) == "warn"
    assert map_level(logging.ERROR) == "error"
    assert map_level(logging.CRITICAL) == "fatal"
    assert map_level(5) == "debug"


def test_intake_paths_are_dropped(handler):
    handler, transport = handler
    logger = make_logger(handler)
    logger.info("x", extra={"path": "/api/envelope"})
    logger.info("x", extra={"path": "/api/123/logs"})
    logger.info("x", extra={"path": "/api/other"})
    handler.flush()
    assert [e["path"] for e in batch_of(transport)] == ["/api/other"]


def test_splatty_internal_records_are_dropped(handler):
    handler, _ = handler
    record = logging.LogRecord("splatty", logging.WARNING, __file__, 1, "internal", None, None)
    handler.emit(record)
    record = logging.LogRecord("splatty.transport", logging.WARNING, __file__, 1, "internal", None, None)
    handler.emit(record)
    assert handler.size == 0


def test_queue_limit_drops_oldest(start_splatty):
    start_splatty()
    handler = LogHandler(queue_limit=3, flush_interval=3600)
    try:
        logger = make_logger(handler)
        for n in range(5):
            logger.info("m%d", n)
        assert handler.size == 3
    finally:
        handler.close()


def test_reaching_batch_size_wakes_the_worker(start_splatty):
    _, transport = start_splatty()
    shipped = threading.Event()
    original = transport.send_logs

    def notify(host, logs):
        result = original(host, logs)
        shipped.set()
        return result

    transport.send_logs = notify
    handler = LogHandler(batch_size=2, flush_interval=3600)
    try:
        logger = make_logger(handler)
        logger.info("one")
        logger.info("two")
        assert shipped.wait(2)
        assert len(batch_of(transport)) == 2
    finally:
        handler.close()


def test_interval_flush(start_splatty):
    _, transport = start_splatty()
    shipped = threading.Event()
    original = transport.send_logs

    def notify(host, logs):
        result = original(host, logs)
        shipped.set()
        return result

    transport.send_logs = notify
    handler = LogHandler(flush_interval=0.05)
    try:
        make_logger(handler).info("tick")
        assert shipped.wait(2)
    finally:
        handler.close()


def test_close_drains_remaining_entries(start_splatty):
    _, transport = start_splatty()
    handler = LogHandler(flush_interval=3600)
    make_logger(handler).info("last words")
    handler.close()
    assert [e["message"] for e in batch_of(transport)] == ["last words"]


def test_emit_is_noop_when_splatty_disabled():
    splatty.close()
    handler = LogHandler(flush_interval=3600)
    try:
        make_logger(handler).info("dropped")
        assert handler.size == 0
    finally:
        handler.close()


def test_init_installs_handler_on_root_logger(start_splatty):
    start_splatty(logs=True)
    root_handlers = logging.getLogger().handlers
    assert any(isinstance(h, LogHandler) for h in root_handlers)
    assert splatty.log_handler() is not None
    splatty.close()
    assert splatty.log_handler() is None
    assert not any(isinstance(h, LogHandler) for h in logging.getLogger().handlers)


def test_flush_helper_ships_via_installed_handler(start_splatty):
    client, _ = start_splatty(logs=True)
    transport = client.transport
    handler = splatty.log_handler()
    record = logging.LogRecord("myapp", logging.INFO, __file__, 1, "hello", None, None)
    record.created = time.time()
    handler.emit(record)
    splatty.flush()
    assert len(transport.log_batches) == 1
