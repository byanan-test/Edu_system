"""核心逻辑单元测试：不依赖真实 MySQL，可直接运行。"""

import csv
from datetime import datetime
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import web.web_app as web_app
from models.announcement import Announcement
from dao.announcement_dao import AnnouncementDAO
from dao.audit_dao import AuditDAO
from dao.course_teacher_dao import CourseTeacherDAO
from dao.enrollment_dao import EnrollmentDAO
from models.audit_log import AuditLog
from models.course import Course
from models.course_teacher import CourseTeacher
from csv_transfer import (
    build_audit_export_rows,
    build_enrollment_import_payload,
    build_transcript_export,
    format_datetime_text,
    sanitize_csv_cell,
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
        # 内联脚本与内联样式已移除，CSP 不再放行 unsafe-inline
        self.assertIn("script-src 'self'", csp)
        self.assertIn("style-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)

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
        token = web_sessions.create_session({"id": 1, "username": "u"})
        session = web_sessions.resolve_session(token)
        self.assertIsNotNone(session)
        self.assertEqual(session["user"]["username"], "u")
        self.assertGreater(session["expires_at"], time.time())
        # 会话只保存用户与过期时间，不再携带数据库管理器或 MySQL 连接配置
        self.assertEqual(set(session), {"user", "expires_at"})

        old_expiry = session["expires_at"]
        web_sessions.resolve_session(token)
        self.assertGreaterEqual(session["expires_at"], old_expiry)

        session["expires_at"] = time.time() - 5
        self.assertIsNone(web_sessions.resolve_session(token))
        self.assertNotIn(token, web_sessions.SESSIONS)

    def test_drop_user_sessions_keeps_current_token(self):
        t1 = web_sessions.create_session({"id": 7, "username": "a"})
        t2 = web_sessions.create_session({"id": 7, "username": "a"})
        t3 = web_sessions.create_session({"id": 8, "username": "b"})
        web_sessions.drop_user_sessions(7, keep_token=t1)
        self.assertIn(t1, web_sessions.SESSIONS)
        self.assertNotIn(t2, web_sessions.SESSIONS)
        self.assertIn(t3, web_sessions.SESSIONS)

        web_sessions.drop_user_sessions(8)
        self.assertNotIn(t3, web_sessions.SESSIONS)

    def test_refresh_user_sessions_updates_profile(self):
        token = web_sessions.create_session({"id": 9, "username": "c", "role": "teacher"})
        web_sessions.refresh_user_sessions(9, {"id": 9, "username": "c", "role": "teacher", "active": 1})
        self.assertEqual(web_sessions.SESSIONS[token]["user"]["active"], 1)


class CourseCapacityTests(unittest.TestCase):
    def test_build_model_capacity_default_and_validation(self):
        course = web_app.build_model(
            "courses",
            {
                "course_no": "CS-101",
                "course_name": "算法",
                "credit": "3",
                "class_hours": "48",
            },
        )
        self.assertEqual(course.capacity, 60)

        custom = web_app.build_model(
            "courses",
            {
                "course_no": "CS-102",
                "course_name": "数据结构",
                "credit": "3",
                "class_hours": "48",
                "capacity": "30",
            },
        )
        self.assertEqual(custom.capacity, 30)

        for bad in ("0", "1001", "abc"):
            with self.assertRaises(ValueError):
                web_app.build_model(
                    "courses",
                    {
                        "course_no": "CS-103",
                        "course_name": "测试",
                        "credit": "2",
                        "class_hours": "32",
                        "capacity": bad,
                    },
                )

    def test_course_dao_maps_capacity(self):
        from dao.course_dao import CourseDAO

        row = {
            "id": 1,
            "course_no": "CS-101",
            "course_name": "算法",
            "credit": 3,
            "class_hours": 48,
            "capacity": 25,
            "course_type": "必修",
            "major_id": None,
            "description": "无",
            "major_name": None,
            "major_code": None,
        }
        item = CourseDAO(FakeDB(total=1, rows=[row])).query(page_size=10)["items"][0]
        self.assertEqual(item.capacity, 25)

        legacy_row = dict(row)
        legacy_row.pop("capacity")
        legacy = CourseDAO(FakeDB(total=1, rows=[legacy_row])).query(page_size=10)["items"][0]
        self.assertEqual(legacy.capacity, 60)

    def test_capacity_export_and_import(self):
        headers, rows = web_app.build_export_rows(
            "courses",
            [
                Course(
                    cid=1,
                    course_no="CS-1",
                    course_name="算法",
                    credit=3,
                    class_hours=48,
                    capacity=40,
                )
            ],
        )
        self.assertEqual(headers[-1], "capacity")
        self.assertEqual(rows[0][-1], 40)

        payload = web_app.build_course_import_payload(
            {
                "course_no": "C1",
                "course_name": "课程",
                "credit": "2",
                "class_hours": "32",
            },
            {},
        )
        self.assertEqual(payload["capacity"], "60")

        payload_with_capacity = web_app.build_course_import_payload(
            {
                "course_no": "C2",
                "course_name": "课程",
                "credit": "2",
                "class_hours": "32",
                "capacity": "20",
            },
            {},
        )
        self.assertEqual(payload_with_capacity["capacity"], "20")

    def test_validate_course_capacity(self):
        from web.validators import validate_course_capacity

        course_row = {
            "id": 1,
            "course_no": "CS-101",
            "course_name": "算法",
            "credit": 3,
            "class_hours": 48,
            "capacity": 2,
            "course_type": "必修",
            "major_id": None,
            "description": "无",
            "major_name": None,
            "major_code": None,
        }
        full_db = FakeDB(total=2, rows=[course_row])
        with self.assertRaises(ValueError) as context:
            validate_course_capacity(full_db, 1, "2026-2027-1")
        self.assertIn("课程容量已满（已选 2/2 人）", str(context.exception))

        available_db = FakeDB(total=1, rows=[course_row])
        validate_course_capacity(available_db, 1, "2026-2027-1")


class AnnouncementClassTargetTests(unittest.TestCase):
    def test_build_announcement_with_target_class(self):
        item = web_app.build_announcement(
            {
                "title": "班级通知",
                "content": "请准时参加班会",
                "target_class_id": "5",
            },
            {"id": 2, "username": "teacher01", "display_name": "王老师"},
        )
        self.assertEqual(item.target_class_id, 5)
        data = web_app.announcement_to_dict(item)
        self.assertEqual(data["target_class_id"], 5)

        default_item = web_app.build_announcement({"title": "全体通知", "content": "正文"})
        self.assertIsNone(default_item.target_class_id)

        existing = Announcement(
            aid=8,
            title="旧通知",
            content="旧内容",
            target_role="student",
            target_class_id=7,
            class_name="计算机 1 班",
            publisher_id=2,
            publisher_name="王老师",
        )
        updated = web_app.build_announcement(
            {"title": "新通知", "content": "新内容"},
            {"id": 2, "username": "teacher01"},
            existing=existing,
        )
        self.assertEqual(updated.target_class_id, 7)
        self.assertEqual(updated.publisher_id, 2)

        cleared = web_app.build_announcement(
            {"title": "新通知", "content": "新内容", "target_class_id": ""},
            {"id": 1, "username": "admin"},
            existing=existing,
        )
        self.assertIsNone(cleared.target_class_id)

    def test_announcement_dao_maps_class_name(self):
        row = {
            "id": 3,
            "title": "选课通知",
            "content": "请按时选课",
            "target_role": "student",
            "target_class_id": 4,
            "class_name": "软件 1 班",
            "pinned": 0,
            "publisher_id": 2,
            "publisher_name": "王老师",
            "created_at": None,
            "updated_at": None,
        }
        item = AnnouncementDAO(FakeDB(total=1, rows=[row])).query(page_size=10)["items"][0]
        self.assertEqual(item.target_class_id, 4)
        self.assertEqual(item.class_name, "软件 1 班")

    def test_visibility_conditions_by_role(self):
        from web.handlers.announcements import AnnouncementsMixin

        class DummyCtx:
            def __init__(self, role, user=None, teacher_class_ids=None):
                self.role = role
                self.user = user or {}
                self.teacher_class_ids = teacher_class_ids
                self.db = None

        mixin = AnnouncementsMixin()
        self.assertIsNone(mixin._announcement_visibility_conditions(DummyCtx("admin")))

        student_conditions = mixin._announcement_visibility_conditions(DummyCtx("student", {"student_id": None}))
        self.assertIn("a.target_class_id IS NULL", student_conditions[0][0])
        self.assertEqual(student_conditions[0][1], [])

        teacher_conditions = mixin._announcement_visibility_conditions(DummyCtx("teacher", {"id": 9}, [1, 2]))
        self.assertIn("a.target_class_id IN (%s, %s)", teacher_conditions[0][0])
        # 面向学生但定向到授权班级的公告同样对授权教师可见；最后一个是发布人条件
        self.assertIn("a.target_role = 'student'", teacher_conditions[0][0])
        self.assertEqual(teacher_conditions[0][1], [1, 2, 1, 2, 9])

        unbound_conditions = mixin._announcement_visibility_conditions(DummyCtx("teacher", {"id": 9}, []))
        self.assertEqual(unbound_conditions[0][1], [9])

    def test_teacher_announcement_scope(self):
        from web.handlers.announcements import AnnouncementsMixin

        class DummyAnnouncements(AnnouncementsMixin):
            def __init__(self):
                self.responses = []

            def send_json(self, status, payload):
                self.responses.append((status, payload))

        class DummyCtx:
            def __init__(self, role, user, teacher_class_ids):
                self.role = role
                self.user = user
                self.teacher_class_ids = teacher_class_ids
                self.db = None

        handler = DummyAnnouncements()
        ctx = DummyCtx("teacher", {"id": 2}, [5])

        with self.assertRaises(ValueError):
            handler._apply_announcement_scope(ctx, {"target_class_id": None})

        data = {"target_class_id": "8", "target_role": "all"}
        self.assertFalse(handler._apply_announcement_scope(ctx, data))
        self.assertEqual(handler.responses[-1][0], 403)

        allowed = {"target_class_id": "5", "target_role": "all"}
        self.assertTrue(handler._apply_announcement_scope(ctx, allowed))
        self.assertEqual(allowed["target_class_id"], 5)
        self.assertEqual(allowed["target_role"], "student")

        other_teacher = Announcement(aid=1, title="t", content="c", publisher_id=99)
        self.assertFalse(handler._apply_announcement_scope(ctx, {"target_class_id": "5"}, existing=other_teacher))
        self.assertEqual(handler.responses[-1][0], 403)


class AuditDateAndCleanupTests(unittest.TestCase):
    def test_build_audit_date_conditions(self):
        from web.handlers.transfer import build_audit_date_conditions

        self.assertEqual(build_audit_date_conditions({}), [])
        self.assertEqual(
            build_audit_date_conditions({"start_date": ["2026-01-01"]}),
            [("l.created_at >= %s", ["2026-01-01 00:00:00"])],
        )
        conditions = build_audit_date_conditions({"start_date": ["2026-01-01"], "end_date": ["2026-01-31"]})
        self.assertEqual(
            conditions,
            [
                ("l.created_at >= %s", ["2026-01-01 00:00:00"]),
                ("l.created_at <= %s", ["2026-01-31 23:59:59"]),
            ],
        )
        with self.assertRaises(ValueError):
            build_audit_date_conditions({"start_date": ["2026/01/01"]})
        with self.assertRaises(ValueError):
            build_audit_date_conditions({"end_date": ["bad"]})
        with self.assertRaises(ValueError):
            build_audit_date_conditions({"start_date": ["2026-02-01"], "end_date": ["2026-01-01"]})

    def test_audit_dao_delete_before(self):
        db = FakeDB()
        deleted = AuditDAO(db).delete_before(30)
        self.assertEqual(deleted, 0)
        sql, params = db.connection.executed[-1]
        self.assertIn("DELETE FROM audit_logs", sql)
        self.assertIn("DATE_SUB(NOW(), INTERVAL %s DAY)", sql)
        self.assertEqual(params, (30,))


class CsvInjectionTests(unittest.TestCase):
    """导出 CSV 的公式注入防护。"""

    def test_sanitize_csv_cell(self):
        for dangerous in ("=SUM(A1:A2)", "+1+1", "-2+3", "@SUM(A1)", "\t=1", "\r=1"):
            self.assertEqual(sanitize_csv_cell(dangerous), "'" + dangerous)
        self.assertEqual(sanitize_csv_cell("张三"), "张三")
        self.assertEqual(sanitize_csv_cell(""), "")
        self.assertEqual(sanitize_csv_cell(88.5), 88.5)
        self.assertIsNone(sanitize_csv_cell(None))

    def test_send_csv_escapes_formula_cells(self):
        from web.handlers.base import BaseHandler

        class DummyHandler(BaseHandler):
            def __init__(self):
                self.wfile = io.BytesIO()
                self._body_read = True
                self.status = None
                self.sent_headers = []

            def send_response(self, code):
                self.status = code

            def send_header(self, key, value):
                self.sent_headers.append((key, value))

            def end_headers(self):
                pass

        handler = DummyHandler()
        handler.send_csv("demo.csv", ["name", "score"], [['=HYPERLINK("http://evil")', 90], ["正常", 85]])

        self.assertEqual(handler.status, 200)
        body = handler.wfile.getvalue().decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(body)))
        self.assertEqual(rows[0], ["name", "score"])
        self.assertEqual(rows[1], ['\'=HYPERLINK("http://evil")', "90"])
        self.assertEqual(rows[2], ["正常", "85"])


