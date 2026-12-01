import hashlib
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from rion.api import ApiClient
from rion.errors import ApiError

PAYLOAD = b"x" * 300_000


class Handler(BaseHTTPRequestHandler):
    seen: list[dict] = []

    def log_message(self, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, headers: dict | None = None) -> None:
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        Handler.seen.append({"path": self.path, "auth": self.headers.get("Authorization")})
        if self.path.startswith("/api/v1/redirect"):
            self._send(302, b"", {"Location": "http://127.0.0.1:1/steal"})
        elif self.path.startswith("/api/v1/json"):
            self._send(200, json.dumps({"ok": True}).encode())
        elif self.path.startswith("/api/v1/denied"):
            self._send(403, json.dumps({"detail": {"code": "forbidden", "message": "nope"}}).encode())
        elif self.path.startswith("/api/v1/html"):
            self._send(500, b"<html>boom</html>")
        elif self.path.startswith("/api/v1/file"):
            self._send(200, PAYLOAD)
        elif self.path.startswith("/api/v1/short"):
            self.send_response(200)
            self.send_header("Content-Length", str(len(PAYLOAD)))
            self.end_headers()
            self.wfile.write(PAYLOAD[:1000])
            self.close_connection = True
        else:
            self._send(404, b"{}")

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        body = self.rfile.read(length)
        Handler.seen.append({"path": self.path, "type": self.headers["Content-Type"], "body": body})
        self._send(201, json.dumps({"received": len(body)}).encode())


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        Handler.seen.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.client = ApiClient(self.url, "tok")

    def test_json_request_sends_bearer_token(self) -> None:
        self.assertEqual(self.client.request("GET", "/json"), {"ok": True})
        self.assertEqual(Handler.seen[-1]["auth"], "Bearer tok")

    def test_error_responses_become_api_errors(self) -> None:
        with self.assertRaises(ApiError) as denied:
            self.client.request("GET", "/denied")
        self.assertEqual((denied.exception.status, denied.exception.code), (403, "forbidden"))
        with self.assertRaises(ApiError) as html:
            self.client.request("GET", "/html")
        self.assertEqual(html.exception.status, 500)

    def test_redirects_are_not_followed_so_the_token_cannot_leak(self) -> None:
        with self.assertRaises(ApiError) as context:
            self.client.request("GET", "/redirect")
        self.assertEqual(context.exception.status, 302)
        self.assertEqual([entry["path"] for entry in Handler.seen], ["/api/v1/redirect"])

    def test_unreachable_server_is_a_network_error(self) -> None:
        with self.assertRaises(ApiError) as context:
            ApiClient("http://127.0.0.1:1", "tok", timeout=2).request("GET", "/json")
        self.assertEqual(context.exception.code, "network_error")

    def test_download_streams_and_returns_digest(self) -> None:
        target = Path(self._tmp.name) / "out.bin"
        digest = self.client.download("/file", target, 10_000_000, len(PAYLOAD))
        self.assertEqual(digest, hashlib.sha256(PAYLOAD).hexdigest())
        self.assertEqual(target.read_bytes(), PAYLOAD)

    def test_download_enforces_the_expected_size(self) -> None:
        target = Path(self._tmp.name) / "out.bin"
        with self.assertRaises(ApiError) as context:
            self.client.download("/file", target, 10_000_000, 1000)
        self.assertEqual(context.exception.code, "download_too_large")
        self.assertIn("announced", context.exception.message)
        with self.assertRaises(ApiError) as other:
            self.client.download("/file", target, 1000)
        self.assertIn("limits.max_archive_mb", other.exception.message)

    def test_truncated_download_is_detected(self) -> None:
        target = Path(self._tmp.name) / "out.bin"
        with self.assertRaises(ApiError) as context:
            self.client.download("/short", target, 10_000_000, len(PAYLOAD))
        self.assertIn(context.exception.code, {"network_error", "download_incomplete"})

    def test_upload_sends_a_well_formed_streamed_multipart_body(self) -> None:
        archive = Path(self._tmp.name) / "demo-1.0.0.tar.gz"
        archive.write_bytes(PAYLOAD)
        result = self.client.upload("/packages/demo/versions", archive)
        request = Handler.seen[-1]
        self.assertEqual(result["received"], len(request["body"]))
        self.assertTrue(request["type"].startswith("multipart/form-data; boundary="))
        self.assertIn(b'filename="demo-1.0.0.tar.gz"', request["body"])
        self.assertIn(PAYLOAD, request["body"])

    def test_plain_http_to_a_remote_host_is_refused(self) -> None:
        from rion.errors import ConfigError
        with self.assertRaises(ConfigError):
            ApiClient("http://example.com", "tok")
