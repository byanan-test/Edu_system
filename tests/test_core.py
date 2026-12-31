"""核心逻辑单元测试：不依赖真实 MySQL，可直接运行。"""

from datetime import datetime
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import web.web_app as web_app
from models.announcement import Announcement
from dao.announcement_dao import AnnouncementDAO
from dao.audit_dao import AuditDAO
from models.audit_log import AuditLog
from models.course import Course
from csv_transfer import (
    build_audit_export_rows,
    build_transcript_export,
    format_datetime_text,
)
from dao.dao_utils import PagedQueryMixin
from models.enrollment import Enrollment
from models.enrollment_window import (
    default_semester,
    evaluate_window,
    normalize_datetime_text,
    validate_window_settings,
)
from password_utils import hash_password, verify_password
from dao.settings_dao import SettingsDAO
from dao.stats_dao import StatsDAO
from dao.student_dao import StudentDAO
from models.students import Student
from dao.transcript_dao import TranscriptDAO
from models.user import User
from web.web_helpers import parse_flag
from web.web_security import SECURITY_HEADERS, LoginRateLimiter, login_rate_key
from web import permissions as web_permissions
from web import sessions as web_sessions


class EnrollmentTests(unittest.TestCase):
    def test_calculate_final(self):
        self.assertEqual(Enrollment.calculate_final(80, 90), 87.0)
        self.assertEqual(Enrollment.calculate_final(0, 0), 0.0)
        self.assertIsNone(Enrollment.calculate_final(80, None))
        self.assertIsNone(Enrollment.calculate_final(None, None))

    def test_resolve_status(self):
        self.assertEqual(Enrollment.resolve_status("已选课", 87.0), "已完成")
        self.assertEqual(Enrollment.resolve_status("已选课", 50.0), "不及格")
        self.assertEqual(Enrollment.resolve_status("已选课", 60.0), "已完成")
        self.assertEqual(Enrollment.resolve_status("已退课", 90.0), "已退课")
        self.assertEqual(Enrollment.resolve_status("已完成", None), "已选课")
        self.assertEqual(Enrollment.resolve_status("不及格", None), "已选课")
        self.assertEqual(Enrollment.resolve_status("休学", None), "休学")


class PasswordTests(unittest.TestCase):
    def test_hash_and_verify(self):
        stored = hash_password("secret123")
        self.assertNotIn("secret123", stored)
        self.assertTrue(verify_password("secret123", stored))
        self.assertFalse(verify_password("wrong", stored))
        self.assertFalse(verify_password("secret123", ""))
        self.assertFalse(verify_password("secret123", "broken-hash"))

    def test_hash_uses_random_salt(self):
        self.assertNotEqual(hash_password("same"), hash_password("same"))


class TranscriptTests(unittest.TestCase):
    def test_score_to_gpa(self):
        self.assertEqual(TranscriptDAO.score_to_gpa(95), 4.0)
        self.assertEqual(TranscriptDAO.score_to_gpa(90), 4.0)
        self.assertEqual(TranscriptDAO.score_to_gpa(85), 3.7)
        self.assertEqual(TranscriptDAO.score_to_gpa(60), 1.0)
        self.assertEqual(TranscriptDAO.score_to_gpa(59.9), 0.0)
        self.assertIsNone(TranscriptDAO.score_to_gpa(None))


class UserModelTests(unittest.TestCase):
    def test_role_label(self):
        user = User(uid=1, username="admin", display_name="管理员", role="admin")
        self.assertEqual(user.role_label, "管理员")
        self.assertEqual(User(role="teacher").role_label, "教师")
        self.assertEqual(User(role="student").role_label, "学生")

    def test_user_dict_includes_binding(self):
        user = User(
            uid=2,
            username="student01",
            display_name="学生01",
            role="student",
            student_id=10,
            student_name="张三",
            student_no="2026001",
        )
        data = web_app.user_to_dict(user)
        self.assertEqual(data["student_id"], 10)
        self.assertEqual(data["student_name"], "张三")
        self.assertEqual(data["student_no"], "2026001")
        self.assertEqual(data["status"], "active")
        self.assertEqual(data["status_label"], "启用")

    def test_disabled_user_dict(self):
        user = User(uid=3, username="disabled", role="teacher", status="disabled")
        data = web_app.user_to_dict(user)
        self.assertEqual(data["status"], "disabled")
        self.assertEqual(data["status_label"], "停用")

    def test_build_user_accepts_status(self):
        builder = web_app.WebRequestHandler.build_user
        user = builder(
            None,
            {
                "username": "teacher02",
                "display_name": "教师02",
                "role": "teacher",
                "password": "secret123",
                "status": "disabled",
            },
        )
        self.assertEqual(user.status, "disabled")

        with self.assertRaises(ValueError):
            builder(
                None,
                {
                    "username": "teacher03",
                    "role": "teacher",
                    "password": "secret123",
                    "status": "unknown",
                },
            )

    def test_password_validation(self):
        self.assertEqual(web_app.validate_password("secret123"), "secret123")
        with self.assertRaises(ValueError):
            web_app.validate_password("123")

    def test_non_student_role_clears_student_binding(self):
        builder = web_app.WebRequestHandler.build_user
        user = builder(
            None,
            {
                "username": "teacher01",
                "display_name": "教师01",
                "role": "teacher",
                "password": "secret123",
                "student_id": "10",
            },
        )
        self.assertIsNone(user.student_id)

    def test_student_role_requires_binding(self):
        builder = web_app.WebRequestHandler.build_user
        with self.assertRaises(ValueError):
            builder(
                None,
                {
                    "username": "student02",
                    "display_name": "学生02",
                    "role": "student",
                    "password": "secret123",
                },
            )


