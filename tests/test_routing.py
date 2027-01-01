"""路由表单元测试：验证路径模板匹配、角色过滤与请求上下文。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from web import routing as web_routing
from web.routing import RequestContext, Route, find_public_route, match_route


class RouteTemplateTests(unittest.TestCase):
    def test_exact_and_wildcard_suffix(self):
        route = Route("*", "/api/announcements/**", "api_announcements")
        self.assertEqual(route.match("/api/announcements"), {})
        self.assertEqual(route.match("/api/announcements/"), {})
        self.assertEqual(route.match("/api/announcements/12"), {})
        self.assertEqual(route.match("/api/announcements/12/extra"), {})
        self.assertIsNone(route.match("/api/announcements-extra"))
        self.assertIsNone(route.match("/api/announcement"))

    def test_param_segment_and_optional_empty_segment(self):
        route = Route("GET", "/api/export/<resource?>/**", "api_export")
        self.assertEqual(route.match("/api/export/students"), {"resource": "students"})
        self.assertEqual(route.match("/api/export/students/extra"), {"resource": "students"})
        self.assertEqual(route.match("/api/export/"), {"resource": ""})
        self.assertIsNone(route.match("/api/export"))

    def test_drop_route_binds_enrollment_id(self):
        route = Route("DELETE", "/api/my/enrollments/<enrollment_id>/**", "api_my_enrollment_drop")
        self.assertEqual(route.match("/api/my/enrollments/42"), {"enrollment_id": "42"})
        self.assertEqual(route.match("/api/my/enrollments/42/extra"), {"enrollment_id": "42"})
        self.assertIsNone(route.match("/api/my/enrollments/"))
        self.assertTrue(route.accepts("DELETE"))
        self.assertFalse(route.accepts("GET"))

    def test_misplaced_wildcard_rejected(self):
        with self.assertRaises(ValueError):
            Route("GET", "/api/**/x", "handler")


class RouteMatchingTests(unittest.TestCase):
    def assertRoute(self, method, path, role, handler, **params):
        route, matched = match_route(method, path, role)
        self.assertIsNotNone(route, (method, path, role))
        self.assertEqual(route.handler, handler, (method, path, role))
        self.assertEqual(matched, params, (method, path, role))

    def test_public_routes(self):
        route, params = find_public_route("POST", "/api/login")
        self.assertEqual(route.handler, "api_login")
        self.assertEqual(params, {})
        route, params = find_public_route("GET", "/api/config")
        self.assertEqual(route.handler, "api_config")
        self.assertEqual(params, {})
        self.assertIsNone(find_public_route("GET", "/api/login")[0])
        self.assertIsNone(find_public_route("PUT", "/api/login")[0])
        self.assertIsNone(find_public_route("GET", "/api/me")[0])

    def test_public_routes_are_skipped_in_authenticated_matching(self):
        # 公开路由由分发器先按 find_public_route 处理；已登录匹配阶段不再返回
        route, _ = match_route("POST", "/api/login", "admin")
        self.assertEqual(route.handler, "api_resource_crud")

    def test_common_routes(self):
        self.assertRoute("POST", "/api/logout", "student", "api_logout")
        self.assertRoute("GET", "/api/me", "teacher", "api_me")
        self.assertRoute("POST", "/api/my/password", "student", "api_change_password")

    def test_student_portal_routes(self):
        self.assertRoute("GET", "/api/my/profile", "student", "api_my_profile")
        self.assertRoute("GET", "/api/my/enrollments", "student", "api_my_enrollments")
        self.assertRoute("POST", "/api/my/enrollments", "student", "api_my_enrollment_create")
        self.assertRoute(
            "DELETE",
            "/api/my/enrollments/42",
            "student",
            "api_my_enrollment_drop",
            enrollment_id="42",
        )
        self.assertRoute("GET", "/api/my/transcript", "student", "api_my_transcript")
        self.assertRoute("GET", "/api/my/transcript/export", "student", "api_my_transcript_export")
        self.assertRoute("GET", "/api/my/enrollment-window", "student", "api_my_enrollment_window")
        self.assertRoute("GET", "/api/my/available-courses", "student", "api_my_available_courses")

    def test_student_only_routes_do_not_match_other_roles(self):
        # 非学生访问 /api/my/* 继续落入通用兜底路由，保持原有 404 判定
        self.assertRoute("GET", "/api/my/profile", "admin", "api_resource_crud")
        self.assertRoute("GET", "/api/my/enrollments", "teacher", "api_resource_crud")
        self.assertRoute("DELETE", "/api/my/enrollments/42", "admin", "api_resource_crud")

    def test_announcements_and_common_routes_win_over_student_catch_all(self):
        self.assertRoute("GET", "/api/announcements", "student", "api_announcements")
        self.assertRoute("GET", "/api/announcements/3", "student", "api_announcements")
        self.assertRoute("POST", "/api/my/password", "student", "api_change_password")
        # 其余未列出的接口由学生兜底路由统一处理为 403
        self.assertRoute("GET", "/api/students", "student", "api_student_denied")
        self.assertRoute("PUT", "/api/my/enrollments/42", "student", "api_student_denied")
        self.assertRoute("GET", "/api/export/students", "student", "api_student_denied")

    def test_admin_and_teacher_routes(self):
        self.assertRoute("POST", "/api/mock/seed", "admin", "api_mock_seed")
        self.assertRoute("POST", "/api/mock/clean", "admin", "api_mock_clean")
        self.assertRoute("GET", "/api/users", "admin", "api_users")
        self.assertRoute("POST", "/api/users/3/reset-password", "admin", "api_users")
        self.assertRoute("GET", "/api/audit-logs/export", "admin", "api_audit_logs")
        self.assertRoute("POST", "/api/audit-logs", "admin", "api_audit_logs")
        self.assertRoute("DELETE", "/api/enrollment-settings", "admin", "api_enrollment_settings")
        self.assertRoute(
            "PUT",
            "/api/teachers/7/classes",
            "admin",
            "api_teacher_classes",
            teacher_id="7",
        )
        self.assertRoute(
            "POST",
            "/api/import/students",
            "admin",
            "api_import",
            resource="students",
        )
        self.assertRoute("GET", "/api/export/students", "teacher", "api_export", resource="students")
        self.assertRoute("GET", "/api/stats", "admin", "api_stats")
        self.assertRoute("GET", "/api/transcript", "teacher", "api_transcript")
        self.assertRoute("GET", "/api/transcript/export", "teacher", "api_transcript_export")

    def test_admin_only_routes_carry_role_and_message(self):
        route, _ = match_route("GET", "/api/users", "teacher")
        self.assertEqual(route.handler, "api_users")
        self.assertEqual(route.roles, ("admin",))
        self.assertIn("管理用户账号", route.forbidden)

        route, _ = match_route("POST", "/api/import/students", "teacher")
        self.assertEqual(route.handler, "api_import")
        self.assertNotIn("teacher", route.roles)

        route, _ = match_route("GET", "/api/stats", "teacher")
        self.assertEqual(route.handler, "api_stats")
        self.assertIn("教师账号", route.forbidden)

    def test_teaching_and_course_teacher_routes(self):
        self.assertRoute("GET", "/api/my/teaching-courses", "teacher", "api_my_teaching_courses")
        self.assertRoute(
            "GET",
            "/api/my/teaching-enrollments",
            "teacher",
            "api_my_teaching_enrollments",
        )
        self.assertRoute(
            "PUT",
            "/api/my/teaching-enrollments/5/score",
            "teacher",
            "api_my_teaching_score_save",
            enrollment_id="5",
        )
        self.assertRoute("GET", "/api/course-teachers", "admin", "api_course_teachers")
        self.assertRoute("POST", "/api/course-teachers", "admin", "api_course_teachers")
        self.assertRoute("DELETE", "/api/course-teachers/3", "admin", "api_course_teachers")
        self.assertRoute(
            "POST",
            "/api/enrollments/5/lock",
            "admin",
            "api_enrollment_lock",
            enrollment_id="5",
        )
        self.assertRoute(
            "POST",
            "/api/enrollments/5/unlock",
            "admin",
            "api_enrollment_unlock",
            enrollment_id="5",
        )

        # 非教师访问教师端接口命中后按角色拒绝
        route, _ = match_route("GET", "/api/my/teaching-courses", "admin")
        self.assertEqual(route.handler, "api_my_teaching_courses")
        self.assertEqual(route.roles, ("teacher",))
        self.assertIn("教师账号", route.forbidden)
        route, _ = match_route("GET", "/api/my/teaching-courses", "student")
        self.assertEqual(route.handler, "api_my_teaching_courses")

        # 教师访问管理员任课维护与成绩锁定接口时返回角色拒绝信息
        route, _ = match_route("GET", "/api/course-teachers", "teacher")
        self.assertEqual(route.handler, "api_course_teachers")
        self.assertEqual(route.roles, ("admin",))
        self.assertIn("任课教师", route.forbidden)
        route, _ = match_route("POST", "/api/enrollments/5/lock", "teacher")
        self.assertEqual(route.handler, "api_enrollment_lock")
        self.assertIn("锁定或解锁成绩", route.forbidden)

    def test_fallback_resource_crud_routes(self):
        self.assertRoute("GET", "/api/students", "admin", "api_resource_crud")
        self.assertRoute("POST", "/api/students", "teacher", "api_resource_crud")
        self.assertRoute("GET", "/api/options", "teacher", "api_resource_crud")
        self.assertRoute("POST", "/api/stats", "admin", "api_resource_crud")
        self.assertRoute("GET", "/api/export", "admin", "api_resource_crud")
        self.assertRoute("GET", "/api/import/students", "admin", "api_resource_crud")
        self.assertRoute("GET", "/api/transcript/other", "admin", "api_resource_crud")
        self.assertRoute("GET", "/api/not-exists", "admin", "api_resource_crud")
        self.assertRoute("GET", "/api", "admin", "api_resource_crud")


class RouteTableConsistencyTests(unittest.TestCase):
    def test_every_route_handler_exists_on_request_handler(self):
        from web.web_app import WebRequestHandler

        for route in web_routing.ROUTES:
            self.assertTrue(
                callable(getattr(WebRequestHandler, route.handler, None)),
                f"路由 {route.pattern} 指向不存在的处理函数 {route.handler}",
            )

    def test_route_role_sets_are_valid(self):
        for route in web_routing.ROUTES:
            for roles in (route.roles, route.only_for_roles):
                if roles is not None:
                    self.assertTrue(roles, f"路由 {route.pattern} 的角色集合不能为空")
                    self.assertTrue(set(roles) <= {"admin", "teacher", "student"}, route.pattern)

    def test_unknown_api_paths_fall_through_to_resource_crud(self):
        self.assertEqual(web_routing.ROUTES[-1].handler, "api_resource_crud")
        self.assertEqual(web_routing.ROUTES[-1].methods, "*")


class RequestContextTests(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def fake_get_class_ids(db, user):
            self.calls.append(user)
            return [11, 12]

        original = web_routing.get_teacher_class_ids
        web_routing.get_teacher_class_ids = fake_get_class_ids
        self.addCleanup(setattr, web_routing, "get_teacher_class_ids", original)

    def test_attach_session_sets_fields(self):
        ctx = RequestContext("GET", "/api/me", ("api", "me"), {})
        session = {"user": {"id": 1, "role": "admin"}}
        ctx.attach_session("token-1", session, db="DB")
        self.assertEqual(ctx.db, "DB")
        self.assertEqual(ctx.token, "token-1")
        self.assertEqual(ctx.user, {"id": 1, "role": "admin"})
        self.assertEqual(ctx.role, "admin")

    def test_teacher_class_ids_loaded_lazily_once(self):
        ctx = RequestContext("GET", "/api/students", ("api", "students"), {})
        ctx.attach_session("token-2", {"user": {"id": 2, "role": "teacher"}}, db=object())
        self.assertEqual(self.calls, [])
        self.assertEqual(ctx.teacher_class_ids, [11, 12])
        self.assertEqual(ctx.teacher_class_ids, [11, 12])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["role"], "teacher")


if __name__ == "__main__":
    unittest.main()
