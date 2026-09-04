import pytest

from splatty import FILTERED, Configuration, Scrubber


def scrub(event, send_default_pii=False):
    config = Configuration(url="http://example.com", dsn="abc", send_default_pii=send_default_pii)
    return Scrubber(config).scrub(event)


@pytest.mark.parametrize(
    "header",
    [
        "Authorization",
        "Cookie",
        "Set-Cookie",
        "X-Csrf-Token",
        "X-Xsrf-Token",
        "X-Api-Key",
        "X-Api_key",
        "X-Secret",
        "X-Auth-Token",
        "X-Password",
        "Session-Id",
    ],
)
def test_filters_sensitive_headers(header):
    event = {"request": {"headers": {header: "value"}}}
    assert scrub(event)["request"]["headers"][header] == FILTERED


def test_keeps_ordinary_headers():
    event = {"request": {"headers": {"Accept": "*/*", "User-Agent": "x"}}}
    scrubbed = scrub(event)
    assert scrubbed["request"]["headers"] == {"Accept": "*/*", "User-Agent": "x"}


def test_send_default_pii_disables_scrubbing():
    event = {"request": {"headers": {"Cookie": "secret"}}}
    assert scrub(event, send_default_pii=True)["request"]["headers"]["Cookie"] == "secret"


def test_event_without_request_is_untouched():
    event = {"message": {"formatted": "x"}}
    assert scrub(event) == {"message": {"formatted": "x"}}


def test_non_dict_request_is_untouched():
    event = {"request": "weird"}
    assert scrub(event) == {"request": "weird"}