class WebHelperTests(unittest.TestCase):
    def test_build_model_and_validation(self):
        major = web_app.build_model(
            "majors",
            {
                "major_code": " CS ",
                "major_name": "计算机",
                "department": "",
                "description": "",
            },
        )
        self.assertEqual(major.major_code, "CS")
        self.assertIsNone(major.department)
        self.assertEqual(major.description, "无")

        student = web_app.build_model(
            "students",
            {
                "name": "张三",
                "gender": "男",
                "age": "20",
                "phone": "13800000000",
                "major_id": 3,
            },
        )
        self.assertEqual(student.status, "在读")

        with self.assertRaises(ValueError):
            web_app.build_model(
                "students",
                {
                    "name": "",
                    "gender": "男",
                    "age": 20,
                    "phone": "1",
                    "major_id": 1,
                },
            )

        with self.assertRaises(ValueError):
            web_app.build_model(
                "enrollments",
                {
                    "student_id": 1,
                    "course_id": 2,
                    "semester": "",
                },
            )

        with self.assertRaises(ValueError):
            web_app.build_model(
                "enrollments",
                {
                    "student_id": 1,
                    "course_id": 2,
                    "semester": "2026/2027-1",
                },
            )

    def test_enrollment_status_auto_resolve(self):
        enrollment = web_app.build_model(
            "enrollments",
            {
                "student_id": 1,
                "course_id": 2,
                "semester": "2026-2027-1",
                "usual_score": "30",
                "exam_score": "40",
                "status": "已选课",
            },
        )
        self.assertEqual(enrollment.final_score, 37.0)
        self.assertEqual(enrollment.status, "不及格")

        dropped = web_app.build_model(
            "enrollments",
            {
                "student_id": 1,
                "course_id": 2,
                "semester": "2026-2027-1",
                "usual_score": "80",
                "exam_score": "90",
                "status": "已退课",
            },
        )
        self.assertEqual(dropped.status, "已退课")

    def test_extract_filters(self):
        filters = web_app.extract_filters(
            "courses",
            {
                "major_id": ["public"],
                "course_type": ["必修"],
                "unknown": ["x"],
            },
        )
        self.assertEqual(filters, {"course_type": "必修", "public_only": "1"})
        self.assertEqual(
            web_app.extract_filters("students", {"major_id": ["2"], "status": [""]}),
            {"major_id": "2"},
        )

    def test_export_rows(self):
        headers, rows = web_app.build_export_rows(
            "students",
            [
                Student(
                    sid=1,
                    student_no="S001",
                    name="张三",
                    gender="男",
                    age=20,
                    phone="13800000000",
                    status="在读",
                    class_no="CS-1",
                    major_code="CS",
                    description="无",
                )
            ],
        )
        self.assertIn("major_code", headers)
        self.assertEqual(rows[0][0], "S001")
        self.assertEqual(rows[0][7], "CS")

        headers, rows = web_app.build_export_rows(
            "courses",
            [
                Course(
                    cid=1,
                    course_no="CS-1",
                    course_name="算法",
                    credit=3.5,
                    class_hours=48,
                    course_type="必修",
                    major_code="CS",
                    description="无",
                )
            ],
        )
        self.assertEqual(headers[0], "course_no")
        self.assertEqual(rows[0][5], "CS")

    def test_import_payload(self):
        payload = web_app.build_student_import_payload(
            {
                "student_no": "S001",
                "name": "张三",
                "gender": "男",
                "age": "20",
                "phone": "138",
                "status": "",
                "class_no": "CS-1",
                "major_code": "CS",
                "description": "",
            },
            {"CS": 1},
            {"CS-1": 2},
        )
        self.assertEqual(payload["major_id"], 1)
        self.assertEqual(payload["class_id"], 2)
        self.assertEqual(payload["status"], "在读")

        with self.assertRaises(ValueError):
            web_app.build_student_import_payload({"name": "张三", "major_code": "NOPE"}, {"CS": 1}, {})

        course_payload = web_app.build_course_import_payload(
            {
                "course_no": "C1",
                "course_name": "课程",
                "credit": "2",
                "class_hours": "32",
                "course_type": "",
                "major_code": "",
            },
            {},
        )
        self.assertIsNone(course_payload["major_id"])
        self.assertEqual(course_payload["course_type"], "必修")

    def test_friendly_db_error(self):
        from pymysql.err import DataError, IntegrityError, OperationalError

        self.assertIn("重复", web_app.friendly_db_error(IntegrityError(1062, "dup")))
        self.assertIn("引用", web_app.friendly_db_error(IntegrityError(1451, "fk")))
        self.assertIn("过长", web_app.friendly_db_error(DataError(1406, "long")))
        self.assertEqual(
            web_app.friendly_db_error(OperationalError(1644, "业务规则拒绝")),
            "业务规则拒绝",
        )
        self.assertIn("字段约束", web_app.friendly_db_error(OperationalError(3819, "x")))


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = []
        self.lastrowid = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.connection.executed.append((sql, params))
        if "AS major_count" in sql:
            self.result = [
                {
                    "major_count": 2,
                    "class_count": 3,
                    "student_count": 4,
                    "course_count": 5,
                    "enrollment_count": 6,
                }
            ]
        elif "GROUP BY semester" in sql:
            self.result = [
                {
                    "semester": "2026-2027-1",
                    "total": 2,
                    "avg_final": 80.5,
                    "scored_count": 2,
                    "pass_count": 2,
                }
            ]
        elif "AS scored_count" in sql:
            self.result = [
                {
                    "scored_count": 2,
                    "avg_final": 80.5,
                    "max_final": 90,
                    "min_final": 71,
                    "pass_count": 2,
                }
            ]
        elif "AS seg_90" in sql:
            self.result = [
                {
                    "seg_90": 1,
                    "seg_80": 1,
                    "seg_70": 0,
                    "seg_60": 0,
                    "seg_fail": 0,
                }
            ]
        elif "GROUP BY status" in sql:
            self.result = [{"label": "在读", "total": 4}]
        elif "GROUP BY COALESCE" in sql:
            self.result = [{"label": "计算机", "total": 4}]
        elif "GROUP BY course_type" in sql:
            self.result = [{"label": "必修", "total": 5}]
        elif "GROUP BY c.id" in sql:
            self.result = [{"label": "算法", "total": 2}]
        elif "COUNT(*)" in sql:
            self.result = [{"total": self.connection.total}]
        else:
            self.result = self.connection.rows
        return len(self.result)

    def executemany(self, sql, params_list):
        self.connection.executed.append((sql, list(params_list)))
        return len(params_list)

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return list(self.result)


