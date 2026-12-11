"""Expose only the LINE webhook endpoint through a temporary HTTPS tunnel.

The quick tunnel points here instead of the full demo app. All other paths and
methods are rejected so a temporary public URL cannot expose the demo login.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


APP_WEBHOOK = "http://127.0.0.1:8000/api/line/webhook"


class Handler(BaseHTTPRequestHandler):
    server_version = "FocusFlowWebhookProxy"

    def do_POST(self):
        if urlsplit(self.path).path != "/api/line/webhook":
            self.send_error(404)
            return
        try:
            size = min(int(self.headers.get("Content-Length", "0")), 1_000_000)
        except ValueError:
            self.send_error(400)
            return
        if size <= 0:
            self.send_error(400)
            return
        body = self.rfile.read(size)
        headers = {"Content-Type": self.headers.get("Content-Type", "application/json")}
        signature = self.headers.get("X-Line-Signature")
        if signature:
            headers["X-Line-Signature"] = signature
        request = Request(APP_WEBHOOK, data=body, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=35) as response:
                status, payload = response.status, response.read(16_384)
        except HTTPError as error:
            status, payload = error.code, error.read(16_384)
        except (URLError, TimeoutError, OSError):
            status, payload = 502, b'{"detail":"Local FocusFlow webhook is unavailable"}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        print(f"Forwarded LINE webhook; response={status}", flush=True)

    def do_GET(self):
        self.send_error(404)

    def do_HEAD(self):
        self.send_error(404)

    def do_PUT(self):
        self.send_error(404)

    def do_DELETE(self):
        self.send_error(404)

    def log_message(self, fmt, *args):
        print(f"Webhook proxy: {fmt % args}", flush=True)


if __name__ == "__main__":
    print("LINE-only proxy listening on 127.0.0.1:8010", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8010), Handler).serve_forever()