class EnrollmentImportTests(unittest.TestCase):
    """选课成绩 CSV 导入：参数转换与预校验。"""

    def test_build_enrollment_import_payload(self):
        payload = build_enrollment_import_payload(
            {
                "student_no": "S001",
                "course_no": "CS-1",
                "semester": "2026-2027-1",
                "usual_score": "80",
                "exam_score": "90",
                "status": "",
            },
            {"S001": 11},
            {"CS-1": 22},
        )
        self.assertEqual(
            payload,
            {
                "student_id": 11,
                "course_id": 22,
                "semester": "2026-2027-1",
                "usual_score": "80",
                "exam_score": "90",
                "status": "已选课",
            },
        )

        with self.assertRaises(ValueError):
            build_enrollment_import_payload({"course_no": "CS-1"}, {"S001": 11}, {"CS-1": 22})
        with self.assertRaises(ValueError):
            build_enrollment_import_payload({"student_no": "S404", "course_no": "CS-1"}, {}, {"CS-1": 22})
        with self.assertRaises(ValueError):
            build_enrollment_import_payload({"student_no": "S001", "course_no": "C404"}, {"S001": 11}, {})

    def test_import_enrollment_dry_run_preview(self):
        from types import SimpleNamespace
        from unittest import mock

        from web.constants import RESOURCE_DAO
        from web.handlers import transfer as transfer_module
        from web.handlers.transfer import TransferMixin

        csv_text = "\n".join(
            [
                "学号,课程编号,学期,平时成绩,考试成绩",
                "S001,C1,2026-2027-1,80,90",
                "S001,C1,2026-2027-1,70,70",
                "S002,C1,2026-2027-1,,70",
                "S003,C1,2026-2027-1,,",
                "S999,C1,2026-2027-1,,",
            ]
        )
        students = [SimpleNamespace(student_no="S001", sid=1), SimpleNamespace(student_no="S002", sid=2)]
        students.append(SimpleNamespace(student_no="S003", sid=3))
        courses = [SimpleNamespace(course_no="C1", cid=22)]
        added = []
        capacity_calls = []

        class FakeStudentDAO:
            def __init__(self, db):
                pass

            def get_all(self):
                return students

        class FakeCourseDAO:
            def __init__(self, db):
                pass

            def get_all(self):
                return courses

        class FakeEnrollmentDAO:
            def __init__(self, db):
                pass

            def get_all(self):
                return []

            def add(self, model):
                added.append(model)

        def fake_validate_enrollment(db, student_id, course_id):
            return None

        def fake_capacity(db, course_id, semester, exclude_id=None, pending=0):
            capacity_calls.append(pending)
            if pending + 1 > 2:
                raise ValueError("课程容量已满（已选 2/2 人），无法继续选课。")

        class DummyHandler(TransferMixin):
            def __init__(self):
                self.payload = {"csv_text": csv_text, "dry_run": True}

            def read_json(self):
                return self.payload

            def audit(self, *args, **kwargs):
                pass

        ctx = SimpleNamespace(db=object())
        handler = DummyHandler()
        with (
            mock.patch.object(transfer_module, "StudentDAO", FakeStudentDAO),
            mock.patch.object(transfer_module, "CourseDAO", FakeCourseDAO),
            mock.patch.object(transfer_module, "EnrollmentDAO", FakeEnrollmentDAO),
            mock.patch.object(transfer_module, "validate_enrollment_course", fake_validate_enrollment),
            mock.patch.object(transfer_module, "validate_course_capacity", fake_capacity),
            mock.patch.dict(RESOURCE_DAO, {"enrollments": FakeEnrollmentDAO}),
        ):
            result = handler._import_csv(ctx, "enrollments")

        self.assertTrue(result["dry_run"])
        self.assertEqual(result["success_count"], 2)
        self.assertEqual(result["error_count"], 3)
        self.assertEqual(added, [])
        self.assertEqual(capacity_calls, [0, 1, 2])

        messages = [item["error"] for item in result["errors"]]
        self.assertTrue(any("数据重复" in message for message in messages))
        self.assertTrue(any("课程容量已满" in message for message in messages))
        self.assertTrue(any("学号不存在：S999" in message for message in messages))

        preview = {item["row"]: item for item in result["preview"]}
        self.assertTrue(preview[2]["ok"])
        self.assertFalse(preview[3]["ok"])
        self.assertTrue(preview[4]["ok"])
        self.assertFalse(preview[5]["ok"])
        self.assertFalse(preview[6]["ok"])