class FakeConnection:
    def __init__(self, total=0, rows=None):
        self.executed = []
        self.total = total
        self.rows = rows or []

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class FakeDB:
    def __init__(self, total=0, rows=None):
        self.connection = FakeConnection(total, rows)

    def connect_database(self):
        return self.connection


class DummyDAO(PagedQueryMixin):
    SELECT_SQL = "SELECT id, name FROM demo"
    KEYWORD_COLUMNS = ("name",)
    FILTER_COLUMNS = {
        "status": ("status = %s", True),
        "empty": ("x IS NULL", False),
    }
    SORT_COLUMNS = {"id": "id", "name": "name"}
    DEFAULT_SORT = "id"

    def __init__(self, db):
        self.db = db

    @staticmethod
    def _row_to_object(row):
        return dict(row)


class PagedQueryTests(unittest.TestCase):
    def test_query_builds_filters_and_pagination(self):
        db = FakeDB(total=25, rows=[{"id": 11, "name": "A"}])
        result = DummyDAO(db).query(
            keyword="a",
            filters={"status": "在读", "empty": "1", "ignored": "x"},
            sort="name",
            order="asc",
            page=2,
            page_size=10,
        )
        self.assertEqual(result["total"], 25)
        self.assertEqual(result["page"], 2)
        self.assertEqual(result["items"], [{"id": 11, "name": "A"}])

        count_sql, count_params = db.connection.executed[0]
        self.assertIn("name LIKE %s", count_sql)
        self.assertIn("status = %s", count_sql)
        self.assertIn("x IS NULL", count_sql)
        self.assertEqual(count_params, ("%a%", "在读"))

        list_sql, list_params = db.connection.executed[1]
        self.assertIn("ORDER BY name ASC", list_sql)
        self.assertIn("LIMIT %s OFFSET %s", list_sql)
        self.assertEqual(list_params, ("%a%", "在读", 10, 10))

    def test_query_clamps_page_and_sort(self):
        db = FakeDB(total=5, rows=[])
        result = DummyDAO(db).query(
            sort="bad; DROP TABLE demo",
            order="asc",
            page=9,
            page_size=10,
        )
        self.assertEqual(result["page"], 1)
        list_sql, list_params = db.connection.executed[1]
        self.assertIn("ORDER BY id ASC", list_sql)
        self.assertEqual(list_params, (10, 0))

    def test_query_page_size_zero_returns_all(self):
        db = FakeDB(total=5, rows=[{"id": 1, "name": "A"}])
        result = DummyDAO(db).query(page_size=0)
        self.assertEqual(result["page_size"], 0)
        list_sql, list_params = db.connection.executed[1]
        self.assertNotIn("LIMIT", list_sql)
        self.assertEqual(list_params, ())

    def test_query_appends_extra_conditions(self):
        db = FakeDB(total=1, rows=[{"id": 1, "name": "A"}])
        DummyDAO(db).query(
            page_size=10,
            extra_conditions=[("s.class_id IN (%s, %s)", [1, 2])],
        )
        count_sql, count_params = db.connection.executed[0]
        self.assertIn("s.class_id IN (%s, %s)", count_sql)
        self.assertEqual(count_params, (1, 2))


