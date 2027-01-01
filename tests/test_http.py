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
from web import static_assets as web_static_assets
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
        for path in ("/", "/boot.js", "/styles.css", "/app.js"):
            status, headers, body = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(body.strip(), path)
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(headers.get("X-Frame-Options"), "DENY")
            csp = headers.get("Content-Security-Policy", "")
            self.assertIn("default-src 'self'", csp)
            self.assertIn("script-src 'self'", csp)
            self.assertNotIn("unsafe-inline", csp)
            self.assertEqual(headers.get("Cache-Control"), "no-store")

        status, _, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("theme-toggle-button", body)
        self.assertIn("toast-container", body)
        # 登录页只保留应用账号登录，不再出现 MySQL 密码输入
        self.assertIn('id="login-password"', body)
        self.assertNotIn("db-password", body)
        self.assertNotIn("mysql_password", body)

        status, _, body = self.request("/app.js")
        self.assertIn("my-enrollment", body)
        self.assertIn("import-preview-card", body)
        self.assertIn("/api/audit-logs/cleanup", body)
        self.assertIn("target_class_id", body)
        self.assertNotIn("db_password", body)

    def test_static_assets_are_versioned_for_cache_busting(self):
        version = web_static_assets.compute_asset_version(handler_base.WEB_DIR)
        self.assertRegex(version, r"^[0-9a-f]{10}$")

        # HTML 每次返回都注入当前资源版本号，且不允许浏览器缓存
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertIn(f"/styles.css?v={version}", body)
        self.assertIn(f"/app.js?v={version}", body)
        self.assertIn(f"/favicon.ico?v={version}", body)
        self.assertIn(f"/boot.js?v={version}", body)
        self.assertNotIn("__ASSET_VERSION__", body)

        # 带当前版本号的资源可长期强缓存
        for path in (f"/boot.js?v={version}", f"/styles.css?v={version}", f"/app.js?v={version}"):
            status, headers, _ = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get("Cache-Control"), web_static_assets.CACHE_IMMUTABLE, path)

        # 未带版本号或版本号过期时不缓存，保证拿到新内容
        for path in ("/styles.css", "/styles.css?v=stale", "/app.js?v=stale"):
            status, headers, _ = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get("Cache-Control"), "no-store", path)

    def test_favicon_is_served_as_icon(self):
        version = web_static_assets.compute_asset_version(handler_base.WEB_DIR)
        url = f"{self.base}/favicon.ico?v={version}"
        with urllib.request.urlopen(url, timeout=5) as response:
            body = response.read()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get("Content-Type"), "image/x-icon")
            self.assertEqual(response.headers.get("Cache-Control"), web_static_assets.CACHE_IMMUTABLE)
        # ICO 文件头：保留位 0、类型 1（图标）、至少包含一张图像
        self.assertEqual(body[:6], b"\x00\x00\x01\x00" + body[4:6])
        self.assertGreaterEqual(int.from_bytes(body[4:6], "little"), 1)

        # 不带当前版本号时不缓存
        with urllib.request.urlopen(f"{self.base}/favicon.ico", timeout=5) as response:
            body = response.read()
            self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertEqual(body[:4], b"\x00\x00\x01\x00")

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
        # 登录接口只校验应用账号，不再需要也不接受数据库密码参数
        status, _, body = self.request("/api/login", method="POST", payload={})
        self.assertEqual(status, 400)
        self.assertIn("用户名和密码", json.loads(body)["error"])

        status, _, body = self.request("/api/login", method="POST", payload={"db_password": "x"})
        self.assertEqual(status, 400)
        self.assertIn("用户名和密码", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/login",
            method="POST",
            payload={"db_password": "x", "username": "admin"},
        )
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
                payload={"username": "x" * 64, "password": "y"},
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

    def test_student_routes_and_denied_catch_all(self):
        student = {"id": 5, "username": "s001", "role": "student", "student_id": None}
        headers = self.use_session(student)

        for path in ("/api/my/profile", "/api/my/enrollments", "/api/my/transcript"):
            status, _, body = self.request(path, headers=headers)
            self.assertEqual(status, 403, path)
            self.assertIn("未绑定学生档案", json.loads(body)["error"], path)

        # 学生访问未列出的接口统一返回 403，公告写操作由公告处理函数拒绝
        status, _, body = self.request("/api/students", headers=headers)
        self.assertEqual(status, 403)
        self.assertIn("学生账号只能访问", json.loads(body)["error"])

        status, _, body = self.request("/api/my/unknown", headers=headers)
        self.assertEqual(status, 403)
        self.assertIn("学生账号只能访问", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/announcements",
            method="POST",
            payload={"title": "测试"},
            headers=headers,
        )
        self.assertEqual(status, 403)
        self.assertIn("管理员", json.loads(body)["error"])

        # 退课路径参数在访问数据库前解析
        bound = {"id": 6, "username": "s002", "role": "student", "student_id": 9}
        headers = self.use_session(bound)
        status, _, body = self.request("/api/my/enrollments/abc", method="DELETE", headers=headers)
        self.assertEqual(status, 400)
        self.assertIn("选课记录编号必须是整数", json.loads(body)["error"])

    def test_teacher_admin_only_routes_and_write_guard(self):
        teacher = {"id": 2, "username": "teacher", "role": "teacher", "teacher_id": None}
        headers = self.use_session(teacher)

        cases = (
            ("/api/mock/seed", "POST", "生成模拟数据"),
            ("/api/mock/clean", "POST", "清除模拟数据"),
            ("/api/users", "POST", "管理用户账号"),
            ("/api/teachers/3/classes", "GET", "分配教师班级"),
            ("/api/import/students", "POST", "批量导入"),
        )
        for path, method, keyword in cases:
            payload = {} if method == "POST" else None
            status, _, body = self.request(path, method=method, payload=payload, headers=headers)
            self.assertEqual(status, 403, path)
            self.assertIn(keyword, json.loads(body)["error"], path)

        # 操作日志先按方法返回 405，再按角色返回 403
        status, _, body = self.request("/api/audit-logs", method="POST", payload={}, headers=headers)
        self.assertEqual(status, 405)
        self.assertIn("仅支持查询", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/audit-logs/cleanup",
            method="POST",
            payload={"days": 30},
            headers=headers,
        )
        self.assertEqual(status, 403)
        self.assertIn("清理操作日志", json.loads(body)["error"])

        status, _, body = self.request("/api/audit-logs", headers=headers)
        self.assertEqual(status, 403)
        self.assertIn("查看操作日志", json.loads(body)["error"])

        # 教师发布公告必须指定授权班级（未指定时在访问数据库前校验）
        status, _, body = self.request(
            "/api/announcements",
            method="POST",
            payload={"title": "班级通知", "content": "正文"},
            headers=headers,
        )
        self.assertEqual(status, 400)
        self.assertIn("必须选择授权班级", json.loads(body)["error"])

        # 管理员清理日志的保留天数在访问数据库前校验
        admin = {"id": 1, "username": "admin", "role": "admin", "display_name": "系统管理员"}
        admin_headers = self.use_session(admin)
        status, _, body = self.request(
            "/api/audit-logs/cleanup",
            method="POST",
            payload={"days": 3},
            headers=admin_headers,
        )
        self.assertEqual(status, 400)
        self.assertIn("保留天数不能小于 7", json.loads(body)["error"])

        # 教师写入非授权资源由通用 CRUD 的写入守卫拒绝；导出受限模块单独提示
        status, _, body = self.request("/api/majors", method="POST", payload={}, headers=headers)
        self.assertEqual(status, 403)
        self.assertIn("授权班级", json.loads(body)["error"])

        status, _, body = self.request("/api/export/majors", headers=headers)
        self.assertEqual(status, 403)
        self.assertIn("不能导出", json.loads(body)["error"])

        status, _, body = self.request("/api/export/unknown", headers=headers)
        self.assertEqual(status, 400)
        self.assertIn("不支持导出", json.loads(body)["error"])

        status, _, body = self.request("/api/teachers", headers=headers)
        self.assertEqual(status, 403)
        self.assertIn("管理教师档案", json.loads(body)["error"])

    def test_teaching_and_lock_route_guards(self):
        admin = {"id": 1, "username": "admin", "role": "admin"}
        teacher = {"id": 2, "username": "teacher", "role": "teacher", "teacher_id": None}
        student = {"id": 5, "username": "s001", "role": "student", "student_id": None}
        admin_headers = self.use_session(admin)
        teacher_headers = self.use_session(teacher)
        student_headers = self.use_session(student)

        # 未登录访问新接口返回 401
        for path, method, payload in (
            ("/api/my/teaching-courses", "GET", None),
            ("/api/my/teaching-enrollments", "GET", None),
            ("/api/my/teaching-enrollments/5/score", "PUT", {"usual_score": "80"}),
            ("/api/course-teachers", "GET", None),
            ("/api/course-teachers", "POST", {}),
            ("/api/enrollments/5/lock", "POST", {}),
            ("/api/enrollments/5/unlock", "POST", {}),
        ):
            status, _, body = self.request(path, method=method, payload=payload)
            self.assertEqual(status, 401, path)
            self.assertIn("登录", json.loads(body)["error"], path)

        # 教师不能访问管理员任课维护与成绩锁定接口
        for path, method, payload, keyword in (
            ("/api/course-teachers", "GET", None, "任课教师"),
            ("/api/course-teachers", "POST", {}, "任课教师"),
            ("/api/enrollments/5/lock", "POST", {}, "锁定或解锁成绩"),
            ("/api/enrollments/5/unlock", "POST", {}, "锁定或解锁成绩"),
        ):
            status, _, body = self.request(path, method=method, payload=payload, headers=teacher_headers)
            self.assertEqual(status, 403, path)
            self.assertIn(keyword, json.loads(body)["error"], path)

        # 管理员与学生不能访问教师端接口
        for headers in (admin_headers, student_headers):
            status, _, body = self.request("/api/my/teaching-courses", headers=headers)
            self.assertEqual(status, 403)
            self.assertIn("教师账号", json.loads(body)["error"])

        # 教师账号未绑定教师档案时返回明确 403（不访问数据库）
        status, _, body = self.request("/api/my/teaching-courses", headers=teacher_headers)
        self.assertEqual(status, 403)
        self.assertIn("未绑定教师档案", json.loads(body)["error"])

        # 参数校验在访问数据库前完成
        bound_teacher = {"id": 3, "username": "teacher02", "role": "teacher", "teacher_id": 7}
        bound_headers = self.use_session(bound_teacher)
        status, _, body = self.request(
            "/api/my/teaching-enrollments/abc/score",
            method="PUT",
            payload={},
            headers=bound_headers,
        )
        self.assertEqual(status, 400)
        self.assertIn("选课记录编号必须是整数", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/my/teaching-enrollments?semester=2026/2027-1",
            headers=bound_headers,
        )
        self.assertEqual(status, 400)
        self.assertIn("学期格式不正确", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/my/teaching-enrollments?course_id=abc",
            headers=bound_headers,
        )
        self.assertEqual(status, 400)
        self.assertIn("课程必须是整数", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/course-teachers",
            method="POST",
            payload={"course_id": "abc", "teacher_id": "7", "semester": "2026-2027-1"},
            headers=admin_headers,
        )
        self.assertEqual(status, 400)
        self.assertIn("课程必须是整数", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/course-teachers",
            method="POST",
            payload={"course_id": "1", "teacher_id": "7", "semester": "bad"},
            headers=admin_headers,
        )
        self.assertEqual(status, 400)
        self.assertIn("学期格式不正确", json.loads(body)["error"])

        status, _, body = self.request(
            "/api/enrollments/abc/lock",
            method="POST",
            payload={},
            headers=admin_headers,
        )
        self.assertEqual(status, 400)
        self.assertIn("选课记录编号必须是整数", json.loads(body)["error"])

    def test_admin_route_validation_before_database_access(self):
        admin = {"id": 1, "username": "admin", "role": "admin"}
        headers = self.use_session(admin)

        # 路由参数与资源名校验在访问数据库之前完成
        status, _, body = self.request("/api/teachers/abc/classes", headers=headers)
        self.assertEqual(status, 400)
        self.assertIn("教师编号必须是整数", json.loads(body)["error"])

        status, _, body = self.request("/api/export/", headers=headers)
        self.assertEqual(status, 400)
        self.assertIn("不支持导出", json.loads(body)["error"])

        status, _, body = self.request("/api/transcript", headers=headers)
        self.assertEqual(status, 400)
        self.assertIn("请选择学生", json.loads(body)["error"])

        # 未知模块与空路径由通用 CRUD 兜底
        status, _, body = self.request("/api/not-exists", headers=headers)
        self.assertEqual(status, 404)
        self.assertIn("不支持的数据模块", json.loads(body)["error"])

        status, _, body = self.request("/api/", headers=headers)
        self.assertEqual(status, 404)
        self.assertIn("接口路径不正确", json.loads(body)["error"])

        # 路径命中具体路由但方法不匹配时，回落到通用 CRUD 的兜底语义
        status, _, body = self.request(
            "/api/export/students",
            method="POST",
            payload={},
            headers=headers,
        )
        self.assertEqual(status, 404)
        self.assertIn("不支持的数据模块", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
