"""HTTP 层冒烟测试：启动临时端口服务，不依赖真实 MySQL。"""

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import web.web_app as web_app


class QuietHandler(web_app.WebRequestHandler):
    """测试用处理器：关闭控制台访问日志。"""

    def log_message(self, fmt, *args):
        pass


class WebHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = web_app.WebServer(("127.0.0.1", 0), QuietHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True
        )
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, path, method="GET", payload=None, headers=None,
                raw_body=None):
        if raw_body is not None:
            data = raw_body
        elif payload is not None:
            data = json.dumps(payload).encode("utf-8")
        else:
            data = None

        request = urllib.request.Request(
            self.base + path, data=data, method=method
        )
        request.add_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            request.add_header(key, value)

        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return (
                    response.status,
                    dict(response.headers),
                    response.read().decode("utf-8", "ignore"),
                )
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", "ignore")
                return exc.code, dict(exc.headers), body
            finally:
                exc.close()

    def test_static_pages_and_security_headers(self):
        for path in ("/", "/styles.css", "/app.js"):
            status, headers, body = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(body.strip(), path)
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(headers.get("X-Frame-Options"), "DENY")
            self.assertIn(
                "default-src 'self'",
                headers.get("Content-Security-Policy", ""),
            )
            self.assertEqual(headers.get("Cache-Control"), "no-store")

        status, _, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("theme-toggle-button", body)
        self.assertIn("toast-container", body)

        status, _, body = self.request("/app.js")
        self.assertIn("my-enrollment", body)
        self.assertIn("import-preview-card", body)

    def test_config_and_unknown_routes(self):
        status, _, body = self.request("/api/config")
        self.assertEqual(status, 200)
        config = json.loads(body)
        self.assertIn("database", config)
        self.assertIn("host", config)

        status, _, body = self.request("/nope")
        self.assertEqual(status, 404)
        self.assertIn("不存在", json.loads(body)["error"])

        status, _, body = self.request("/api/not-exists")
        self.assertEqual(status, 401)
        self.assertIn("登录", json.loads(body)["error"])

    def test_protected_endpoints_require_login(self):
        paths = (
            "/api/me",
            "/api/students",
            "/api/announcements",
            "/api/audit-logs",
            "/api/enrollment-settings",
            "/api/transcript",
            "/api/export/students",
        )
        for path in paths:
            status, _, body = self.request(path)
            self.assertEqual(status, 401, path)
            self.assertIn("登录", json.loads(body)["error"])

        status, _, _ = self.request("/api/logout", method="POST", payload={})
        self.assertEqual(status, 401)

    def test_login_validation_errors(self):
        status, _, body = self.request("/api/login", method="POST", payload={})
        self.assertEqual(status, 400)
        self.assertIn("MySQL", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/login", method="POST", payload={"db_password": "x"}
        )
        self.assertEqual(status, 400)
        self.assertIn("用户名和密码", json.loads(body)["error"])

    def test_login_rejects_invalid_json(self):
        status, _, body = self.request(
            "/api/login", method="POST", raw_body=b"{bad json"
        )
        self.assertEqual(status, 400)
        self.assertIn("JSON", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/login", method="POST", raw_body=b"[1, 2, 3]"
        )
        self.assertEqual(status, 400)
        self.assertIn("JSON 对象", json.loads(body)["error"])

    def test_login_rejects_oversized_body(self):
        original = web_app.MAX_JSON_BODY_BYTES
        web_app.MAX_JSON_BODY_BYTES = 32
        try:
            status, _, body = self.request(
                "/api/login",
                method="POST",
                payload={"db_password": "x" * 64},
            )
            self.assertEqual(status, 400)
            self.assertIn("过大", json.loads(body)["error"])
        finally:
            web_app.MAX_JSON_BODY_BYTES = original

    def test_unknown_api_method(self):
        status, _, _ = self.request("/api/login", method="PUT", payload={})
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
