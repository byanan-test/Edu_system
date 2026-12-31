"""可选 MySQL 集成测试。

仅当环境变量 CMS_TEST_MYSQL_PASSWORD 已设置时运行；测试会创建临时数据库
并在结束后删除，不会触碰业务库 student_cms。

PowerShell 运行方式：
  $env:CMS_TEST_MYSQL_PASSWORD="你的MySQL密码"
  .venv\\Scripts\\python.exe -m unittest tests.test_mysql_integration -v
"""

import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymysql
from pymysql.err import IntegrityError

from models.announcement import Announcement
from dao.announcement_dao import AnnouncementDAO
from dao.audit_dao import AuditDAO
from models.audit_log import AuditLog
import database
from database import DatabaseManager
from db_config import DB_CONFIG
from models.enrollment import Enrollment
from dao.enrollment_dao import EnrollmentDAO
from models.enrollment_window import evaluate_window
from dao.settings_dao import SettingsDAO

MYSQL_PASSWORD = os.getenv("CMS_TEST_MYSQL_PASSWORD")
TEST_DB_NAME = f"student_cms_test_{os.getpid()}"


@unittest.skipUnless(
    MYSQL_PASSWORD,
    "未设置 CMS_TEST_MYSQL_PASSWORD，跳过 MySQL 集成测试。",
)
class MySqlIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = dict(DB_CONFIG)
        cls.config["password"] = MYSQL_PASSWORD

        cls._drop_test_database()

        original_schema_file = database.SCHEMA_FILE
        schema_text = Path(original_schema_file).read_text(encoding="utf-8")
        schema_text = schema_text.replace("student_cms", TEST_DB_NAME)
        temp_file = tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False, encoding="utf-8")
        temp_file.write(schema_text)
        temp_file.close()
        cls._temp_schema = temp_file.name

        cls.manager = DatabaseManager(cls.config, TEST_DB_NAME)
        database.SCHEMA_FILE = Path(cls._temp_schema)
        try:
            cls.manager.init_database()
        finally:
            database.SCHEMA_FILE = original_schema_file

    @classmethod
    def tearDownClass(cls):
        try:
            Path(cls._temp_schema).unlink(missing_ok=True)
        except OSError:
            pass
        cls._drop_test_database()

    @classmethod
    def _server_connect(cls):
        return pymysql.connect(
            host=cls.config["host"],
            port=cls.config["port"],
            user=cls.config["user"],
            password=MYSQL_PASSWORD,
            charset="utf8mb4",
            autocommit=True,
        )

    @classmethod
    def _drop_test_database(cls):
        connection = cls._server_connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute(f"DROP DATABASE IF EXISTS `{TEST_DB_NAME}`")
        finally:
            connection.close()

    def setUp(self):
        connection = self.manager.connect_database()
        try:
            with connection.cursor() as cursor:
                for table in (
                    "enrollments",
                    "teacher_class_assignments",
                    "users",
                    "courses",
                    "students",
                    "classes",
                    "announcements",
                    "audit_logs",
                    "system_settings",
                ):
                    cursor.execute(f"DELETE FROM `{table}`")
            connection.commit()
        finally:
            connection.close()

    def test_schema_tables_created(self):
        tables = self.manager.list_tables()
        for name in (
            "majors",
            "classes",
            "students",
            "courses",
            "enrollments",
            "users",
            "announcements",
            "audit_logs",
            "system_settings",
        ):
            self.assertIn(name, tables)

    def test_announcement_crud(self):
        dao = AnnouncementDAO(self.manager)
        item = Announcement(
            title="集成测试公告",
            content="测试内容",
            target_role="student",
            pinned=1,
            publisher_id=1,
            publisher_name="管理员",
        )
        dao.add(item)
        self.assertIsNotNone(item.id)

        loaded = dao.get_by_id(item.id)
        self.assertEqual(loaded.title, "集成测试公告")
        self.assertEqual(loaded.pinned, 1)
        self.assertEqual(loaded.target_label, "学生")

        loaded.title = "更新后的公告"
        loaded.pinned = 0
        self.assertEqual(dao.update(loaded), 1)
        refreshed = dao.get_by_id(item.id)
        self.assertEqual(refreshed.title, "更新后的公告")
        self.assertEqual(refreshed.pinned_label, "普通")

        self.assertEqual(dao.delete_by_id(item.id), 1)
        self.assertIsNone(dao.get_by_id(item.id))

    def test_audit_log_add_and_query(self):
        dao = AuditDAO(self.manager)
        entry = AuditLog(
            user_id=1,
            username="admin",
            role="admin",
            action="create",
            resource="students",
            resource_id=1,
            detail="集成测试审计日志",
            status="success",
            ip="127.0.0.1",
        )
        dao.add(entry)
        self.assertIsNotNone(entry.id)

        result = dao.query(keyword="集成测试审计日志", page_size=10)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0].action_label, "新增")
        self.assertEqual(result["items"][0].resource_label, "学生")

    def test_settings_window_roundtrip(self):
        dao = SettingsDAO(self.manager)
        self.assertEqual(dao.get_window_settings()["enrollment_open"], "0")

        saved = dao.set_window_settings(
            {
                "enrollment_open": "1",
                "enrollment_semester": "2026-2027-1",
                "enrollment_start": "2020-01-01T08:00",
                "enrollment_end": "2099-01-01T08:00",
            }
        )
        self.assertEqual(saved["enrollment_open"], "1")

        window = evaluate_window(dao.get_window_settings())
        self.assertTrue(window["open"])
        self.assertEqual(window["semester"], "2026-2027-1")

    def test_enrollment_unique_constraint(self):
        from dao.class_dao import ClassDAO
        from models.course import Course
        from dao.course_dao import CourseDAO
        from dao.major_dao import MajorDAO
        from dao.student_dao import StudentDAO
        from models.students import Student

        major = MajorDAO(self.manager).get_all()[0]
        from models.classes import SchoolClass

        new_class = SchoolClass(
            class_no="T-C1",
            class_name="测试班",
            grade="2026",
            major=major.major_name,
            major_id=major.mid,
        )
        ClassDAO(self.manager).add(new_class)
        self.assertIsNotNone(new_class.cid)

        student = Student(
            student_no="T-S1",
            name="测试学生",
            gender="男",
            age=20,
            phone="13800000000",
            class_id=new_class.cid,
            major_id=major.mid,
            status="在读",
        )
        StudentDAO(self.manager).add(student)
        self.assertIsNotNone(student.sid)

        course = Course(
            course_no="T-CS1",
            course_name="测试课程",
            credit=2.0,
            class_hours=32,
            course_type="必修",
            major_id=major.mid,
        )
        CourseDAO(self.manager).add(course)
        self.assertIsNotNone(course.cid)

        dao = EnrollmentDAO(self.manager)
        enrollment = Enrollment(
            student_id=student.sid,
            course_id=course.cid,
            semester="2026-2027-1",
            status="已选课",
        )
        dao.add(enrollment)
        self.assertIsNotNone(dao.get_by_student_course_semester(student.sid, course.cid, "2026-2027-1"))

        with self.assertRaises(IntegrityError):
            dao.add(
                Enrollment(
                    student_id=student.sid,
                    course_id=course.cid,
                    semester="2026-2027-1",
                    status="已选课",
                )
            )


if __name__ == "__main__":
    unittest.main()
