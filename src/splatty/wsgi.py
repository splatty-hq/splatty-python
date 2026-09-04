from __future__ import annotations


class CaptureExceptions:
    """WSGI middleware that reports exceptions escaping the wrapped app.

    The Python counterpart of the Ruby SDK's Rack middleware: the exception is
    captured with the request context attached and then re-raised, so the
    server's own error handling still runs.
    """

    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        try:
            return self.app(environ, start_response)
        except Exception as e:
            self._capture(e, environ)
            raise

    def _capture(self, exception: BaseException, environ: dict) -> None:
        import splatty

        if not splatty.enabled():
            return
        scope = {"request": build_request(environ)}
        request_id = environ.get("HTTP_X_REQUEST_ID")
        if request_id:
            scope["tags"] = {"request_id": str(request_id)}
        splatty.capture_exception(exception, **scope)


def build_request(environ: dict) -> dict:
    scheme = environ.get("wsgi.url_scheme") or "http"
    host = environ.get("HTTP_HOST") or environ.get("SERVER_NAME") or ""
    path = environ.get("PATH_INFO") or ""
    query = environ.get("QUERY_STRING") or ""
    url = f"{scheme}://{host}{path}"
    if query:
        url = f"{url}?{query}"
    return {
        "url": url,
        "method": environ.get("REQUEST_METHOD"),
        "headers": collect_headers(environ),
    }


def collect_headers(environ: dict) -> dict[str, str]:
    headers = {}
    for key, value in environ.items():
        if not isinstance(key, str) or not key.startswith("HTTP_"):
            continue
        name = "-".join(part.capitalize() for part in key[len("HTTP_") :].split("_"))
        headers[name] = str(value)
    return headers
