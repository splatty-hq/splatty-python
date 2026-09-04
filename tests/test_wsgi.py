import pytest

import splatty
from splatty.wsgi import CaptureExceptions


def environ(**overrides):
    base = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": "/boom",
        "QUERY_STRING": "a=1",
        "HTTP_HOST": "example.org",
        "wsgi.url_scheme": "https",
        "HTTP_USER_AGENT": "test-agent",
        "HTTP_COOKIE": "session=secret",
        "SERVER_NAME": "ignored.local",
    }
    base.update(overrides)
    return base


def raising_app(environ, start_response):
    raise RuntimeError("kaput")


def ok_app(environ, start_response):
    start_response("200 OK", [])
    return [b"ok"]


def test_passes_responses_through(start_splatty):
    _, transport = start_splatty()
    assert CaptureExceptions(ok_app)(environ(), lambda *a: None) == [b"ok"]
    assert transport.envelopes == []


def test_captures_and_reraises(start_splatty):
    _, transport = start_splatty()
    middleware = CaptureExceptions(raising_app)
    with pytest.raises(RuntimeError):
        middleware(environ(), lambda *a: None)

    assert len(transport.envelopes) == 1
    request = transport.envelopes[0]["request"]
    assert request["url"] == "https://example.org/boom?a=1"
    assert request["method"] == "GET"
    assert request["headers"]["User-Agent"] == "test-agent"


def test_sensitive_headers_are_scrubbed(start_splatty):
    _, transport = start_splatty()
    with pytest.raises(RuntimeError):
        CaptureExceptions(raising_app)(environ(), lambda *a: None)
    assert transport.envelopes[0]["request"]["headers"]["Cookie"] == "[Filtered]"


def test_request_id_becomes_a_tag(start_splatty):
    _, transport = start_splatty()
    with pytest.raises(RuntimeError):
        CaptureExceptions(raising_app)(environ(HTTP_X_REQUEST_ID="rid-1"), lambda *a: None)
    assert transport.envelopes[0]["tags"] == {"request_id": "rid-1"}


def test_falls_back_to_server_name(start_splatty):
    _, transport = start_splatty()
    env = environ()
    del env["HTTP_HOST"]
    with pytest.raises(RuntimeError):
        CaptureExceptions(raising_app)(env, lambda *a: None)
    assert transport.envelopes[0]["request"]["url"] == "https://ignored.local/boom?a=1"


def test_noop_when_disabled():
    splatty.close()
    with pytest.raises(RuntimeError):
        CaptureExceptions(raising_app)(environ(), lambda *a: None)
