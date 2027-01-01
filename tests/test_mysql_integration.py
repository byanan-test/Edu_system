"""可选 MySQL 集成测试。

仅当环境变量 CMS_TEST_MYSQL_PASSWORD 已设置时运行；测试会创建临时数据库
并在结束后删除，不会触碰业务库 student_cms。

覆盖范围：建表脚本、各业务实体真实 CRUD、教师账号绑定与班级授权、选课唯一约束、
公告/审计日志/选课设置读写、模拟数据生成与清理，以及通过真实 HTTP 服务的登录与 CRUD 路径。

PowerShell 运行方式：
  $env:CMS_TEST_MYSQL_PASSWORD="你的MySQL密码"
  .venv\\Scripts\\python.exe -m unittest tests.test_mysql_integration -v
"""

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymysql
from pymysql.err import IntegrityError

from dao.announcement_dao import AnnouncementDAO
from dao.audit_dao import AuditDAO
from dao.class_dao import ClassDAO
from dao.course_dao import CourseDAO
from dao.enrollment_dao import EnrollmentDAO
from dao.major_dao import MajorDAO
from dao.settings_dao import SettingsDAO
from dao.student_dao import StudentDAO
from dao.teacher_dao import TeacherDAO
from dao.transcript_dao import TranscriptDAO
from dao.user_dao import UserDAO
import database
from database import DatabaseManager
from db_config import DB_CONFIG
from models.announcement import Announcement
from models.audit_log import AuditLog
from models.classes import SchoolClass
from models.course import Course
from models.enrollment import Enrollment
from models.enrollment_window import evaluate_window
from models.major import Major
from models.students import Student
from models.teacher import Teacher
from models.user import User
from password_utils import hash_password, verify_password
from seed_mock_data import cleanup_mock_data, seed_mock_data
from web import web_app
from web.handlers import auth as auth_handler

MYSQL_PASSWORD = os.getenv("CMS_TEST_MYSQL_PASSWORD")
TEST_DB_NAME = f"student_cms_test_{os.getpid()}"


class QuietHandler(web_app.WebRequestHandler):
    """关闭访问日志，避免集成测试输出噪音。"""

    def log_message(self, fmt, *args):
        pass


