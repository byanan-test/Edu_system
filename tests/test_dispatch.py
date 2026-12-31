"""API 分发管线单元测试：不启动 HTTP 服务，用轻量替身承接响应。"""

import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pymysql.err import DataError, IntegrityError, OperationalError

from web import app_db, dispatch
from web.handlers.student import StudentPortalMixin


class RecordingHandler(StudentPortalMixin):
    """最小处理器替身：记录响应；未显式定义的路由方法统一返回处理函数名。"""

    database = None

    def __init__(self, session=None):
        self.session = session
        self.responses = []
        self.calls = []

    def get_session(self):
        return self.session or (None, None)

    def send_json(self, status, payload):
        self.responses.append((status, payload))

    def __getattr__(self, name):
        if not name.startswith("api_"):
            raise AttributeError(name)

        def handle(ctx, **params):
            self.calls.append((name, ctx, params))
            self.send_json(200, {"handler": name})

        return handle


def make_session(role="admin", **extra):
    user = {"id": 1, "username": role, "role": role}
    user.update(extra)
    return "token-1", {"user": user, "expires_at": 0}


class MapExceptionTests(unittest.TestCase):
    def test_value_error_maps_to_400(self):
        self.assertEqual(dispatch.map_exception(ValueError("参数不合法")), (400, {"error": "参数不合法"}))

    def test_operational_error_codes(self):
        cases = (
            (OperationalError(1045, "Access denied"), 401, "MySQL 用户名或密码错误"),
            (OperationalError(1044, "Access denied"), 401, "MySQL 用户名或密码错误"),
            (OperationalError(2003, "Can't connect"), 503, "无法连接 MySQL 服务"),
            (OperationalError(1644, "只有在读学生才能选课"), 400, "只有在读学生才能选课"),
            (OperationalError(1644), 400, "操作被业务规则拒绝"),
            (OperationalError(3819, "Check constraint violated"), 400, "字段约束"),
            (OperationalError(4025, "Check constraint violated"), 400, "字段约束"),
            (OperationalError(2013, "Lost connection"), 500, "数据库连接失败"),
        )
        for exc, status, keyword in cases:
            mapped_status, payload = dispatch.map_exception(exc)
            self.assertEqual(mapped_status, status, exc)
            self.assertIn(keyword, payload["error"], exc)

    def test_integrity_and_data_errors(self):
        status, payload = dispatch.map_exception(IntegrityError(1062, "Duplicate entry"))
        self.assertEqual(status, 409)
        self.assertIn("数据重复", payload["error"])

        status, payload = dispatch.map_exception(IntegrityError(1452, "Foreign key"))
        self.assertEqual(status, 409)
        self.assertIn("关联数据不存在", payload["error"])

        status, payload = dispatch.map_exception(DataError(1406, "Data too long"))
        self.assertEqual(status, 400)
        self.assertIn("输入内容过长", payload["error"])

        status, payload = dispatch.map_exception(DataError(1264, "Out of range"))
        self.assertEqual(status, 400)
        self.assertIn("数值超出允许范围", payload["error"])

    def test_unknown_exception_maps_to_500(self):
        status, payload = dispatch.map_exception(RuntimeError("boom"))
        self.assertEqual(status, 500)
        self.assertIn("服务器处理失败", payload["error"])


class DispatchApiTests(unittest.TestCase):
    def test_public_route_skips_session_check(self):
        handler = RecordingHandler(session=("ignored", {"user": {"role": "admin"}}))
        dispatch.dispatch_api(handler, "GET", "/api/config", {})
        self.assertEqual(handler.responses, [(200, {"handler": "api_config"})])
        self.assertEqual(handler.calls[0][2], {})
        self.assertIsNone(handler.calls[0][1].user)

    def test_protected_route_requires_session(self):
        handler = RecordingHandler()
        dispatch.dispatch_api(handler, "GET", "/api/me")
        self.assertEqual(handler.responses[0][0], 401)
        self.assertIn("登录", handler.responses[0][1]["error"])
        self.assertEqual(handler.calls, [])

    def test_dispatch_matches_route_and_exposes_session(self):
        handler = RecordingHandler(session=make_session("admin"))
        dispatch.dispatch_api(handler, "GET", "/api/me", {})
        name, ctx, params = handler.calls[0]
        self.assertEqual(name, "api_me")
        self.assertEqual(params, {})
        self.assertEqual(ctx.role, "admin")
        self.assertEqual(ctx.token, "token-1")
        self.assertEqual(ctx.parts, ("api", "me"))

    def test_dispatch_attaches_database_from_handler(self):
        handler = RecordingHandler(session=make_session("admin"))
        sentinel = object()
        handler.database = sentinel
        dispatch.dispatch_api(handler, "GET", "/api/me", {})
        self.assertIs(handler.calls[0][1].db, sentinel)

    def test_dispatch_falls_back_to_process_database(self):
        sentinel = object()
        with mock.patch.object(app_db, "_database", sentinel):
            handler = RecordingHandler(session=make_session("admin"))
            dispatch.dispatch_api(handler, "GET", "/api/me", {})
        self.assertIs(handler.calls[0][1].db, sentinel)

    def test_dispatch_passes_path_params(self):
        handler = RecordingHandler(session=make_session("admin"))
        dispatch.dispatch_api(handler, "GET", "/api/teachers/7/classes", {})
        name, _, params = handler.calls[0]
        self.assertEqual(name, "api_teacher_classes")
        self.assertEqual(params, {"teacher_id": "7"})

    def test_role_policy_forbidden_without_calling_handler(self):
        handler = RecordingHandler(session=make_session("teacher"))
        dispatch.dispatch_api(handler, "GET", "/api/users", {})
        self.assertEqual(handler.responses[0][0], 403)
        self.assertIn("只有管理员可以管理用户账号", handler.responses[0][1]["error"])
        self.assertEqual(handler.calls, [])

    def test_student_catch_all_returns_403(self):
        handler = RecordingHandler(session=make_session("student", student_id=None))
        dispatch.dispatch_api(handler, "GET", "/api/students", {})
        self.assertEqual(handler.responses[0][0], 403)
        self.assertIn("学生账号只能访问", handler.responses[0][1]["error"])

    def test_handler_value_error_becomes_400(self):
        handler = RecordingHandler(session=make_session("student", student_id=9))
        dispatch.dispatch_api(handler, "DELETE", "/api/my/enrollments/abc", {})
        self.assertEqual(handler.responses[0][0], 400)
        self.assertIn("选课记录编号必须是整数", handler.responses[0][1]["error"])

    def test_unexpected_error_is_logged_and_mapped_to_500(self):
        class ExplodingHandler(RecordingHandler):
            def api_me(self, ctx):
                raise RuntimeError("意外错误")

        handler = ExplodingHandler(session=make_session("admin"))
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            dispatch.dispatch_api(handler, "GET", "/api/me", {})
        self.assertEqual(handler.responses[0][0], 500)
        self.assertEqual(handler.responses[0][1]["error"], "服务器处理失败，请稍后重试。")
        self.assertNotIn("意外错误", handler.responses[0][1]["error"])
        self.assertIn("RuntimeError", stderr.getvalue())

    def test_database_error_is_not_logged_as_traceback(self):
        class BrokenHandler(RecordingHandler):
            def api_me(self, ctx):
                raise IntegrityError(1062, "Duplicate entry")

        handler = BrokenHandler(session=make_session("admin"))
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            dispatch.dispatch_api(handler, "GET", "/api/me", {})
        self.assertEqual(handler.responses[0][0], 409)
        self.assertEqual(stderr.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
