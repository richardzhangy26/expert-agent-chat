"""live_server.py 的测试：平台换成本机假服务，登录态用假 Cookie，不访问外部。

用法：python3 tests/test_live_server.py
"""
import http.client
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import live_server

SEEN = []


class FakePlatform(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        SEEN.append({"path": self.path, "headers": dict(self.headers), "body": body})
        self.send_response(200)
        if not self.path.startswith("/stream"):
            self.send_header("Content-Length", "2")
            self.send_header("Set-Cookie", "ai-poly=leak")
            self.end_headers()
            return self.wfile.write(b"{}")
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        self.wfile.write(b"5\r\nfirst\r\n")
        time.sleep(0.6)
        if self.path == "/stream-drop":
            self.close_connection = True
            return
        self.wfile.write(b"4\r\nlast\r\n0\r\n\r\n")

    def log_message(self, *args):
        pass


class LiveServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        live_server.Handler.log_message = lambda *args: None
        cls.platform = ThreadingHTTPServer(("127.0.0.1", 0), FakePlatform)
        live_server.connect = lambda: http.client.HTTPConnection("127.0.0.1", cls.platform.server_port, timeout=5)
        cls.cookie = "other=1; ai-poly=tok%2Ben"
        cls.server = live_server.LiveServer(0, lambda: cls.cookie)
        for server in (cls.platform, cls.server):
            threading.Thread(target=server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        for server in (cls.platform, cls.server):
            server.shutdown()
            server.server_close()

    def call(self, method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(conn.close)
        conn.request(method, path, body, {"Sec-Fetch-Site": "same-origin", **headers})
        return conn.getresponse()

    def test_forwards_body_and_login(self):
        body = b"x" * 200_000
        response = self.call("POST", "/api/echo?a=1", body, **{"Content-Type": "application/json", "X-Extra": "no"})
        self.assertEqual((response.status, response.read()), (200, b"{}"))
        self.assertIsNone(response.getheader("Set-Cookie"))
        seen = SEEN[-1]
        self.assertEqual((seen["path"], seen["body"]), ("/echo?a=1", body))
        self.assertEqual(seen["headers"]["Authorization"], "tok+en")
        self.assertEqual(seen["headers"]["Cookie"], self.cookie)
        self.assertEqual(seen["headers"]["Origin"], live_server.PAGE_ORIGIN)
        self.assertNotIn("X-Extra", seen["headers"])

    def test_rejects_other_sites_without_forwarding(self):
        before = len(SEEN)
        for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}, {"Host": "evil.example"}):
            with self.subTest(headers):
                self.assertEqual(self.call("POST", "/api/echo", b"{}", **headers).status, 403)
        self.assertEqual(len(SEEN), before)

    def test_streams_as_it_arrives(self):
        response = self.call("POST", "/api/stream", b"{}")
        started = time.monotonic()
        self.assertEqual(response.read1(100), b"first")
        self.assertLess(time.monotonic() - started, 0.4)
        self.assertEqual(response.read(), b"last")

    def test_platform_drop_is_visible_to_page(self):
        response = self.call("POST", "/api/stream-drop", b"{}")
        with self.assertRaises(http.client.IncompleteRead):
            response.read()

    def test_unreachable_platform_returns_502(self):
        original, live_server.connect = live_server.connect, lambda: http.client.HTTPConnection("127.0.0.1", 1)
        try:
            response = self.call("POST", "/api/echo", b"{}")
        finally:
            live_server.connect = original
        self.assertEqual(response.status, 502)
        self.assertIn("连不上平台", json.loads(response.read())["msg"])

    def test_login_is_reread_when_page_checks_user(self):
        original = type(self).cookie
        try:
            type(self).cookie = "ai-poly=renewed"
            self.call("POST", "/api/console/v1/get-current-user-detail", b"{}").read()
            self.assertEqual(SEEN[-1]["headers"]["Authorization"], "renewed")
        finally:
            type(self).cookie = original
            self.server.refresh_login()

    def test_serves_only_published_files_with_local_api(self):
        self.assertIn(b"DEFAULT_API_BASE = '/api'", self.call("GET", "/assets/js/config.js").read())
        for path in ("/", "/materials.html", "/import.html"):
            self.assertEqual(self.call("GET", path).status, 200)
        for path in ("/.git/config", "/assets/../.git/config", "/assets/%2e%2e/README.md", "/tests/live_server.py"):
            with self.subTest(path):
                self.assertEqual(self.call("GET", path).status, 404)


if __name__ == "__main__":
    unittest.main()