class StudentDAOTests(unittest.TestCase):
    def test_paged_query_maps_student_rows(self):
        row = {
            "id": 107,
            "student_no": "S107",
            "name": "测试学生",
            "gender": "女",
            "age": 20,
            "phone": "13800000000",
            "description": None,
            "class_id": 20,
            "major_id": 1,
            "status": "在读",
            "class_name": "测试班级",
            "class_no": "C20",
            "major_name": "计算机科学与技术",
            "major_code": "CS",
            "account_id": 9,
            "account_username": "s107",
            "account_status": "active",
        }
        result = StudentDAO(FakeDB(total=1, rows=[row])).query(page_size=10)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0].sid, 107)
        self.assertEqual(result["items"][0].student_no, "S107")
        self.assertEqual(result["items"][0].class_name, "测试班级")
        self.assertEqual(result["items"][0].account_username, "s107")


class TeacherScopeTests(unittest.TestCase):
    def test_build_in_condition_uses_placeholders(self):
        condition, params = web_app.build_in_condition("s.class_id", [1, 2])
        self.assertEqual(condition, "s.class_id IN (%s, %s)")
        self.assertEqual(params, [1, 2])

    def test_empty_in_condition_rejected(self):
        with self.assertRaises(ValueError):
            web_app.build_in_condition("s.class_id", [])

    def test_scope_for_non_teacher_and_unbound_teacher(self):
        self.assertIsNone(web_app.get_teacher_class_ids(FakeDB(), {"role": "admin"}))
        self.assertEqual(
            web_app.get_teacher_class_ids(FakeDB(), {"role": "teacher", "teacher_id": None}),
            [],
        )

    def test_scope_loads_teacher_assignments(self):
        class FakeTeacherDAO:
            def __init__(self, db):
                self.db = db

            def get_class_ids(self, teacher_id):
                assert teacher_id == 7
                return [11, 12]

        original = web_permissions.TeacherDAO
        web_permissions.TeacherDAO = FakeTeacherDAO
        try:
            ids = web_app.get_teacher_class_ids(FakeDB(), {"role": "teacher", "teacher_id": 7})
        finally:
            web_permissions.TeacherDAO = original
        self.assertEqual(ids, [11, 12])

    def test_teacher_writable_resources_are_limited(self):
        self.assertEqual(
            web_app.TEACHER_WRITABLE_RESOURCES,
            {"students", "enrollments"},
        )


