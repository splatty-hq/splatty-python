import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from splatty import Configuration, Transport


@pytest.fixture
def server():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            requests.append(
                {
                    "path": self.path,
                    "headers": dict(self.headers),
                    "body": self.rfile.read(length),
                }
            )
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1], requests
    httpd.shutdown()
    httpd.server_close()


def build_transport(port):
    config = Configuration(url=f"http://127.0.0.1:{port}", dsn="abc")
    config.validate()
    return Transport(config)


def decode(body):
    return gzip.decompress(body).decode("utf-8").split("\n")


def test_send_envelope_posts_three_line_body(server):
    port, requests = server
    transport = build_transport(port)
    event = {"event_id": "deadbeef" * 4, "exception": {"values": []}}
    status, _ = transport.send_envelope(event)
    assert status == 202

    request = requests[0]
    assert request["path"] == "/api/envelope"
    assert request["headers"]["Authorization"] == "Bearer abc"
    assert request["headers"]["Content-Type"] == "application/x-splatty-envelope"
    assert request["headers"]["Content-Encoding"] == "gzip"

    lines = decode(request["body"])
    assert len(lines) == 3
    envelope_header = json.loads(lines[0])
    item_header = json.loads(lines[1])
    payload = json.loads(lines[2])

    assert envelope_header["event_id"] == "deadbeef" * 4
    assert envelope_header["dsn"] == "abc"
    assert envelope_header["sdk"]["name"] == "splatty.python"
    assert item_header["type"] == "event"
    assert item_header["length"] == len(lines[2].encode("utf-8"))
    assert payload["exception"] == {"values": []}


def test_send_logs_posts_envelope_with_log_item(server):
    port, requests = server
    transport = build_transport(port)
    transport.send_logs("test-host", [{"level": "info", "message": "hello"}])

    request = requests[0]
    assert request["path"] == "/api/envelope"
    lines = decode(request["body"])
    assert len(lines) == 3
    item_header = json.loads(lines[1])
    payload = json.loads(lines[2])
    assert item_header["type"] == "log"
    assert item_header["item_count"] == 1
    assert item_header["content_type"] == "application/vnd.splatty.items.log+json"
    assert payload["host"] == "test-host"
    assert payload["items"] == [{"level": "info", "message": "hello"}]


def test_send_release_posts_release_item(server):
    port, requests = server
    transport = build_transport(port)
    transport.send_release("1.2.3", "production")

    lines = decode(requests[0]["body"])
    item_header = json.loads(lines[1])
    payload = json.loads(lines[2])
    assert item_header["type"] == "release"
    assert payload == {"release": "1.2.3", "environment": "production"}


def test_send_logs_skips_when_empty(server):
    port, requests = server
    transport = build_transport(port)
    assert transport.send_logs("h", []) is None
    assert requests == []


def test_connection_is_reused_across_sends(server):
    port, requests = server
    transport = build_transport(port)
    transport.send_envelope({"event_id": "a" * 32})
    transport.send_envelope({"event_id": "b" * 32})
    assert len(requests) == 2
    assert len(transport._connections) == 1


def test_failures_never_raise(caplog):
    config = Configuration(url="http://127.0.0.1:1", dsn="abc", open_timeout=0.2)
    config.validate()
    transport = Transport(config)
    with caplog.at_level("WARNING", logger="splatty"):
        assert transport.send_envelope({"event_id": "a" * 32}) is None
    assert "transport failure" in caplog.text
