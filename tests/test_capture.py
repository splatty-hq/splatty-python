import splatty


def boom():
    try:
        raise RuntimeError("boom")
    except RuntimeError as e:
        return e


def test_capture_exception_sends_envelope(start_splatty):
    _, transport = start_splatty()
    event_id = splatty.capture_exception(boom())
    assert event_id
    assert len(transport.envelopes) == 1
    assert transport.envelopes[0]["event_id"] == event_id


def test_exception_is_only_captured_once(start_splatty):
    _, transport = start_splatty()
    error = boom()
    assert splatty.capture_exception(error)
    assert splatty.capture_exception(error) is None
    assert len(transport.envelopes) == 1


def test_capture_message(start_splatty):
    _, transport = start_splatty()
    event_id = splatty.capture_message("hello", level="warning")
    assert event_id
    event = transport.envelopes[0]
    assert event["message"]["formatted"] == "hello"
    assert event["level"] == "warning"


def test_before_send_can_drop_events(start_splatty):
    _, transport = start_splatty(before_send=lambda event: None)
    assert splatty.capture_exception(boom()) is None
    assert transport.envelopes == []


def test_before_send_can_mutate_events(start_splatty):
    def add_tag(event):
        event.setdefault("tags", {})["team"] = "core"
        return event

    _, transport = start_splatty(before_send=add_tag)
    splatty.capture_exception(boom())
    assert transport.envelopes[0]["tags"]["team"] == "core"


def test_capture_is_noop_when_disabled(start_splatty):
    _, transport = start_splatty(enabled=False)
    assert splatty.capture_exception(boom()) is None
    assert splatty.capture_message("x") is None
    assert transport.envelopes == []
    assert not splatty.enabled()


def test_init_without_dsn_disables_instead_of_raising(caplog):
    with caplog.at_level("WARNING", logger="splatty"):
        client = splatty.init(url="http://example.com")
    assert client is not None
    assert not splatty.enabled()
    assert splatty.capture_exception(boom()) is None


def test_init_with_malformed_url_disables_instead_of_raising(caplog):
    with caplog.at_level("WARNING", logger="splatty"):
        splatty.init(url="http://[::1", dsn="abc")
    assert not splatty.enabled()


def test_capture_before_init_is_noop():
    splatty.close()
    assert splatty.capture_exception(boom()) is None
    assert splatty.capture_message("x") is None


def test_request_headers_are_scrubbed_on_capture(start_splatty):
    _, transport = start_splatty()
    splatty.capture_exception(
        boom(),
        request={"url": "/x", "headers": {"Authorization": "Bearer s3cret", "Accept": "*/*"}},
    )
    headers = transport.envelopes[0]["request"]["headers"]
    assert headers["Authorization"] == "[Filtered]"
    assert headers["Accept"] == "*/*"


def test_close_drops_client(start_splatty):
    start_splatty()
    splatty.close()
    assert splatty.client() is None
    assert splatty.configuration() is None
    assert not splatty.enabled()