class StatsDAOTests(unittest.TestCase):
    def test_summary(self):
        summary = StatsDAO(FakeDB()).get_summary()
        self.assertEqual(summary["counts"]["students"], 4)
        self.assertEqual(summary["scores"]["pass_rate"], 100.0)
        self.assertEqual(summary["score_distribution"][0], {"segment": "90-100", "count": 1})
        self.assertEqual(summary["semester_trend"][0]["semester"], "2026-2027-1")
        self.assertEqual(summary["students_by_status"], [{"status": "在读", "count": 4}])


class LoginRateLimiterTests(unittest.TestCase):
    def test_locks_after_max_failures_and_unlocks(self):
        now = [1000.0]
        limiter = LoginRateLimiter(
            max_attempts=3,
            window_seconds=60,
            lock_seconds=120,
            clock=lambda: now[0],
        )
        key = login_rate_key("127.0.0.1", "Admin")
        self.assertEqual(limiter.retry_after(key), 0)
        self.assertEqual(limiter.record_failure(key), 0)
        self.assertEqual(limiter.record_failure(key), 0)
        self.assertEqual(limiter.record_failure(key), 120)
        self.assertGreater(limiter.retry_after(key), 0)

        now[0] += 121
        self.assertEqual(limiter.retry_after(key), 0)
        self.assertEqual(limiter.record_failure(key), 0)

    def test_reset_clears_failures(self):
        now = [50.0]
        limiter = LoginRateLimiter(
            max_attempts=2,
            window_seconds=60,
            lock_seconds=30,
            clock=lambda: now[0],
        )
        key = login_rate_key("127.0.0.1", "admin")
        limiter.record_failure(key)
        limiter.record_failure(key)
        self.assertGreater(limiter.retry_after(key), 0)
        limiter.reset(key)
        self.assertEqual(limiter.retry_after(key), 0)

    def test_window_expires_and_prune(self):
        now = [10.0]
        limiter = LoginRateLimiter(
            max_attempts=2,
            window_seconds=10,
            lock_seconds=30,
            clock=lambda: now[0],
        )
        key = "ip|user"
        limiter.record_failure(key)
        now[0] += 11
        limiter.prune()
        self.assertEqual(limiter.record_failure(key), 0)
        self.assertEqual(limiter.retry_after(key), 0)

    def test_rate_key_is_case_insensitive_for_username(self):
        self.assertEqual(
            login_rate_key("127.0.0.1", " Admin "),
            login_rate_key("127.0.0.1", "admin"),
        )
        self.assertNotEqual(
            login_rate_key("127.0.0.1", "admin"),
            login_rate_key("10.0.0.1", "admin"),
        )


class AnnouncementTests(unittest.TestCase):
    def test_build_announcement_defaults(self):
        item = web_app.build_announcement(
            {"title": " 考试安排 ", "content": " 请查看教务系统 "},
            {"id": 3, "username": "admin", "display_name": "管理员"},
        )
        self.assertEqual(item.title, "考试安排")
        self.assertEqual(item.content, "请查看教务系统")
        self.assertEqual(item.target_role, "all")
        self.assertEqual(item.pinned, 0)
        self.assertEqual(item.publisher_id, 3)
        self.assertEqual(item.publisher_name, "管理员")

        data = web_app.announcement_to_dict(item)
        self.assertEqual(data["target_label"], "全体")
        self.assertEqual(data["pinned_label"], "普通")

    def test_build_announcement_validation(self):
        with self.assertRaises(ValueError):
            web_app.build_announcement({"title": "", "content": "正文"})
        with self.assertRaises(ValueError):
            web_app.build_announcement({"title": "标题", "content": " "})
        with self.assertRaises(ValueError):
            web_app.build_announcement(
                {
                    "title": "标题",
                    "content": "正文",
                    "target_role": "guest",
                }
            )
        with self.assertRaises(ValueError):
            web_app.build_announcement(
                {
                    "title": "标题",
                    "content": "正文",
                    "pinned": "maybe",
                }
            )
        with self.assertRaises(ValueError):
            web_app.build_announcement({"title": "x" * 101, "content": "正文"})

    def test_build_announcement_edit_keeps_publisher_and_target(self):
        existing = Announcement(
            aid=5,
            title="旧标题",
            content="旧内容",
            target_role="teacher",
            pinned=1,
            publisher_id=2,
            publisher_name="王老师",
        )
        updated = web_app.build_announcement(
            {"title": "新标题", "content": "新内容", "pinned": "0"},
            {"id": 9, "username": "admin"},
            existing=existing,
        )
        self.assertEqual(updated.id, 5)
        self.assertEqual(updated.publisher_name, "王老师")
        self.assertEqual(updated.publisher_id, 2)
        self.assertEqual(updated.target_role, "teacher")
        self.assertEqual(updated.pinned, 0)
        self.assertEqual(updated.target_label, "教师")

    def test_parse_flag(self):
        self.assertEqual(parse_flag("1"), 1)
        self.assertEqual(parse_flag("true"), 1)
        self.assertEqual(parse_flag(True), 1)
        self.assertEqual(parse_flag("0"), 0)
        self.assertEqual(parse_flag(None), 0)
        with self.assertRaises(ValueError):
            parse_flag("abc")

    def test_announcement_dao_maps_rows(self):
        row = {
            "id": 3,
            "title": "选课通知",
            "content": "请按时选课",
            "target_role": "student",
            "pinned": 1,
            "publisher_id": 1,
            "publisher_name": "管理员",
            "created_at": None,
            "updated_at": None,
        }
        result = AnnouncementDAO(FakeDB(total=1, rows=[row])).query(page_size=10)
        item = result["items"][0]
        self.assertEqual(item.id, 3)
        self.assertEqual(item.target_label, "学生")
        self.assertEqual(item.pinned_label, "置顶")