def http_request(base, path, method="GET", payload=None, token=None):
    """发送 HTTP 请求并返回 (状态码, JSON 响应体)。"""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(base + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("X-Auth-Token", token)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        finally:
            exc.close()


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
                    "course_teachers",
                    "teacher_class_assignments",
                    "users",
                    "teachers",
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

    def count_rows(self, table):
        connection = self.manager.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(f"SELECT COUNT(*) AS total FROM `{table}`")
                return int(cursor.fetchone()["total"])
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
            "course_teachers",
            "users",
            "teachers",
            "announcements",
            "audit_logs",
            "system_settings",
        ):
            self.assertIn(name, tables)

    def test_enrollments_composite_index_for_capacity_queries(self):
        connection = self.manager.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SHOW INDEX FROM enrollments WHERE Key_name = %s",
                    ("idx_enrollments_course_semester_status",),
                )
                rows = sorted(cursor.fetchall(), key=lambda row: int(row["Seq_in_index"]))
        finally:
            connection.close()

        self.assertEqual(
            [row["Column_name"] for row in rows],
            ["course_id", "semester", "status"],
        )

    def test_connection_pool_reuses_connections(self):
        stats_before = self.manager.pool_stats()
        self.assertIsNotNone(stats_before, "默认应启用连接池")

        for _ in range(5):
            connection = self.manager.connect_database()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 AS value")
                    self.assertEqual(int(cursor.fetchone()["value"]), 1)
            finally:
                connection.close()

        stats_after = self.manager.pool_stats()
        reused_delta = stats_after["reused"] - stats_before["reused"]
        self.assertGreaterEqual(reused_delta, 4)
        self.assertLessEqual(stats_after["idle"], stats_after["max_idle"])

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
        self.assertIsNone(loaded.target_class_id)
        self.assertIsNone(loaded.class_name)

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
        major = MajorDAO(self.manager).get_all()[0]
        new_class = SchoolClass(
            class_no="T-C1",
            class_name="测试班",
            grade="2026级",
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
            description="无",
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

    def test_entity_crud_roundtrip(self):
        """专业、班级、学生、课程、选课记录的完整增删改查与成绩单聚合。"""
        major_dao = MajorDAO(self.manager)
        major = Major("T-MJ", "集成测试专业", "测试学院", "CRUD 测试专业")
        major_dao.add(major)
        self.addCleanup(major_dao.delete_by_id, major.mid)

        self.assertEqual(major_dao.get_by_id(major.mid).major_name, "集成测试专业")
        major.major_name = "集成测试专业（更新）"
        self.assertEqual(major_dao.update(major), 1)
        self.assertEqual(major_dao.get_by_id(major.mid).major_name, "集成测试专业（更新）")
        self.assertEqual(major_dao.search("T-MJ")[0].mid, major.mid)

        class_dao = ClassDAO(self.manager)
        school_class = SchoolClass(
            class_no="T-C1",
            class_name="测试班",
            grade="2026级",
            major=major.major_name,
            head_teacher="测试老师",
            major_id=major.mid,
        )
        class_dao.add(school_class)
        self.addCleanup(class_dao.delete_by_id, school_class.cid)
        school_class.head_teacher = "更新老师"
        self.assertEqual(class_dao.update(school_class), 1)
        self.assertEqual(class_dao.get_by_id(school_class.cid).head_teacher, "更新老师")

        student_dao = StudentDAO(self.manager)
        student = Student(
            name="测试学生",
            gender="男",
            age=20,
            phone="13800000000",
            description="集成测试",
            student_no="T-S1",
            class_id=school_class.cid,
            major_id=major.mid,
            status="在读",
        )
        student_dao.add(student)
        self.addCleanup(student_dao.delete_by_id, student.sid)
        student.name = "更新学生"
        self.assertEqual(student_dao.update(student), 1)
        self.assertEqual(student_dao.get_by_id(student.sid).name, "更新学生")

        course_dao = CourseDAO(self.manager)
        course = Course(
            course_no="T-CS1",
            course_name="测试课程",
            credit=2.0,
            class_hours=32,
            course_type="必修",
            major_id=major.mid,
        )
        course_dao.add(course)
        self.addCleanup(course_dao.delete_by_id, course.cid)
        self.assertEqual(course_dao.get_by_id(course.cid).capacity, 60)
        course.course_name = "更新课程"
        course.capacity = 30
        self.assertEqual(course_dao.update(course), 1)
        refreshed_course = course_dao.get_by_id(course.cid)
        self.assertEqual(refreshed_course.course_name, "更新课程")
        self.assertEqual(refreshed_course.capacity, 30)

        enrollment_dao = EnrollmentDAO(self.manager)
        enrollment = Enrollment(
            student_id=student.sid,
            course_id=course.cid,
            semester="2026-2027-1",
            status="已选课",
        )
        enrollment_dao.add(enrollment)
        self.addCleanup(enrollment_dao.delete_by_id, enrollment.eid)
        self.assertIsNotNone(enrollment.eid)

        enrollment.usual_score = 80
        enrollment.exam_score = 90
        enrollment.final_score = Enrollment.calculate_final(80, 90)
        enrollment.status = Enrollment.resolve_status(enrollment.status, enrollment.final_score)
        self.assertEqual(enrollment_dao.update(enrollment), 1)
        refreshed = enrollment_dao.get_by_id(enrollment.eid)
        self.assertEqual(refreshed.status, "已完成")
        self.assertEqual(float(refreshed.final_score), 87.0)

        transcript = TranscriptDAO(self.manager).get_transcript(student.sid)
        self.assertEqual(transcript["student"]["name"], "更新学生")
        self.assertEqual(transcript["summary"]["total_courses"], 1)
        self.assertEqual(transcript["summary"]["earned_credits"], 2.0)
        self.assertEqual(transcript["records"][0]["status"], "已完成")

        # 依次删除关联数据，最后删除专业
        self.assertEqual(enrollment_dao.delete_by_id(enrollment.eid), 1)
        self.assertEqual(student_dao.delete_by_id(student.sid), 1)
        self.assertEqual(course_dao.delete_by_id(course.cid), 1)
        self.assertEqual(class_dao.delete_by_id(school_class.cid), 1)
        self.assertEqual(major_dao.delete_by_id(major.mid), 1)
        self.assertIsNone(major_dao.get_by_id(major.mid))

    def test_teacher_and_user_binding_crud(self):
        """教师档案、班级授权、账号绑定唯一性与账号状态/改密/删除。"""
        major = MajorDAO(self.manager).get_all()[0]
        class_dao = ClassDAO(self.manager)
        school_class = SchoolClass(
            class_no="T-C2",
            class_name="授权测试班",
            grade="2026级",
            major=major.major_name,
            major_id=major.mid,
        )
        class_dao.add(school_class)

        teacher_dao = TeacherDAO(self.manager)
        teacher = Teacher(teacher_no="T-T1", name="测试教师", department="测试学院", title="讲师")
        teacher_dao.add(teacher)
        self.assertIsNotNone(teacher.tid)
        self.assertEqual(teacher_dao.get_by_id(teacher.tid).name, "测试教师")

        teacher_dao.set_class_ids(teacher.tid, [school_class.cid])
        self.assertEqual(teacher_dao.get_class_ids(teacher.tid), [school_class.cid])
        teacher.title = "副教授"
        self.assertEqual(teacher_dao.update(teacher), 1)
        self.assertEqual(teacher_dao.get_by_id(teacher.tid).title, "副教授")

        user_dao = UserDAO(self.manager)
        teacher_user = User(
            username="t_teacher",
            password_hash=hash_password("Teacher@123"),
            display_name="测试教师账号",
            role="teacher",
            teacher_id=teacher.tid,
        )
        user_dao.add(teacher_user)
        loaded = user_dao.get_by_username("t_teacher")
        self.assertEqual(loaded.role, "teacher")
        self.assertEqual(loaded.teacher_id, teacher.tid)
        self.assertEqual(user_dao.get_by_teacher_id(teacher.tid).uid, teacher_user.uid)

        # 同一教师档案不能绑定两个登录账号
        with self.assertRaises(IntegrityError):
            user_dao.add(
                User(
                    username="t_teacher_dup",
                    password_hash=hash_password("Teacher@123"),
                    display_name="重复绑定账号",
                    role="teacher",
                    teacher_id=teacher.tid,
                )
            )

        teacher_user.status = "disabled"
        self.assertEqual(user_dao.update(teacher_user), 1)
        self.assertEqual(user_dao.get_by_id(teacher_user.uid).status, "disabled")

        user_dao.update_password(teacher_user.uid, hash_password("NewPass@123"))
        self.assertTrue(verify_password("NewPass@123", user_dao.get_by_id(teacher_user.uid).password_hash))

        self.assertEqual(user_dao.delete_by_id(teacher_user.uid), 1)
        self.assertIsNone(user_dao.get_by_username("t_teacher"))

        # 删除教师档案后授权记录级联清除
        self.assertEqual(teacher_dao.delete_by_id(teacher.tid), 1)
        self.assertEqual(teacher_dao.get_class_ids(teacher.tid), [])

    def test_seed_and_cleanup_mock_data(self):
        """模拟数据生成、重复生成幂等、清理与已绑定账号保护。"""
        seeded = seed_mock_data(self.manager, count=5)
        self.assertEqual(seeded["mock_students"], 5)
        self.assertEqual(seeded["students_created"], 5)
        self.assertGreater(seeded["enrollments_created"], 0)
        self.assertGreater(seeded["classes_created"], 0)
        self.assertEqual(self.count_rows("students"), 5)
        class_total = self.count_rows("classes")
        self.assertEqual(class_total, seeded["classes_created"])

        reseeded = seed_mock_data(self.manager, count=5)
        self.assertEqual(reseeded["students_created"], 0)
        self.assertEqual(reseeded["classes_created"], 0)
        self.assertEqual(self.count_rows("students"), 5)
        enrollment_total = self.count_rows("enrollments")

        with tempfile.TemporaryDirectory() as backup_dir:
            cleaned = cleanup_mock_data(self.manager, backup_dir=backup_dir)
            backup_files = os.listdir(backup_dir)
            self.assertEqual(len(backup_files), 1)
            with open(os.path.join(backup_dir, backup_files[0]), encoding="utf-8") as file:
                backup = json.load(file)
            self.assertEqual(len(backup["students"]), 5)
            self.assertEqual(len(backup["enrollments"]), enrollment_total)
            self.assertEqual(len(backup["classes"]), class_total)
            self.assertTrue(os.path.isfile(cleaned["backup_file"]))

        self.assertEqual(cleaned["students_deleted"], 5)
        self.assertEqual(cleaned["enrollments_deleted"], enrollment_total)
        self.assertEqual(cleaned["classes_deleted"], class_total)
        self.assertEqual(cleaned["students_skipped"], 0)
        self.assertEqual(self.count_rows("students"), 0)
        self.assertEqual(self.count_rows("enrollments"), 0)
        self.assertEqual(self.count_rows("classes"), 0)

        # 再次清理应为空操作
        again = cleanup_mock_data(self.manager)
        self.assertEqual(again["students_deleted"], 0)
        self.assertEqual(again["classes_deleted"], 0)

        # 已绑定登录账号的模拟学生不会被删除
        seed_mock_data(self.manager, count=1)
        student = StudentDAO(self.manager).get_all()[0]
        self.assertTrue(student.student_no.startswith("MOCK2026"))
        user_dao = UserDAO(self.manager)
        bound_user = User(
            username="mock_bound",
            password_hash=hash_password("Mock@123"),
            display_name="模拟学生账号",
            role="student",
            student_id=student.sid,
        )
        user_dao.add(bound_user)

        skipped = cleanup_mock_data(self.manager)
        self.assertEqual(skipped["students_deleted"], 0)
        self.assertEqual(skipped["students_skipped"], 1)
        self.assertEqual(skipped["skipped_student_nos"], [student.student_no])
        self.assertEqual(self.count_rows("students"), 1)

        user_dao.delete_by_id(bound_user.uid)
        final = cleanup_mock_data(self.manager)
        self.assertEqual(final["students_deleted"], 1)
        self.assertEqual(final["students_skipped"], 0)
        self.assertEqual(self.count_rows("students"), 0)
        self.assertEqual(self.count_rows("classes"), 0)

    def test_http_login_and_crud_path(self):
        """通过临时 HTTP 服务走通登录、统计、CRUD 与成绩单查询的真实数据库路径。"""
        server = web_app.WebServer(("127.0.0.1", 0), QuietHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            with (
                mock.patch.object(auth_handler, "DB_NAME", TEST_DB_NAME),
                mock.patch.object(database, "SCHEMA_FILE", Path(self._temp_schema)),
                mock.patch.object(web_app.WebRequestHandler, "database", self.manager),
            ):
                self.manager.init_database()

                # 登录只提交应用账号；数据库连接由服务端共享实例（handler.database）提供
                status, body = http_request(
                    base,
                    "/api/login",
                    method="POST",
                    payload={"username": "admin", "password": "admin123"},
                )
                self.assertEqual(status, 200, body)
                token = body["token"]
                self.assertEqual(body["database"], TEST_DB_NAME)
                self.assertEqual(body["user"]["role"], "admin")
                self.assertIn("students", body["tables"])

                status, body = http_request(base, "/api/stats", token=token)
                self.assertEqual(status, 200, body)
                self.assertIn("counts", body)

                status, body = http_request(
                    base,
                    "/api/majors",
                    method="POST",
                    token=token,
                    payload={
                        "major_code": "T-HTTP",
                        "major_name": "接口测试专业",
                        "department": "测试学院",
                    },
                )
                self.assertEqual(status, 201, body)
                major_id = body["id"]

                status, body = http_request(
                    base,
                    "/api/classes",
                    method="POST",
                    token=token,
                    payload={
                        "class_no": "T-HTTP-1",
                        "class_name": "接口测试班",
                        "grade": "2026级",
                        "major_id": major_id,
                        "head_teacher": "测试老师",
                    },
                )
                self.assertEqual(status, 201, body)
                class_id = body["id"]

                status, body = http_request(
                    base,
                    "/api/students",
                    method="POST",
                    token=token,
                    payload={
                        "student_no": "T-HTTP-S1",
                        "name": "接口学生",
                        "gender": "男",
                        "age": 20,
                        "phone": "13800001111",
                        "class_id": class_id,
                        "major_id": major_id,
                        "status": "在读",
                    },
                )
                self.assertEqual(status, 201, body)
                student_id = body["id"]

                status, body = http_request(
                    base,
                    "/api/courses",
                    method="POST",
                    token=token,
                    payload={
                        "course_no": "T-HTTP-CS1",
                        "course_name": "接口课程",
                        "credit": 2.0,
                        "class_hours": 32,
                        "course_type": "必修",
                        "major_id": major_id,
                    },
                )
                self.assertEqual(status, 201, body)
                course_id = body["id"]

                status, body = http_request(
                    base,
                    "/api/enrollments",
                    method="POST",
                    token=token,
                    payload={
                        "student_id": student_id,
                        "course_id": course_id,
                        "semester": "2026-2027-1",
                        "usual_score": 80,
                        "exam_score": 90,
                    },
                )
                self.assertEqual(status, 201, body)
                enrollment_id = body["id"]

                status, body = http_request(
                    base,
                    f"/api/transcript?student_id={student_id}",
                    token=token,
                )
                self.assertEqual(status, 200, body)
                self.assertEqual(body["student"]["student_no"], "T-HTTP-S1")
                self.assertEqual(len(body["records"]), 1)
                self.assertEqual(body["records"][0]["final_score"], 87.0)
                self.assertEqual(body["records"][0]["status"], "已完成")

                status, body = http_request(
                    base,
                    f"/api/majors/{major_id}",
                    method="PUT",
                    token=token,
                    payload={
                        "major_code": "T-HTTP",
                        "major_name": "接口测试专业（更新）",
                        "department": "测试学院",
                    },
                )
                self.assertEqual(status, 200, body)

                status, body = http_request(
                    base,
                    "/api/majors?keyword=T-HTTP&page_size=50",
                    token=token,
                )
                self.assertEqual(status, 200, body)
                self.assertEqual(body["items"][0]["major_name"], "接口测试专业（更新）")

                # 仍被班级引用时删除专业应被外键阻止并返回 409
                status, body = http_request(base, f"/api/majors/{major_id}", method="DELETE", token=token)
                self.assertEqual(status, 409, body)
                self.assertIn("引用", body["error"])

                for resource, resource_id in (
                    ("enrollments", enrollment_id),
                    ("students", student_id),
                    ("classes", class_id),
                    ("courses", course_id),
                    ("majors", major_id),
                ):
                    status, body = http_request(
                        base,
                        f"/api/{resource}/{resource_id}",
                        method="DELETE",
                        token=token,
                    )
                    self.assertEqual(status, 200, (resource, body))

                status, body = http_request(base, "/api/logout", method="POST", token=token, payload={})
                self.assertEqual(status, 200, body)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