class SelfDropTests(unittest.TestCase):
    """学生自助退课：标记为已退课并保留记录。"""

    def test_drop_marks_status_instead_of_deleting(self):
        from types import SimpleNamespace
        from unittest import mock

        from web.handlers import student as student_module
        from web.handlers.student import StudentPortalMixin

        existing = Enrollment(
            eid=3,
            student_id=5,
            course_id=7,
            semester="2026-2027-1",
            status="已选课",
            course_name="算法设计",
        )

        class FakeEnrollmentDAO:
            def __init__(self, db):
                self.updated = []

            def get_by_id(self, eid):
                return existing

            def update(self, item):
                self.updated.append(item)
                return 1

            def delete_by_id(self, eid):
                raise AssertionError("退课不应物理删除选课记录")

        class FakeSettingsDAO:
            def __init__(self, db):
                pass

            def get_window_settings(self):
                return {
                    "enrollment_open": "1",
                    "enrollment_start": "",
                    "enrollment_end": "",
                    "enrollment_semester": "2026-2027-1",
                }

        class DummyHandler(StudentPortalMixin):
            def __init__(self):
                self.responses = []
                self.audits = []

            def send_json(self, status, payload):
                self.responses.append((status, payload))

            def audit(self, *args, **kwargs):
                self.audits.append(args)

        handler = DummyHandler()
        ctx = SimpleNamespace(db=None, user={"id": 9, "student_id": 5})
        with (
            mock.patch.object(student_module, "SettingsDAO", FakeSettingsDAO),
            mock.patch.object(student_module, "EnrollmentDAO", FakeEnrollmentDAO),
        ):
            handler.api_my_enrollment_drop(ctx, "3")

        self.assertEqual(existing.status, "已退课")
        self.assertEqual(handler.responses[-1][0], 200)
        self.assertEqual(handler.responses[-1][1]["rows"], 1)
        self.assertEqual(handler.audits[-1][2], "update")
        self.assertIn("学生自助退课", handler.audits[-1][5])


class UserEditSessionTests(unittest.TestCase):
    """管理员在用户编辑中修改密码后，该账号的其他会话应失效。"""

    def setUp(self):
        self._saved = dict(web_sessions.SESSIONS)
        web_sessions.SESSIONS.clear()

    def tearDown(self):
        web_sessions.SESSIONS.clear()
        web_sessions.SESSIONS.update(self._saved)

    def test_edit_with_password_drops_other_sessions(self):
        from types import SimpleNamespace
        from unittest import mock

        from web.handlers import users as users_module
        from web.handlers.users import UsersMixin

        victim_session_1 = web_sessions.create_session({"id": 5, "username": "t1", "role": "teacher"})
        victim_session_2 = web_sessions.create_session({"id": 5, "username": "t1", "role": "teacher"})
        admin_token = web_sessions.create_session({"id": 1, "username": "admin", "role": "admin"})

        def make_user(password_hash):
            return SimpleNamespace(
                uid=5,
                username="t1",
                display_name="张老师",
                role="teacher",
                role_label="教师",
                status="active",
                status_label="启用",
                password_hash=password_hash,
                student_id=None,
                student_name=None,
                student_no=None,
                teacher_id=None,
                teacher_name=None,
                teacher_no=None,
                last_login_at=None,
            )

        existing = make_user("old-hash")
        updated = make_user("new-hash")
        self.assertNotEqual(existing.password_hash, updated.password_hash)

        class FakeUserDAO:
            def __init__(self, db):
                pass

            def get_by_id(self, uid):
                return updated

            def get_by_username(self, username):
                return None

            def update(self, user):
                return 1

        class DummyHandler(UsersMixin):
            def __init__(self):
                self.payload = {
                    "username": "t1",
                    "display_name": "张老师",
                    "role": "teacher",
                    "status": "active",
                    "password": "newpass123",
                }
                self.responses = []

            def read_json(self):
                return self.payload

            def send_json(self, status, payload):
                self.responses.append((status, payload))

            def audit(self, *args, **kwargs):
                pass

            def build_user(self, data, existing=None, db=None):
                return updated

        handler = DummyHandler()
        ctx = SimpleNamespace(
            db=FakeDB(),
            user={"id": 1, "username": "admin", "role": "admin"},
            token=admin_token,
            parts=("api", "users", "5"),
            query={},
            method="PUT",
        )
        with mock.patch.object(users_module, "UserDAO", FakeUserDAO):
            handler.api_users(ctx)

        self.assertEqual(handler.responses[-1][0], 200)
        self.assertNotIn(victim_session_1, web_sessions.SESSIONS)
        self.assertNotIn(victim_session_2, web_sessions.SESSIONS)
        self.assertIn(admin_token, web_sessions.SESSIONS)
        self.assertIsNotNone(existing)