class AuditLogTests(unittest.TestCase):
    def test_labels_and_truncation(self):
        entry = AuditLog(
            log_id=1,
            username="admin",
            role="admin",
            action="login_failed",
            resource="users",
            resource_id=8,
            detail="x" * 300,
            status="failed",
            ip="127.0.0.1",
        )
        self.assertEqual(entry.action_label, "登录失败")
        self.assertEqual(entry.status_label, "失败")
        self.assertEqual(entry.role_label, "管理员")
        self.assertEqual(entry.resource_id, "8")
        self.assertEqual(len(entry.detail), 255)
        self.assertEqual(AuditLog(action="unknown").action_label, "unknown")
        self.assertEqual(AuditLog().role_label, "—")

    def test_audit_to_dict(self):
        data = web_app.audit_to_dict(
            AuditLog(
                log_id=2,
                action="export",
                resource="students",
                status="success",
            )
        )
        self.assertEqual(data["id"], 2)
        self.assertEqual(data["action_label"], "导出")
        self.assertEqual(data["resource_label"], "学生")

    def test_audit_dao_add_truncates_and_passes_params(self):
        db = FakeDB()
        entry = AuditLog(
            user_id=1,
            username="admin",
            role="admin",
            action="create",
            resource="students",
            resource_id=12,
            detail="y" * 300,
            ip="127.0.0.1",
        )
        AuditDAO(db).add(entry)
        sql, params = db.connection.executed[0]
        self.assertIn("INSERT INTO audit_logs", sql)
        self.assertEqual(params[3], "create")
        self.assertEqual(params[6], "y" * 255)
        self.assertEqual(len(params[6]), 255)

    def test_audit_dao_query_maps_rows(self):
        row = {
            "id": 7,
            "user_id": 1,
            "username": "admin",
            "role": "admin",
            "action": "login",
            "resource": "users",
            "resource_id": "1",
            "detail": "登录成功",
            "status": "success",
            "ip": "127.0.0.1",
            "created_at": None,
        }
        result = AuditDAO(FakeDB(total=1, rows=[row])).query(page_size=10)
        item = result["items"][0]
        self.assertEqual(item.action_label, "登录")
        self.assertEqual(item.username, "admin")
        self.assertEqual(item.status_label, "成功")


