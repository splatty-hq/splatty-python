from __future__ import annotations

import gzip
import http.client
import json
import threading
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlsplit

from .configuration import Configuration
from .version import SDK_NAME, VERSION


def _sent_at() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Transport:
    def __init__(self, configuration: Configuration):
        self.configuration = configuration
        self._lock = threading.Lock()
        self._connections: dict[str, http.client.HTTPConnection] = {}

    def close_connections(self) -> None:
        with self._lock:
            for connection in self._connections.values():
                try:
                    connection.close()
                except Exception:
                    pass
            self._connections.clear()

    def send_envelope(self, event: dict) -> Optional[tuple[int, bytes]]:
        return self._post(self._serialize_envelope(event))

    def send_release(self, release: str, environment: str) -> Optional[tuple[int, bytes]]:
        payload = json.dumps({"release": release, "environment": environment})
        return self._post(self._serialize("release", payload))

    def send_logs(self, host: str, logs: list[dict]) -> Optional[tuple[int, bytes]]:
        if not logs:
            return None
        payload = json.dumps({"host": host, "items": logs})
        item_header_extra = {"item_count": len(logs)}
        return self._post(
            self._serialize(
                "log",
                payload,
                content_type="application/vnd.splatty.items.log+json",
                item_header_extra=item_header_extra,
            )
        )

    def _envelope_header(self, **extra: object) -> dict:
        return {
            **extra,
            "sent_at": _sent_at(),
            "dsn": self.configuration.dsn,
            "sdk": {"name": SDK_NAME, "version": VERSION},
        }

    def _serialize_envelope(self, event: dict) -> str:
        payload = json.dumps(event)
        header = self._envelope_header(event_id=event.get("event_id"))
        item_header = {
            "type": "event",
            "content_type": "application/json",
            "length": len(payload.encode("utf-8")),
        }
        return f"{json.dumps(header)}\n{json.dumps(item_header)}\n{payload}"

    def _serialize(
        self,
        item_type: str,
        payload: str,
        content_type: str = "application/json",
        item_header_extra: Optional[dict] = None,
    ) -> str:
        header = self._envelope_header()
        item_header = {
            "type": item_type,
            **(item_header_extra or {}),
            "content_type": content_type,
            "length": len(payload.encode("utf-8")),
        }
        return f"{json.dumps(header)}\n{json.dumps(item_header)}\n{payload}"

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/x-splatty-envelope",
            "Authorization": f"Bearer {self.configuration.dsn_key()}",
            "User-Agent": f"{SDK_NAME}/{VERSION}",
            "Content-Encoding": "gzip",
        }

    def _post(self, body: str) -> Optional[tuple[int, bytes]]:
        url = urlsplit(self.configuration.envelope_url())
        compressed = gzip.compress(body.encode("utf-8"))
        key = f"{url.scheme}://{url.hostname}:{url.port or ''}"
        with self._lock:
            try:
                connection = self._connections.get(key)
                if connection is None:
                    connection = self._connect(url)
                    self._connections[key] = connection
                connection.request(
                    "POST", url.path or "/", body=compressed, headers=self._headers()
                )
                response = connection.getresponse()
                return response.status, response.read()
            except Exception as e:
                # The connection may be half-closed by a keep-alive timeout on
                # the server side. Drop it so the next call starts fresh.
                stale = self._connections.pop(key, None)
                if stale is not None:
                    try:
                        stale.close()
                    except Exception:
                        pass
                self._log_failure(e)
                return None

    def _connect(self, url) -> http.client.HTTPConnection:
        if url.scheme == "https":
            connection: http.client.HTTPConnection = http.client.HTTPSConnection(
                url.hostname, url.port, timeout=self.configuration.open_timeout
            )
        else:
            connection = http.client.HTTPConnection(
                url.hostname, url.port, timeout=self.configuration.open_timeout
            )
        connection.connect()
        if connection.sock is not None:
            connection.sock.settimeout(self.configuration.read_timeout)
        return connection

    def _log_failure(self, error: Exception) -> None:
        self.configuration.warn(
            "[splatty] transport failure %s %s: %s",
            self.configuration.envelope_url(),
            type(error).__name__,
            error,
        )