class ConcurrentSessionTests(unittest.TestCase):
    """多线程并发读写会话表不应抛异常或丢失会话。"""

    def setUp(self):
        self._saved = dict(web_sessions.SESSIONS)
        web_sessions.SESSIONS.clear()

    def tearDown(self):
        web_sessions.SESSIONS.clear()
        web_sessions.SESSIONS.update(self._saved)

    def test_concurrent_create_resolve_and_cleanup(self):
        import threading

        errors = []
        tokens = []
        tokens_lock = threading.Lock()

        def worker(index):
            try:
                for round_index in range(30):
                    token = web_sessions.create_session({"id": index, "username": f"u{index}", "role": "teacher"})
                    with tokens_lock:
                        tokens.append(token)
                    resolved = web_sessions.resolve_session(token)
                    if resolved is None:
                        errors.append(f"会话 {token} 在第 {round_index} 轮意外失效")
                    web_sessions.cleanup_sessions()
                    web_sessions.drop_user_sessions(index, keep_token=token)
            except Exception as exc:  # pragma: no cover - 失败时用于定位并发问题
                errors.append(repr(exc))

        threads = [threading.Thread(target=worker, args=(index,)) for index in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(errors, [])
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertGreaterEqual(len(tokens), 6 * 30)


class LoginSeparationTests(unittest.TestCase):
    """登录只校验应用账号：MySQL 凭据不进入登录请求、会话与请求上下文。"""

    def setUp(self):
        from web.handlers import auth as auth_module
        from web.web_security import login_rate_key

        self._saved = dict(web_sessions.SESSIONS)
        web_sessions.SESSIONS.clear()
        self.auth_module = auth_module
        self.rate_key = login_rate_key("127.0.0.1", "admin")
        auth_module.LOGIN_LIMITER.reset(self.rate_key)
        self.addCleanup(self._restore_sessions)
        self.addCleanup(auth_module.LOGIN_LIMITER.reset, self.rate_key)

    def _restore_sessions(self):
        web_sessions.SESSIONS.clear()
        web_sessions.SESSIONS.update(self._saved)

    def _make_user(self):
        from types import SimpleNamespace

        from password_utils import hash_password

        return SimpleNamespace(
            uid=1,
            username="admin",
            password_hash=hash_password("secret-123"),
            display_name="系统管理员",
            role="admin",
            role_label="管理员",
            status="active",
            status_label="启用",
            last_login_at=None,
            student_id=None,
            student_name=None,
            student_no=None,
            teacher_id=None,
            teacher_name=None,
            teacher_no=None,
        )

    def test_login_uses_shared_database_and_keeps_session_clean(self):
        from unittest import mock

        from web.handlers.auth import AuthMixin

        shared_db = mock.MagicMock()
        shared_db.list_tables.return_value = ["users", "students"]
        fake_user = self._make_user()

        class FakeUserDAO:
            def __init__(self, db):
                self.db = db

            def get_by_username(self, username):
                return fake_user if username == "admin" else None

            def record_login(self, uid):
                pass

        class DummyHandler(AuthMixin):
            database = shared_db

            def __init__(self, payload):
                self.payload = payload
                self.client_address = ("127.0.0.1", 12345)
                self.responses = []
                self.audits = []

            def read_json(self):
                return self.payload

            def send_json(self, status, payload):
                self.responses.append((status, payload))

            def audit(self, *args, **kwargs):
                self.audits.append(args)

        with mock.patch.object(self.auth_module, "UserDAO", FakeUserDAO):
            handler = DummyHandler({"username": "admin", "password": "secret-123"})
            handler.api_login(None)

        status, payload = handler.responses[-1]
        self.assertEqual(status, 200)
        self.assertEqual(payload["database"], self.auth_module.DB_NAME)
        self.assertEqual(payload["tables"], ["users", "students"])
        self.assertEqual(handler.audits[0][0], shared_db)

        session = web_sessions.SESSIONS[payload["token"]]
        self.assertEqual(set(session), {"user", "expires_at"})
        self.assertEqual(session["user"]["username"], "admin")
        self.assertNotIn("password", session["user"])

        # 请求里额外带上 db_password 也会被忽略，仍然只校验应用账号密码
        with mock.patch.object(self.auth_module, "UserDAO", FakeUserDAO):
            bad = DummyHandler({"username": "admin", "password": "wrong", "db_password": "x"})
            with self.assertRaises(ValueError) as raised:
                bad.api_login(None)
        self.assertIn("登录账号或密码错误", str(raised.exception))

    def test_login_returns_503_when_server_database_missing(self):
        from unittest import mock

        from web.handlers.auth import AuthMixin

        class DummyHandler(AuthMixin):
            database = None
            client_address = ("127.0.0.1", 12345)

            def __init__(self):
                self.responses = []

            def read_json(self):
                return {"username": "admin", "password": "secret-123"}

            def send_json(self, status, payload):
                self.responses.append((status, payload))

            def audit(self, *args, **kwargs):
                pass

        handler = DummyHandler()
        with mock.patch("web.handlers.auth.resolve_database", return_value=None):
            handler.api_login(None)
        status, payload = handler.responses[-1]
        self.assertEqual(status, 503)
        self.assertIn("数据库尚未就绪", payload["error"])


class DatabaseConfigTests(unittest.TestCase):
    """服务端数据库配置：环境变量优先于 db_secret.json，异常文件安全回退。"""

    def _write_secret(self, payload):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "db_secret.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return str(path)

    def test_loads_secret_file_and_env_overrides(self):
        from db_config import load_db_config, load_db_name

        secret = self._write_secret({"user": "cms_app", "password": "file-pwd", "port": 3307, "database": "cms_file"})
        config = load_db_config(env={}, secret_file=secret)
        self.assertEqual(config["user"], "cms_app")
        self.assertEqual(config["password"], "file-pwd")
        self.assertEqual(config["port"], 3307)
        self.assertEqual(config["host"], "localhost")
        self.assertEqual(load_db_name(env={}, secret_file=secret), "cms_file")

        env = {
            "MYSQL_USER": "root",
            "MYSQL_PASSWORD": "env-pwd",
            "MYSQL_PORT": "3308",
            "MYSQL_HOST": "127.0.0.1",
            "MYSQL_DATABASE": "cms_env",
        }
        config = load_db_config(env=env, secret_file=secret)
        self.assertEqual(config["user"], "root")
        self.assertEqual(config["password"], "env-pwd")
        self.assertEqual(config["port"], 3308)
        self.assertEqual(config["host"], "127.0.0.1")
        self.assertEqual(load_db_name(env=env, secret_file=secret), "cms_env")

    def test_missing_or_invalid_secret_file_falls_back_to_defaults(self):
        from db_config import DEFAULT_CONFIG, DEFAULT_DB_NAME, load_db_config, load_db_name

        missing = os.path.join(tempfile.gettempdir(), "cms-not-exists-secret.json")
        self.assertEqual(load_db_config(env={}, secret_file=missing), DEFAULT_CONFIG)
        self.assertEqual(load_db_name(env={}, secret_file=missing), DEFAULT_DB_NAME)

        broken = self._write_secret(["not", "an", "object"])
        self.assertEqual(load_db_config(env={}, secret_file=broken), DEFAULT_CONFIG)

        # 非法端口回退到默认值
        bad_port = self._write_secret({"port": "abc"})
        self.assertEqual(load_db_config(env={}, secret_file=bad_port)["port"], 3306)


class AppDatabaseRuntimeTests(unittest.TestCase):
    """服务端共享数据库实例：启动时按配置建立，请求上下文优先取处理器注入的实例。"""

    def test_open_database_prompts_only_when_password_missing(self):
        from web import app_db

        captured = {}

        class FakeManager:
            def __init__(self, config, db_name):
                captured["config"] = config
                captured["db_name"] = db_name

            def init_database(self):
                captured["initialized"] = True

        original_manager = app_db.DatabaseManager
        original_database = app_db.get_database()
        app_db.DatabaseManager = FakeManager
        self.addCleanup(setattr, app_db, "DatabaseManager", original_manager)
        self.addCleanup(app_db.set_database, original_database)

        prompts = []

        def prompt(user):
            prompts.append(user)
            return "prompted-pwd"

        db = app_db.open_database(
            config={"host": "127.0.0.1", "user": "cms_app", "password": ""},
            db_name="cms_test",
            password_prompt=prompt,
        )
        self.assertIsInstance(db, FakeManager)
        self.assertIs(app_db.get_database(), db)
        self.assertEqual(prompts, ["cms_app"])
        self.assertEqual(captured["config"]["password"], "prompted-pwd")
        self.assertEqual(captured["db_name"], "cms_test")
        self.assertTrue(captured["initialized"])

        # 配置里已有密码时不再提示输入
        def fail_prompt(user):  # pragma: no cover - 不应被调用
            raise AssertionError("已配置密码时不应提示输入")

        app_db.open_database(
            config={"host": "127.0.0.1", "user": "cms_app", "password": "from-file"},
            db_name="cms_test",
            password_prompt=fail_prompt,
        )
        self.assertEqual(captured["config"]["password"], "from-file")

    def test_resolve_database_prefers_handler_instance(self):
        from web import app_db

        handler = type("Handler", (), {"database": "handler-db"})()
        previous = app_db.get_database()
        app_db.set_database("process-db")
        self.addCleanup(app_db.set_database, previous)
        self.assertEqual(app_db.resolve_database(handler), "handler-db")
        self.assertEqual(app_db.resolve_database(object()), "process-db")


class RowsFakeDB:
    """按 SQL 类型返回固定行的轻量数据库替身，兼容含子查询 COUNT(*) 的 DAO。"""

    class _Cursor:
        def __init__(self, connection):
            self.connection = connection
            self.result = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=None):
            self.connection.executed.append((sql, params))
            if sql.startswith("SELECT COUNT(*) AS total FROM ("):
                self.result = [{"total": self.connection.total}]
            else:
                self.result = list(self.connection.rows)
            return len(self.result)

        def fetchone(self):
            return self.result[0] if self.result else None

        def fetchall(self):
            return list(self.result)

    class _Connection:
        def __init__(self, total, rows):
            self.total = total
            self.rows = rows or []
            self.executed = []

        def cursor(self):
            return RowsFakeDB._Cursor(self)

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    def __init__(self, total=0, rows=None):
        self.connection = self._Connection(total, rows or [])

    def connect_database(self):
        return self.connection