class WebSecurityTests(unittest.TestCase):
    def test_security_headers(self):
        self.assertEqual(SECURITY_HEADERS["X-Content-Type-Options"], "nosniff")
        self.assertEqual(SECURITY_HEADERS["X-Frame-Options"], "DENY")
        csp = SECURITY_HEADERS["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("connect-src 'self'", csp)

    def test_web_app_reexports_helpers(self):
        for name in (
            "build_model",
            "build_export_rows",
            "build_student_import_payload",
            "build_course_import_payload",
            "user_to_dict",
            "friendly_db_error",
            "build_announcement",
            "audit_to_dict",
        ):
            self.assertTrue(callable(getattr(web_app, name)), name)


class EnrollmentWindowTests(unittest.TestCase):
    def test_default_semester(self):
        self.assertEqual(default_semester(datetime(2026, 9, 1)), "2026-2027-1")
        self.assertEqual(default_semester(datetime(2026, 12, 31)), "2026-2027-1")
        self.assertEqual(default_semester(datetime(2027, 1, 15)), "2026-2027-1")
        self.assertEqual(default_semester(datetime(2027, 3, 1)), "2026-2027-2")

    def test_normalize_datetime_text(self):
        self.assertEqual(
            normalize_datetime_text("2026-12-31 08:30", "开始时间"),
            "2026-12-31T08:30",
        )
        self.assertEqual(
            normalize_datetime_text("2026-12-31T08:30:45", "开始时间"),
            "2026-12-31T08:30",
        )
        self.assertEqual(normalize_datetime_text("", "开始时间"), "")
        with self.assertRaises(ValueError):
            normalize_datetime_text("明天", "开始时间")

    def test_validate_window_settings(self):
        settings = validate_window_settings(
            {
                "enrollment_open": "true",
                "enrollment_semester": "2026-2027-1",
                "enrollment_start": "2026-12-01 08:00",
                "enrollment_end": "2026-12-31T23:59",
            }
        )
        self.assertEqual(settings["enrollment_open"], "1")
        self.assertEqual(settings["enrollment_start"], "2026-12-01T08:00")
        self.assertEqual(settings["enrollment_end"], "2026-12-31T23:59")

        with self.assertRaises(ValueError):
            validate_window_settings(
                {
                    "enrollment_open": "1",
                    "enrollment_start": "2026-12-31T08:00",
                    "enrollment_end": "2026-12-31T08:00",
                }
            )
        with self.assertRaises(ValueError):
            validate_window_settings(
                {
                    "enrollment_open": "1",
                    "enrollment_semester": "2026-1",
                }
            )

    def test_evaluate_window_states(self):
        closed = evaluate_window({}, now=datetime(2026, 12, 31, 10, 0))
        self.assertFalse(closed["open"])
        self.assertIn("尚未开放", closed["message"])
        self.assertEqual(closed["semester"], "2026-2027-1")

        opened = evaluate_window(
            {
                "enrollment_open": "1",
                "enrollment_semester": "2026-2027-1",
                "enrollment_start": "2026-12-01T08:00",
                "enrollment_end": "2027-01-15T18:00",
            },
            now=datetime(2026, 12, 31, 10, 0),
        )
        self.assertTrue(opened["open"])
        self.assertIn("进行中", opened["message"])

        before = evaluate_window(
            {
                "enrollment_open": "1",
                "enrollment_start": "2027-01-01T08:00",
            },
            now=datetime(2026, 12, 31, 10, 0),
        )
        self.assertFalse(before["open"])
        self.assertIn("将于", before["message"])

        after = evaluate_window(
            {
                "enrollment_open": "1",
                "enrollment_end": "2026-12-30T18:00",
            },
            now=datetime(2026, 12, 31, 10, 0),
        )
        self.assertFalse(after["open"])
        self.assertIn("已于", after["message"])

        always_open = evaluate_window(
            {"enrollment_open": "1"},
            now=datetime(2026, 12, 31, 10, 0),
        )
        self.assertTrue(always_open["open"])


class SettingsDAOTests(unittest.TestCase):
    def test_get_window_settings_merges_defaults(self):
        db = FakeDB(
            rows=[
                {"setting_key": "enrollment_open", "setting_value": "1"},
                {"setting_key": "enrollment_semester", "setting_value": "2026-2027-1"},
            ]
        )
        settings = SettingsDAO(db).get_window_settings()
        self.assertEqual(settings["enrollment_open"], "1")
        self.assertEqual(settings["enrollment_semester"], "2026-2027-1")
        self.assertEqual(settings["enrollment_start"], "")

    def test_set_window_settings_validates_and_writes(self):
        db = FakeDB()
        dao = SettingsDAO(db)
        saved = dao.set_window_settings(
            {
                "enrollment_open": "1",
                "enrollment_semester": "2026-2027-1",
                "enrollment_start": "2026-12-01T08:00",
                "enrollment_end": "2026-12-31T18:00",
            }
        )
        self.assertEqual(saved["enrollment_open"], "1")
        sql, params = db.connection.executed[0]
        self.assertIn("INSERT INTO system_settings", sql)
        self.assertEqual(len(params), 4)

        with self.assertRaises(ValueError):
            dao.set_window_settings({"enrollment_semester": "bad"})


class ExportRowsTests(unittest.TestCase):
    def test_format_datetime_text(self):
        self.assertEqual(
            format_datetime_text(datetime(2026, 12, 31, 9, 8, 7)),
            "2026-12-31 09:08:07",
        )
        self.assertEqual(format_datetime_text(None), "")
        self.assertEqual(
            format_datetime_text("2026-12-31T09:08:07"),
            "2026-12-31 09:08:07",
        )

    def test_build_transcript_export(self):
        transcript = {
            "student": {
                "student_no": "2026001",
                "name": "张三",
                "gender": "男",
                "class_name": "计科1班",
                "major_name": "计算机科学与技术",
                "status": "在读",
            },
            "records": [
                {
                    "semester": "2026-2027-1",
                    "course_no": "CS101",
                    "course_name": "程序设计",
                    "credit": 3.0,
                    "course_type": "必修",
                    "usual_score": 85.0,
                    "exam_score": 90.0,
                    "final_score": 88.5,
                    "gpa": 3.7,
                    "status": "已完成",
                }
            ],
            "summary": {
                "total_courses": 1,
                "passed_courses": 1,
                "earned_credits": 3.0,
                "attempted_credits": 3.0,
                "average_score": 88.5,
                "gpa": 3.7,
            },
        }
        headers, rows = build_transcript_export(transcript)
        self.assertEqual(headers[0], "学号")
        self.assertEqual(headers[-1], "选课状态")
        self.assertEqual(rows[0][0], "2026001")
        self.assertEqual(rows[0][8], "程序设计")
        self.assertEqual(rows[0][15], "已完成")
        self.assertEqual(rows[-2], [])
        self.assertEqual(rows[-1][0], "学业汇总")

    def test_build_audit_export_rows(self):
        items = [
            AuditLog(
                log_id=3,
                username="admin",
                role="admin",
                action="export",
                resource="students",
                resource_id="",
                detail="导出学生 2 条",
                status="success",
                ip="127.0.0.1",
                created_at=datetime(2026, 12, 31, 9, 0, 0),
            ),
            AuditLog(
                log_id=4,
                username="guest",
                role="",
                action="login_failed",
                resource="users",
                detail="密码错误",
                status="failed",
                ip="10.0.0.1",
                created_at=None,
            ),
        ]
        headers, rows = build_audit_export_rows(items)
        self.assertEqual(headers[0], "编号")
        self.assertEqual(rows[0][2], "admin")
        self.assertEqual(rows[0][3], "管理员")
        self.assertEqual(rows[0][4], "导出")
        self.assertEqual(rows[0][5], "学生")
        self.assertEqual(rows[0][8], "成功")
        self.assertEqual(rows[1][3], "—")
        self.assertEqual(rows[1][8], "失败")


class SessionStoreTests(unittest.TestCase):
    """内存会话表：创建、滑动过期、按用户失效与资料刷新。"""

    def setUp(self):
        self._saved = dict(web_sessions.SESSIONS)
        web_sessions.SESSIONS.clear()

    def tearDown(self):
        web_sessions.SESSIONS.clear()
        web_sessions.SESSIONS.update(self._saved)

    def test_create_and_resolve_session_slides_expiry(self):
        token = web_sessions.create_session("db", {"password": "x"}, {"id": 1, "username": "u"})
        session = web_sessions.resolve_session(token)
        self.assertIsNotNone(session)
        self.assertEqual(session["user"]["username"], "u")
        self.assertGreater(session["expires_at"], time.time())

        old_expiry = session["expires_at"]
        web_sessions.resolve_session(token)
        self.assertGreaterEqual(session["expires_at"], old_expiry)

        session["expires_at"] = time.time() - 5
        self.assertIsNone(web_sessions.resolve_session(token))
        self.assertNotIn(token, web_sessions.SESSIONS)

    def test_drop_user_sessions_keeps_current_token(self):
        t1 = web_sessions.create_session(None, {}, {"id": 7, "username": "a"})
        t2 = web_sessions.create_session(None, {}, {"id": 7, "username": "a"})
        t3 = web_sessions.create_session(None, {}, {"id": 8, "username": "b"})
        web_sessions.drop_user_sessions(7, keep_token=t1)
        self.assertIn(t1, web_sessions.SESSIONS)
        self.assertNotIn(t2, web_sessions.SESSIONS)
        self.assertIn(t3, web_sessions.SESSIONS)

        web_sessions.drop_user_sessions(8)
        self.assertNotIn(t3, web_sessions.SESSIONS)

    def test_refresh_user_sessions_updates_profile(self):
        token = web_sessions.create_session(None, {}, {"id": 9, "username": "c", "role": "teacher"})
        web_sessions.refresh_user_sessions(9, {"id": 9, "username": "c", "role": "teacher", "active": 1})
        self.assertEqual(web_sessions.SESSIONS[token]["user"]["active"], 1)


if __name__ == "__main__":
    unittest.main()
