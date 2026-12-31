"""HTTP 层冒烟测试：启动临时端口服务，不依赖真实 MySQL。"""

import json
import os
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import web.web_app as web_app
from web.handlers import base as handler_base


class QuietHandler(web_app.WebRequestHandler):
    """测试用处理器：关闭控制台访问日志。"""

    def log_message(self, fmt, *args):
        pass


class WebHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = web_app.WebServer(("127.0.0.1", 0), QuietHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, path, method="GET", payload=None, headers=None, raw_body=None):
        if raw_body is not None:
            data = raw_body
        elif payload is not None:
            data = json.dumps(payload).encode("utf-8")
        else:
            data = None

        request = urllib.request.Request(self.base + path, data=data, method=method)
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

        status, _, body = self.request("/api/login", method="POST", payload={"db_password": "x"})
        self.assertEqual(status, 400)
        self.assertIn("用户名和密码", json.loads(body)["error"])

    def test_login_rejects_invalid_json(self):
        status, _, body = self.request("/api/login", method="POST", raw_body=b"{bad json")
        self.assertEqual(status, 400)
        self.assertIn("JSON", json.loads(body)["error"])

        status, _, body = self.request("/api/login", method="POST", raw_body=b"[1, 2, 3]")
        self.assertEqual(status, 400)
        self.assertIn("JSON 对象", json.loads(body)["error"])

    def test_login_rejects_oversized_body(self):
        original = handler_base.MAX_JSON_BODY_BYTES
        handler_base.MAX_JSON_BODY_BYTES = 32
        try:
            status, _, body = self.request(
                "/api/login",
                method="POST",
                payload={"db_password": "x" * 64},
            )
            self.assertEqual(status, 400)
            self.assertIn("过大", json.loads(body)["error"])
        finally:
            handler_base.MAX_JSON_BODY_BYTES = original

    def test_unknown_api_method(self):
        status, _, _ = self.request("/api/login", method="PUT", payload={})
        self.assertEqual(status, 401)

    def use_session(self, user, db=None):
        """向内存会话表注入一个测试会话，返回携带 X-Auth-Token 的请求头。"""
        token = f"test-token-{user.get('username', 'user')}"
        web_app.SESSIONS[token] = {
            "db": db if db is not None else object(),
            "config": {},
            "user": user,
            "expires_at": time.time() + 60,
        }
        self.addCleanup(web_app.SESSIONS.pop, token, None)
        return {"X-Auth-Token": token}

    def test_authenticated_me_and_session_expiry(self):
        user = {"id": 1, "username": "admin", "role": "admin", "display_name": "系统管理员"}
        headers = self.use_session(user)

        status, _, body = self.request("/api/me", headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["user"]["username"], "admin")

        # 会话滑动过期后应返回 401 并清理
        token = headers["X-Auth-Token"]
        web_app.SESSIONS[token]["expires_at"] = time.time() - 1
        status, _, body = self.request("/api/me", headers=headers)
        self.assertEqual(status, 401)
        self.assertIn("登录", json.loads(body)["error"])
        self.assertNotIn(token, web_app.SESSIONS)

    def test_role_permissions_reject_before_data_access(self):
        teacher = {"id": 2, "username": "teacher", "role": "teacher", "teacher_id": None}
        headers = self.use_session(teacher)

        # 管理端接口只允许管理员：403（在访问数据库之前即被拒绝）
        for path in ("/api/users", "/api/audit-logs", "/api/enrollment-settings"):
            status, _, body = self.request(path, headers=headers)
            self.assertEqual(status, 403, path)
            self.assertIn("管理员", json.loads(body)["error"])

        status, _, body = self.request("/api/stats", headers=headers)
        self.assertEqual(status, 403)
        self.assertIn("教师账号", json.loads(body)["error"])

        # 教师不能维护授权范围外的资源（专业）或教师档案
        status, _, body = self.request(
            "/api/majors",
            method="POST",
            payload={"major_name": "测试专业"},
            headers=headers,
        )
        self.assertEqual(status, 403)
        self.assertIn("授权班级", json.loads(body)["error"])

        status, _, body = self.request("/api/teachers", headers=headers)
        self.assertEqual(status, 403)
        self.assertIn("管理员", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