class CourseTeacherTests(unittest.TestCase):
    """教师任课关系：默认数据生成、DAO 查询与模型映射。"""

    def test_default_course_teacher_pairs_round_robin(self):
        from database import build_default_course_teacher_pairs

        self.assertEqual(build_default_course_teacher_pairs([], [1, 2]), [])
        self.assertEqual(build_default_course_teacher_pairs([7], []), [])
        self.assertEqual(
            build_default_course_teacher_pairs([7, 8], [1, 2, 3]),
            [(1, 7), (2, 8), (3, 7)],
        )

    def test_course_teacher_dao_maps_rows_and_filters(self):
        row = {
            "id": 3,
            "course_id": 11,
            "teacher_id": 7,
            "semester": "2026-2027-1",
            "course_no": "CS-001",
            "course_name": "算法设计",
            "credit": 3.0,
            "class_hours": 48,
            "capacity": 60,
            "course_type": "必修",
            "teacher_no": "T007",
            "teacher_name": "张老师",
            "department": "计算机学院",
            "title": "讲师",
            "enrolled_count": 5,
        }
        db = RowsFakeDB(total=1, rows=[row])
        result = CourseTeacherDAO(db).query(
            filters={"course_id": "11", "teacher_id": "7", "semester": "2026-2027-1"},
            page_size=10,
        )
        item = result["items"][0]
        self.assertEqual(item.id, 3)
        self.assertEqual(item.course_name, "算法设计")
        self.assertEqual(item.teacher_name, "张老师")
        self.assertEqual(item.enrolled_count, 5)
        self.assertEqual(web_app.serialize(item)["id"], 3)

        count_sql, count_params = db.connection.executed[0]
        self.assertIn("ct.course_id = %s", count_sql)
        self.assertIn("ct.teacher_id = %s", count_sql)
        self.assertIn("ct.semester = %s", count_sql)
        self.assertEqual(count_params, ("11", "7", "2026-2027-1"))

    def test_list_by_teacher_and_is_teaching(self):
        row = {
            "id": 3,
            "course_id": 11,
            "teacher_id": 7,
            "semester": "2026-2027-1",
            "course_name": "算法设计",
            "teacher_name": "张老师",
        }
        db = RowsFakeDB(rows=[row])
        items = CourseTeacherDAO(db).list_by_teacher(7, "2026-2027-1")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].course_id, 11)
        sql, params = db.connection.executed[-1]
        self.assertIn("WHERE ct.teacher_id = %s", sql)
        self.assertIn("AND ct.semester = %s", sql)
        self.assertEqual(params, (7, "2026-2027-1"))

        self.assertTrue(CourseTeacherDAO(RowsFakeDB(rows=[{"hit": 1}])).is_teaching(7, 11, "2026-2027-1"))
        self.assertFalse(CourseTeacherDAO(RowsFakeDB(rows=[])).is_teaching(7, 11, "2026-2027-1"))

    def test_add_and_delete_course_teacher_sql(self):
        class FakeCursor:
            lastrowid = 21

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params=None):
                self.sql, self.params = sql, params
                return 1

        class FakeConnection:
            def __init__(self):
                self.cursor_obj = FakeCursor()
                self.committed = False

            def cursor(self):
                return self.cursor_obj

            def commit(self):
                self.committed = True

            def rollback(self):
                pass

            def close(self):
                pass

        class FakeManager:
            def __init__(self):
                self.connection = FakeConnection()

            def connect_database(self):
                return self.connection

        manager = FakeManager()
        dao = CourseTeacherDAO(manager)
        assignment = CourseTeacher(course_id=11, teacher_id=7, semester="2026-2027-1")
        self.assertEqual(dao.add(assignment), 21)
        self.assertEqual(assignment.id, 21)
        self.assertIn("INSERT INTO course_teachers", manager.connection.cursor_obj.sql)
        self.assertEqual(manager.connection.cursor_obj.params, (11, 7, "2026-2027-1"))
        self.assertTrue(manager.connection.committed)

        self.assertEqual(dao.delete_by_id(21), 1)
        self.assertIn("DELETE FROM course_teachers WHERE id = %s", manager.connection.cursor_obj.sql)


