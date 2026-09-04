import re

import pytest

from splatty import Configuration
from splatty.event import build_exception_event, build_message_event


@pytest.fixture
def config():
    config = Configuration(url="http://localhost:3000", dsn="abc123", environment="test", release="0.0.1")
    config.validate()
    return config


def raise_and_capture():
    try:
        raise RuntimeError("boom")
    except RuntimeError as e:
        return e


def test_build_exception_event_shapes_payload(config):
    event = build_exception_event(raise_and_capture(), config)

    assert re.fullmatch(r"[a-f0-9]{32}", event["event_id"])
    assert event["platform"] == "python"
    assert event["environment"] == "test"
    assert event["release"] == "0.0.1"
    assert event["level"] == "error"
    assert event["contexts"]["runtime"]["name"] == "python"
    assert len(event["exception"]["values"]) == 1

    value = event["exception"]["values"][0]
    assert value["type"] == "RuntimeError"
    assert value["value"] == "boom"
    assert any(isinstance(f["lineno"], int) for f in value["stacktrace"]["frames"])


def test_frames_include_source_context(config):
    event = build_exception_event(raise_and_capture(), config)
    frame = event["exception"]["values"][0]["stacktrace"]["frames"][-1]

    assert frame["abs_path"] == __file__
    assert frame["context_line"].strip() == 'raise RuntimeError("boom")'
    assert len(frame["pre_context"]) == 5
    assert len(frame["post_context"]) == 5
    assert any("def raise_and_capture" in line for line in frame["pre_context"])
    assert frame["in_app"] is True


def test_context_lines_zero_disables_source_context(config):
    config.context_lines = 0
    event = build_exception_event(raise_and_capture(), config)
    frame = event["exception"]["values"][0]["stacktrace"]["frames"][-1]

    assert frame["abs_path"] == __file__
    assert "context_line" not in frame


def test_unwraps_explicit_cause_chain(config):
    try:
        try:
            raise RuntimeError("inner")
        except RuntimeError as inner:
            raise ValueError("outer") from inner
    except ValueError as e:
        error = e

    event = build_exception_event(error, config)
    types = [v["type"] for v in event["exception"]["values"]]
    assert types == ["RuntimeError", "ValueError"]


def test_unwraps_implicit_context_chain(config):
    try:
        try:
            raise RuntimeError("inner")
        except RuntimeError:
            raise ValueError("outer")
    except ValueError as e:
        error = e

    event = build_exception_event(error, config)
    types = [v["type"] for v in event["exception"]["values"]]
    assert types == ["RuntimeError", "ValueError"]


def test_respects_suppressed_context(config):
    try:
        try:
            raise RuntimeError("inner")
        except RuntimeError:
            raise ValueError("outer") from None
    except ValueError as e:
        error = e

    event = build_exception_event(error, config)
    types = [v["type"] for v in event["exception"]["values"]]
    assert types == ["ValueError"]


def test_message_event_uses_level_and_message_shape(config):
    event = build_message_event(
        "hello", config, level="warn", scope={"tags": {"region": "us"}}
    )
    assert event["level"] == "warn"
    assert event["message"]["formatted"] == "hello"
    assert event["tags"] == {"region": "us"}


def test_scope_request_passed_through(config):
    event = build_message_event(
        "x", config, scope={"request": {"url": "/x", "method": "GET"}}
    )
    assert event["request"]["url"] == "/x"


def test_scope_transaction_and_extra(config):
    event = build_exception_event(
        raise_and_capture(),
        config,
        scope={"transaction": "Job", "extra": {"job_id": "1"}},
    )
    assert event["transaction"] == "Job"
    assert event["extra"] == {"job_id": "1"}