class EnrollmentScoreLockTests(unittest.TestCase):
    """成绩锁定字段映射、更新与教师成绩计算。"""

    def test_enrollment_dao_maps_score_locked(self):
        row = {
            "id": 5,
            "student_id": 1,
            "course_id": 2,
            "semester": "2026-2027-1",
            "usual_score": 80,
            "exam_score": 90,
            "final_score": 87,
            "status": "已完成",
            "score_locked": 1,
            "student_name": "张三",
            "student_no": "S001",
            "course_name": "算法设计",
            "course_no": "CS-001",
        }
        item = EnrollmentDAO(FakeDB(total=1, rows=[row])).query(page_size=10)["items"][0]
        self.assertEqual(item.score_locked, 1)
        self.assertIn("e.score_locked", EnrollmentDAO.SELECT_SQL)

        legacy_row = dict(row)
        legacy_row.pop("score_locked")
        legacy_item = EnrollmentDAO(FakeDB(total=1, rows=[legacy_row])).query(page_size=10)["items"][0]
        self.assertEqual(legacy_item.score_locked, 0)

    def test_set_score_locked_sql(self):
        db = FakeDB()
        EnrollmentDAO(db).set_score_locked(5, True)
        sql, params = db.connection.executed[-1]
        self.assertIn("UPDATE enrollments SET score_locked = %s", sql)
        self.assertEqual(params, (1, 5))

        EnrollmentDAO(db).set_score_locked(5, False)
        self.assertEqual(db.connection.executed[-1][1], (0, 5))

    def test_apply_teacher_scores_calculates_and_resolves_status(self):
        from web.validators import apply_teacher_scores

        enrollment = Enrollment(student_id=1, course_id=2, semester="2026-2027-1", status="已选课")
        apply_teacher_scores(enrollment, {"usual_score": "80", "exam_score": "90"})
        self.assertEqual(enrollment.usual_score, 80.0)
        self.assertEqual(enrollment.exam_score, 90.0)
        self.assertEqual(enrollment.final_score, 87.0)
        self.assertEqual(enrollment.status, "已完成")

        apply_teacher_scores(enrollment, {"usual_score": "50", "exam_score": "50"})
        self.assertEqual(enrollment.final_score, 50.0)
        self.assertEqual(enrollment.status, "不及格")

        apply_teacher_scores(enrollment, {"usual_score": "", "exam_score": ""})
        self.assertIsNone(enrollment.final_score)
        self.assertEqual(enrollment.status, "已选课")

        with self.assertRaises(ValueError):
            apply_teacher_scores(enrollment, {"usual_score": "101", "exam_score": "80"})

        dropped = Enrollment(student_id=1, course_id=2, semester="2026-2027-1", status="已退课")
        with self.assertRaises(ValueError) as captured:
            apply_teacher_scores(dropped, {"usual_score": "80", "exam_score": "90"})
        self.assertIn("已退课", str(captured.exception))

    def test_parse_semester(self):
        from web.web_helpers import parse_semester

        self.assertEqual(parse_semester(" 2026-2027-1 "), "2026-2027-1")
        for bad in ("", None, "2026/2027-1", "2026-2027-3"):
            with self.assertRaises(ValueError):
                parse_semester(bad)


class TeachingHandlerTests(unittest.TestCase):
    """教师任课与成绩录入接口：权限校验、越权 403、成绩计算与锁定提示。"""

    def _make_handler(self, payload=None):
        from web.handlers.teaching import TeachingMixin

        class DummyHandler(TeachingMixin):
            def __init__(self):
                self.responses = []
                self.audits = []
                self.payload = payload or {}

            def send_json(self, status, body):
                self.responses.append((status, body))

            def read_json(self):
                return dict(self.payload)

            def audit(self, *args, **kwargs):
                self.audits.append(args)

        return DummyHandler()

    def _make_ctx(self, role="teacher", teacher_id=7, class_ids=(10,), query=None, parts=(), method="GET"):
        from types import SimpleNamespace

        user = {"id": 2, "role": role}
        if teacher_id is not None:
            user["teacher_id"] = teacher_id
        return SimpleNamespace(
            method=method,
            db=None,
            user=user,
            role=role,
            teacher_class_ids=list(class_ids),
            query=query or {},
            parts=parts,
        )

    def test_teaching_courses_requires_bound_teacher_and_filters_semester(self):
        from unittest import mock

        from web.handlers import teaching as teaching_module

        handler = self._make_handler()
        unbound_ctx = self._make_ctx(teacher_id=None)
        handler.api_my_teaching_courses(unbound_ctx)
        self.assertEqual(handler.responses[-1][0], 403)
        self.assertIn("未绑定教师档案", handler.responses[-1][1]["error"])

        calls = []

        class FakeCourseTeacherDAO:
            def __init__(self, db):
                pass

            def list_by_teacher(self, teacher_id, semester=None):
                calls.append((teacher_id, semester))
                return [
                    CourseTeacher(
                        ctid=3,
                        course_id=11,
                        teacher_id=teacher_id,
                        semester="2026-2027-1",
                        course_name="算法设计",
                    )
                ]

        ctx = self._make_ctx(query={"semester": ["2026-2027-1"]})
        with mock.patch.object(teaching_module, "CourseTeacherDAO", FakeCourseTeacherDAO):
            handler.api_my_teaching_courses(ctx)
        self.assertEqual(calls, [(7, "2026-2027-1")])
        self.assertEqual(handler.responses[-1][0], 200)
        self.assertEqual(handler.responses[-1][1]["items"][0]["course_name"], "算法设计")

        with self.assertRaises(ValueError):
            handler.api_my_teaching_courses(self._make_ctx(query={"semester": ["bad"]}))

    def test_teaching_enrollments_requires_class_scope_and_builds_conditions(self):
        from unittest import mock

        from web.handlers import teaching as teaching_module

        handler = self._make_handler()
        no_class_ctx = self._make_ctx(class_ids=(), query={})
        handler.api_my_teaching_enrollments(no_class_ctx)
        self.assertEqual(handler.responses[-1][0], 200)
        self.assertEqual(handler.responses[-1][1]["items"], [])

        captured = {}

        class FakeEnrollmentDAO:
            def __init__(self, db):
                pass

            def query(self, **kwargs):
                captured.update(kwargs)
                return {
                    "items": [
                        Enrollment(
                            eid=5,
                            student_id=1,
                            course_id=11,
                            semester="2026-2027-1",
                            student_name="张三",
                        )
                    ],
                    "total": 1,
                    "page": 1,
                    "page_size": 10,
                }

        ctx = self._make_ctx(
            class_ids=(10, 11),
            query={"course_id": ["11"], "semester": ["2026-2027-1"]},
        )
        with mock.patch.object(teaching_module, "EnrollmentDAO", FakeEnrollmentDAO):
            handler.api_my_teaching_enrollments(ctx)
        self.assertEqual(handler.responses[-1][0], 200)
        self.assertEqual(handler.responses[-1][1]["items"][0]["id"], 5)
        self.assertEqual(captured["filters"], {"course_id": 11, "semester": "2026-2027-1"})
        conditions = captured["extra_conditions"]
        self.assertIn(("s.class_id IN (%s, %s)", [10, 11]), conditions)
        self.assertTrue(any("course_teachers" in condition for condition, _ in conditions))
        self.assertIn(("e.status <> %s", ["已退课"]), conditions)

    def _patch_score_save_dependencies(self, mock, existing, student_class_id=10, teaching=True, updated=None):
        from web import permissions as permissions_module
        from web.handlers import teaching as teaching_module

        class FakeEnrollmentDAO:
            def __init__(self, db):
                pass

            def get_by_id(self, eid):
                return existing

            def update(self, item):
                if updated is not None:
                    updated.append(item)
                return 1

        class FakeStudentDAO:
            def __init__(self, db):
                pass

            def get_by_id(self, sid):
                from types import SimpleNamespace

                return SimpleNamespace(sid=sid, name="张三", class_id=student_class_id)

        class FakeCourseTeacherDAO:
            def __init__(self, db):
                pass

            def is_teaching(self, teacher_id, course_id, semester):
                return teaching

        return [
            mock.patch.object(teaching_module, "EnrollmentDAO", FakeEnrollmentDAO),
            mock.patch.object(teaching_module, "StudentDAO", FakeStudentDAO),
            mock.patch.object(permissions_module, "CourseTeacherDAO", FakeCourseTeacherDAO),
        ]

    def test_score_save_rejects_unauthorized_class_and_not_teaching(self):
        from unittest import mock

        existing = Enrollment(
            eid=5,
            student_id=1,
            course_id=11,
            semester="2026-2027-1",
            status="已选课",
            student_name="张三",
            course_name="算法设计",
        )
        handler = self._make_handler({"usual_score": "80", "exam_score": "90"})
        ctx = self._make_ctx(
            class_ids=(10,),
            method="PUT",
            parts=("api", "my", "teaching-enrollments", "5", "score"),
        )

        patches = self._patch_score_save_dependencies(mock, existing, student_class_id=99)
        with patches[0], patches[1], patches[2]:
            handler.api_my_teaching_score_save(ctx, "5")
        self.assertEqual(handler.responses[-1][0], 403)
        self.assertIn("授权班级", handler.responses[-1][1]["error"])

        patches = self._patch_score_save_dependencies(mock, existing, teaching=False)
        with patches[0], patches[1], patches[2]:
            handler.api_my_teaching_score_save(ctx, "5")
        self.assertEqual(handler.responses[-1][0], 403)
        self.assertIn("任课教师", handler.responses[-1][1]["error"])

    def test_score_save_rejects_locked_score_with_chinese_message(self):
        from unittest import mock

        existing = Enrollment(
            eid=5,
            student_id=1,
            course_id=11,
            semester="2026-2027-1",
            status="已完成",
            usual_score=80,
            exam_score=90,
            final_score=87,
            student_name="张三",
            course_name="算法设计",
            score_locked=1,
        )
        updated = []
        handler = self._make_handler({"usual_score": "60", "exam_score": "60"})
        ctx = self._make_ctx(
            class_ids=(10,),
            method="PUT",
            parts=("api", "my", "teaching-enrollments", "5", "score"),
        )
        patches = self._patch_score_save_dependencies(mock, existing, updated=updated)
        with patches[0], patches[1], patches[2]:
            with self.assertRaises(ValueError) as captured:
                handler.api_my_teaching_score_save(ctx, "5")
        self.assertIn("已锁定", str(captured.exception))
        self.assertIn("解锁", str(captured.exception))
        self.assertEqual(updated, [])

    def test_score_save_updates_scores_and_audits(self):
        from unittest import mock

        existing = Enrollment(
            eid=5,
            student_id=1,
            course_id=11,
            semester="2026-2027-1",
            status="已选课",
            student_name="张三",
            course_name="算法设计",
        )
        updated = []
        handler = self._make_handler({"usual_score": "80", "exam_score": "90"})
        ctx = self._make_ctx(
            class_ids=(10,),
            method="PUT",
            parts=("api", "my", "teaching-enrollments", "5", "score"),
        )
        patches = self._patch_score_save_dependencies(mock, existing, updated=updated)
        with patches[0], patches[1], patches[2]:
            handler.api_my_teaching_score_save(ctx, "5")
        self.assertEqual(handler.responses[-1][0], 200)
        self.assertEqual(existing.final_score, 87.0)
        self.assertEqual(existing.status, "已完成")
        self.assertEqual(len(updated), 1)
        self.assertEqual(handler.responses[-1][1]["enrollment"]["final_score"], 87.0)
        self.assertEqual(handler.audits[-1][2], "update")
        self.assertIn("教师录入成绩", handler.audits[-1][5])

        dropped = Enrollment(
            eid=6,
            student_id=1,
            course_id=11,
            semester="2026-2027-1",
            status="已退课",
            student_name="张三",
            course_name="算法设计",
        )
        patches = self._patch_score_save_dependencies(mock, dropped)
        with patches[0], patches[1], patches[2]:
            with self.assertRaises(ValueError) as captured:
                handler.api_my_teaching_score_save(ctx, "6")
        self.assertIn("已退课", str(captured.exception))

    def test_lock_and_unlock_handlers(self):
        from unittest import mock

        from web.handlers import teaching as teaching_module

        existing = Enrollment(
            eid=5,
            student_id=1,
            course_id=11,
            semester="2026-2027-1",
            status="已完成",
            student_name="张三",
            course_name="算法设计",
        )
        locked_calls = []

        class FakeEnrollmentDAO:
            def __init__(self, db):
                pass

            def get_by_id(self, eid):
                return existing

            def set_score_locked(self, eid, locked):
                locked_calls.append((eid, locked))
                existing.score_locked = 1 if locked else 0
                return 1

        handler = self._make_handler()
        admin_ctx = self._make_ctx(role="admin", teacher_id=None, class_ids=(), method="POST")
        with mock.patch.object(teaching_module, "EnrollmentDAO", FakeEnrollmentDAO):
            handler.api_enrollment_lock(admin_ctx, "5")
            self.assertEqual(handler.responses[-1][0], 200)
            self.assertEqual(handler.responses[-1][1]["score_locked"], 1)
            self.assertEqual(locked_calls[-1], (5, 1))
            self.assertEqual(handler.audits[-1][2], "lock")
            self.assertIn("锁定成绩", handler.audits[-1][5])

            # 已锁定状态下重复锁定应幂等返回，不重复写库和审计
            handler.api_enrollment_lock(admin_ctx, "5")
            self.assertEqual(handler.responses[-1][1]["rows"], 0)
            self.assertEqual(len(locked_calls), 1)
            self.assertEqual(len(handler.audits), 1)

            handler.api_enrollment_unlock(admin_ctx, "5")
            self.assertEqual(handler.responses[-1][1]["score_locked"], 0)
            self.assertEqual(locked_calls[-1], (5, 0))
            self.assertEqual(handler.audits[-1][2], "unlock")

        existing_missing = None

        class MissingDAO(FakeEnrollmentDAO):
            def get_by_id(self, eid):
                return existing_missing

        with mock.patch.object(teaching_module, "EnrollmentDAO", MissingDAO):
            handler.api_enrollment_lock(admin_ctx, "9")
        self.assertEqual(handler.responses[-1][0], 404)

    def test_course_teachers_admin_handler(self):
        from types import SimpleNamespace
        from unittest import mock

        from web.handlers import teaching as teaching_module

        created = CourseTeacher(
            ctid=9,
            course_id=11,
            teacher_id=7,
            semester="2026-2027-1",
            course_name="算法设计",
            teacher_name="张老师",
        )

        class FakeCourseTeacherDAO:
            def __init__(self, db):
                self.added = []
                self.deleted = []
                self.duplicate = False

            def is_teaching(self, teacher_id, course_id, semester):
                return self.duplicate

            def add(self, assignment):
                assignment.id = 9
                self.added.append(assignment)
                return 9

            def get_by_id(self, assignment_id):
                return created if assignment_id == 9 else None

            def delete_by_id(self, assignment_id):
                self.deleted.append(assignment_id)
                return 1

            def query(self, **kwargs):
                return {
                    "items": [created],
                    "total": 1,
                    "page": 1,
                    "page_size": 10,
                }

        class FakeCourseDAO:
            def __init__(self, db):
                pass

            def get_by_id(self, cid):
                return SimpleNamespace(cid=cid, course_name="算法设计")

        class FakeTeacherDAO:
            def __init__(self, db):
                pass

            def get_by_id(self, tid):
                return SimpleNamespace(tid=tid, name="张老师")

        handler = self._make_handler({"course_id": "11", "teacher_id": "7", "semester": "2026-2027-1"})
        admin_ctx = self._make_ctx(role="admin", teacher_id=None, class_ids=(), method="POST", parts=("api", "course-teachers"))
        with (
            mock.patch.object(teaching_module, "CourseTeacherDAO", FakeCourseTeacherDAO),
            mock.patch.object(teaching_module, "CourseDAO", FakeCourseDAO),
            mock.patch.object(teaching_module, "TeacherDAO", FakeTeacherDAO),
        ):
            handler.api_course_teachers(admin_ctx)
            self.assertEqual(handler.responses[-1][0], 201)
            self.assertEqual(handler.responses[-1][1]["id"], 9)
            self.assertEqual(handler.audits[-1][2], "create")
            self.assertEqual(handler.audits[-1][3], "course_teachers")

            duplicate_handler = self._make_handler(
                {"course_id": "11", "teacher_id": "7", "semester": "2026-2027-1"}
            )
            duplicate_dao = FakeCourseTeacherDAO(None)
            duplicate_dao.duplicate = True
            with mock.patch.object(teaching_module, "CourseTeacherDAO", lambda db: duplicate_dao):
                with self.assertRaises(ValueError) as captured:
                    duplicate_handler.api_course_teachers(admin_ctx)
            self.assertIn("不能重复添加", str(captured.exception))

            delete_ctx = self._make_ctx(
                role="admin",
                teacher_id=None,
                class_ids=(),
                method="DELETE",
                parts=("api", "course-teachers", "9"),
            )
            handler.api_course_teachers(delete_ctx)
            self.assertEqual(handler.responses[-1][0], 200)
            self.assertEqual(handler.audits[-1][2], "delete")

            list_ctx = self._make_ctx(
                role="admin",
                teacher_id=None,
                class_ids=(),
                method="GET",
                parts=("api", "course-teachers"),
                query={"course_id": ["11"], "semester": ["2026-2027-1"]},
            )
            handler.api_course_teachers(list_ctx)
            self.assertEqual(handler.responses[-1][0], 200)
            self.assertEqual(handler.responses[-1][1]["total"], 1)

            bad_ctx = self._make_ctx(
                role="admin",
                teacher_id=None,
                class_ids=(),
                method="GET",
                parts=("api", "course-teachers"),
                query={"course_id": ["abc"]},
            )
            with self.assertRaises(ValueError):
                handler.api_course_teachers(bad_ctx)


class ResourceEnrollmentGuardTests(unittest.TestCase):
    """通用选课成绩接口：锁定成绩不可修改，教师需满足任课关系。"""

    def _run_put(self, role, existing, teaching=False):
        from types import SimpleNamespace
        from unittest import mock

        from web.handlers import resources as resources_module
        from web.handlers.resources import ResourcesMixin

        updated = []

        class FakeEnrollmentDAO:
            def __init__(self, db):
                pass

            def get_by_id(self, eid):
                return existing

            def update(self, model):
                updated.append(model)
                return 1

        class FakeStudentDAO:
            def __init__(self, db):
                pass

            def get_by_id(self, sid):
                return SimpleNamespace(sid=sid, class_id=10)

        class DummyHandler(ResourcesMixin):
            def __init__(self):
                self.responses = []
                self.payload = {
                    "student_id": "1",
                    "course_id": "11",
                    "semester": "2026-2027-1",
                    "usual_score": "80",
                    "exam_score": "90",
                }

            def send_json(self, status, body):
                self.responses.append((status, body))

            def read_json(self):
                return dict(self.payload)

            def audit(self, *args, **kwargs):
                pass

        handler = DummyHandler()
        user = {"id": 1, "role": role}
        if role == "teacher":
            user["teacher_id"] = 7
        ctx = SimpleNamespace(
            method="PUT",
            db=None,
            parts=("api", "enrollments", "5"),
            query={},
            user=user,
            role=role,
            teacher_class_ids=[10] if role == "teacher" else None,
        )
        with (
            mock.patch.dict(resources_module.RESOURCE_DAO, {"enrollments": FakeEnrollmentDAO}),
            mock.patch.object(resources_module, "StudentDAO", FakeStudentDAO),
            mock.patch.object(resources_module, "teacher_teaches_course", lambda *args: teaching),
        ):
            try:
                handler.api_resource_crud(ctx)
            except ValueError as exc:
                return handler, updated, exc
        return handler, updated, None

    def test_locked_enrollment_cannot_be_updated_via_generic_crud(self):
        existing = Enrollment(
            eid=5,
            student_id=1,
            course_id=11,
            semester="2026-2027-1",
            status="已完成",
            usual_score=80,
            exam_score=90,
            final_score=87,
            score_locked=1,
        )
        handler, updated, error = self._run_put("admin", existing)
        self.assertIsNotNone(error)
        self.assertIn("已锁定", str(error))
        self.assertEqual(updated, [])

    def test_teacher_generic_update_requires_teaching_relation(self):
        existing = Enrollment(
            eid=5,
            student_id=1,
            course_id=11,
            semester="2026-2027-1",
            status="已选课",
        )
        handler, updated, error = self._run_put("teacher", existing, teaching=False)
        self.assertIsNone(error)
        self.assertEqual(handler.responses[-1][0], 403)
        self.assertIn("任教课程", handler.responses[-1][1]["error"])
        self.assertEqual(updated, [])

        handler, updated, error = self._run_put("teacher", existing, teaching=True)
        self.assertIsNone(error)
        self.assertEqual(handler.responses[-1][0], 200)
        self.assertEqual(len(updated), 1)


class MockDataCleanTests(unittest.TestCase):
    """看板「清除模拟数据」接口：调用清理逻辑、写入审计并返回统计。"""

    def test_api_mock_clean_calls_cleanup_and_audits(self):
        from types import SimpleNamespace
        from unittest import mock

        from web.handlers import resources as resources_module
        from web.handlers.resources import ResourcesMixin

        class DummyHandler(ResourcesMixin):
            def __init__(self):
                self.responses = []
                self.audits = []

            def send_json(self, status, payload):
                self.responses.append((status, payload))

            def audit(self, *args, **kwargs):
                self.audits.append(args)

        handler = DummyHandler()
        ctx = SimpleNamespace(db="DB", user={"id": 1, "role": "admin"}, role="admin")
        captured = {}

        def fake_cleanup(db, backup_dir=None):
            captured["db"] = db
            captured["backup_dir"] = backup_dir
            return {
                "students_deleted": 100,
                "enrollments_deleted": 250,
                "classes_deleted": 3,
                "students_skipped": 1,
                "skipped_student_nos": ["MOCK2026001"],
                "backup_file": "backups/mock_cleanup_x.json",
            }

        with mock.patch.object(resources_module, "cleanup_mock_data", fake_cleanup):
            handler.api_mock_clean(ctx)

        self.assertEqual(captured["db"], "DB")
        self.assertTrue(str(captured["backup_dir"]).endswith("backups"))
        self.assertEqual(handler.responses[-1][0], 200)
        self.assertEqual(handler.responses[-1][1]["students_deleted"], 100)
        self.assertEqual(handler.audits[-1][2], "clean")
        self.assertIn("清除模拟数据", handler.audits[-1][5])


if __name__ == "__main__":
    unittest.main()
