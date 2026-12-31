"""教务管理系统 Web Demo 后端。

使用 Python 标准库提供 HTTP 服务，复用已有 DAO 和 MySQL 表结构。
启动后自动打开浏览器；MySQL 密码通过网页登录框输入，不写入代码。
公共校验、CSV 转换与安全辅助已拆分到 web_helpers / csv_transfer / web_security。
"""

import csv
from datetime import datetime
import io
import json
import os
import secrets
import sys
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# 本文件位于 web/ 子包内：直接运行（python web/web_app.py）时，
# 把项目根目录加入模块搜索路径，才能导入 dao / models / database 等顶层模块。
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from pymysql.err import DataError, IntegrityError, OperationalError

from dao.announcement_dao import AnnouncementDAO
from dao.audit_dao import AuditDAO
from models.audit_log import AuditLog
from dao.class_dao import ClassDAO
from dao.course_dao import CourseDAO
from csv_transfer import (
    IMPORT_HEADER_ALIASES,
    IMPORT_REQUIRED_COLUMNS,
    build_audit_export_rows,
    build_course_import_payload,
    build_export_rows,
    build_student_import_payload,
    build_transcript_export,
)
from database import DatabaseManager
from db_config import DB_CONFIG, DB_NAME
from models.enrollment import Enrollment
from dao.enrollment_dao import EnrollmentDAO
from models.enrollment_window import evaluate_window
from dao.major_dao import MajorDAO
from password_utils import hash_password, verify_password
from seed_mock_data import seed_mock_data
from dao.settings_dao import SettingsDAO
from dao.stats_dao import StatsDAO
from dao.student_dao import StudentDAO
from dao.teacher_dao import TeacherDAO
from dao.transcript_dao import TranscriptDAO
from models.user import User
from dao.user_dao import UserDAO
from web.web_helpers import (
    build_announcement,
    build_in_condition,
    build_model,
    clean_text,
    extract_filters,
    friendly_db_error,
    parse_int,
    parse_optional_id,
    require_text,
    serialize,
    user_to_dict,
    validate_password,
)
from web.web_security import (
    MAX_JSON_BODY_BYTES,
    SECURITY_HEADERS,
    LoginRateLimiter,
    login_rate_key,
)


# 静态资源（index.html / app.js / styles.css）与本文件同在 web/ 目录
WEB_DIR = os.path.dirname(os.path.abspath(__file__))

# 本机会话表：token -> {db, config, user, expires_at}。
# MySQL 密码只保存在当前服务进程内存中，不会写入磁盘。
SESSIONS = {}
SESSION_TTL = 2 * 60 * 60
TEACHER_WRITABLE_RESOURCES = {"students", "enrollments"}
LOGIN_LIMITER = LoginRateLimiter(
    max_attempts=5,
    window_seconds=300,
    lock_seconds=300,
)

RESOURCE_DAO = {
    "majors": MajorDAO,
    "classes": ClassDAO,
    "students": StudentDAO,
    "teachers": TeacherDAO,
    "courses": CourseDAO,
    "enrollments": EnrollmentDAO,
}

RESOURCE_LABELS = {
    "majors": "专业",
    "classes": "班级",
    "students": "学生",
    "teachers": "教师",
    "courses": "课程",
    "enrollments": "选课成绩",
    "announcements": "教学公告",
    "users": "用户账号",
    "settings": "选课设置",
    "audit_logs": "操作日志",
}


def get_teacher_class_ids(db, current_user):
    """返回教师账号授权班级；非教师返回 None，未绑定/未授权返回空列表。"""
    if current_user.get("role") != "teacher":
        return None
    teacher_id = current_user.get("teacher_id")
    if not teacher_id:
        return []
    return TeacherDAO(db).get_class_ids(teacher_id)


def cleanup_sessions(now=None):
    """清理已过期的会话。"""
    now = time.time() if now is None else now
    expired_keys = [key for key, session in SESSIONS.items() if session.get("expires_at", 0) <= now]
    for key in expired_keys:
        SESSIONS.pop(key, None)


def get_model_id(model):
    """读取各业务实体的主键值。"""
    for attr in ("id", "cid", "sid", "tid", "eid", "mid"):
        value = getattr(model, attr, None)
        if value is not None:
            return value
    return None


def describe_model(model):
    """生成用于审计日志的实体简要描述。"""
    for attr in (
        "name",
        "course_name",
        "class_name",
        "major_name",
        "username",
        "teacher_no",
        "course_no",
    ):
        value = getattr(model, attr, None)
        if value:
            return str(value)
    model_id = get_model_id(model)
    return f"编号 {model_id}" if model_id is not None else "记录"


def announcement_to_dict(item):
    """教学公告实体转前端字典，补充中文标签。"""
    data = serialize(item)
    data["target_label"] = item.target_label
    data["pinned_label"] = item.pinned_label
    return data


def audit_to_dict(item):
    """审计日志实体转前端字典，补充中文标签。"""
    data = serialize(item)
    data["action_label"] = item.action_label
    data["status_label"] = item.status_label
    data["role_label"] = item.role_label
    data["resource_label"] = item.resource_label
    return data


def validate_major_reference(db, resource, data):
    """校验班级/学生/课程提交的专业 ID，并补齐班级冗余专业名称。"""
    if resource not in ("classes", "students", "courses"):
        return

    major_id = parse_optional_id(data.get("major_id"))
    data["major_id"] = major_id

    if resource in ("classes", "students") and major_id is None:
        raise ValueError("请选择专业。")

    if major_id is not None:
        major = MajorDAO(db).get_by_id(major_id)
        if major is None:
            raise ValueError("所选专业不存在，请重新选择。")
        if resource == "classes":
            data["major"] = major.major_name


def validate_enrollment_course(db, student_id, course_id):
    """应用层选课约束：学生只能选本专业课或公共课。"""
    connection = db.connect_database()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.major_id AS student_major_id,
                       s.status AS student_status,
                       c.major_id AS course_major_id,
                       s.name AS student_name,
                       c.course_name AS course_name
                FROM students s
                INNER JOIN courses c ON c.id = %s
                WHERE s.id = %s
                """,
                (course_id, student_id),
            )
            row = cursor.fetchone()
    finally:
        connection.close()

    if row is None:
        raise ValueError("学生或课程不存在，请刷新后重试。")

    if row["student_status"] != "在读":
        raise ValueError(f"只有“在读”状态的学生才能选课，该学生当前状态为“{row['student_status']}”。")

    if row["student_major_id"] is None:
        raise ValueError("该学生尚未设置专业，请先在学生管理中选择专业。")

    course_major_id = row["course_major_id"]
    if course_major_id is not None and course_major_id != row["student_major_id"]:
        raise ValueError("只能选择该学生所属专业的课程，或专业为空的公共课程。")


class WebRequestHandler(BaseHTTPRequestHandler):
    """处理静态页面和 JSON API 请求。"""

    server_version = "StudentCMSWeb/2.0"

    def log_message(self, fmt, *args):
        """简化控制台访问日志。"""
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def end_headers(self):
        """统一附加安全响应头。"""
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def send_json(self, status_code, payload):
        body = json.dumps(
            payload,
            ensure_ascii=False,
            default=str,
        ).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_static_file(self, file_name, content_type):
        file_path = os.path.join(WEB_DIR, file_name)
        if not os.path.isfile(file_path):
            self.send_json(404, {"error": "静态文件不存在。"})
            return

        with open(file_path, "rb") as file:
            body = file.read()

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except (TypeError, ValueError) as exc:
            raise ValueError("请求体长度不正确。") from exc
        if length < 0:
            raise ValueError("请求体长度不正确。")
        if length > MAX_JSON_BODY_BYTES:
            raise ValueError("请求内容过大，请缩小后重试。")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("请求内容不是有效的 JSON。") from exc
        if not isinstance(data, dict):
            raise ValueError("请求数据必须是 JSON 对象。")
        return data

    def get_session(self):
        """读取会话并处理过期；每次访问刷新过期时间。"""
        auth = self.headers.get("Authorization", "")
        token = self.headers.get("X-Auth-Token", "")
        if auth.startswith("Bearer "):
            token = auth[7:].strip()

        now = time.time()
        cleanup_sessions(now)
        session = SESSIONS.get(token)
        if session is None:
            return None, None
        if session.get("expires_at", 0) <= now:
            SESSIONS.pop(token, None)
            return None, None
        session["expires_at"] = now + SESSION_TTL
        return token, session

    def audit(
        self,
        db,
        current_user,
        action,
        resource="",
        resource_id=None,
        detail="",
        status="success",
        username=None,
        role=None,
    ):
        """写入操作审计日志；日志写入失败不影响主业务流程。"""
        user = current_user or {}
        entry = AuditLog(
            user_id=user.get("id"),
            username=(username if username is not None else (user.get("username") or "")),
            role=role if role is not None else (user.get("role") or ""),
            action=action,
            resource=resource,
            resource_id=resource_id,
            detail=detail,
            status=status,
            ip=self.client_address[0] if self.client_address else "",
        )
        try:
            AuditDAO(db).add(entry)
        except Exception:
            traceback.print_exc()

    def build_user(self, data, existing=None, db=None):
        """根据请求数据构建用户实体；编辑时密码留空表示不修改。"""
        username = require_text(data, "username", "登录账号")
        display_name = clean_text(data.get("display_name")) or username
        role = clean_text(data.get("role")) or (existing.role if existing else "teacher")
        if role not in User.ROLES:
            raise ValueError("角色只能是管理员、教师或学生。")

        status = clean_text(data.get("status")) or (existing.status if existing else "active")
        if status not in User.STATUSES:
            raise ValueError("账号状态只能是启用或停用。")

        student_id = parse_optional_id(data.get("student_id"))
        if role == "student":
            if student_id is None:
                raise ValueError("学生账号必须关联一名学生档案。")
            if db is None:
                raise ValueError("缺少数据库连接，无法校验学生档案。")
            student = StudentDAO(db).get_by_id(student_id)
            if student is None:
                raise ValueError("关联的学生档案不存在，请重新选择。")

            duplicate = UserDAO(db).get_by_student_id(
                student_id,
                exclude_id=existing.uid if existing else None,
            )
            if duplicate is not None:
                raise ValueError("该学生已经绑定登录账号，不能重复绑定。")
        else:
            student_id = None

        teacher_id = parse_optional_id(data.get("teacher_id"))
        if role == "teacher":
            if teacher_id is not None:
                if db is None:
                    raise ValueError("缺少数据库连接，无法校验教师档案。")
                teacher = TeacherDAO(db).get_by_id(teacher_id)
                if teacher is None:
                    raise ValueError("关联的教师档案不存在，请重新选择。")
                duplicate = UserDAO(db).get_by_teacher_id(
                    teacher_id,
                    exclude_id=existing.uid if existing else None,
                )
                if duplicate is not None:
                    raise ValueError("该教师已经绑定登录账号，不能重复绑定。")
        else:
            teacher_id = None

        password = clean_text(data.get("password"))
        if existing is None:
            validate_password(password)
            password_hash = hash_password(password)
        elif password:
            validate_password(password)
            password_hash = hash_password(password)
        else:
            password_hash = existing.password_hash

        return User(
            uid=existing.uid if existing else None,
            username=username,
            password_hash=password_hash,
            display_name=display_name,
            role=role,
            student_id=student_id,
            teacher_id=teacher_id,
            status=status,
        )

    def handle_users(self, db, method, parts, query, current_user, current_token):
        """用户管理接口：仅管理员可调用。"""
        dao = UserDAO(db)
        resource_id = parse_int(parts[2], "用户编号") if len(parts) >= 3 else None

        if method == "GET":
            role_filter = query.get("role", [""])[0].strip()
            status_filter = query.get("status", [""])[0].strip()
            filters = {}
            if role_filter:
                filters["role"] = role_filter
            if status_filter:
                filters["status"] = status_filter
            result = dao.query(
                keyword=query.get("keyword", [""])[0].strip(),
                filters=filters or None,
                sort=query.get("sort", [""])[0].strip() or None,
                order=query.get("order", [""])[0].strip() or None,
                page=query.get("page", ["1"])[0],
                page_size=query.get("page_size", ["10"])[0],
            )
            self.send_json(
                200,
                {
                    "items": [user_to_dict(item) for item in result["items"]],
                    "total": result["total"],
                    "page": result["page"],
                    "page_size": result["page_size"],
                },
            )
            return

        if method == "POST" and resource_id is None:
            data = self.read_json()
            user = self.build_user(data, db=db)
            if dao.get_by_username(user.username) is not None:
                raise ValueError("登录账号已存在。")
            dao.add(user)
            created = dao.get_by_id(user.uid)
            self.audit(
                db,
                current_user,
                "create",
                "users",
                user.uid,
                f"创建账号 {user.username}（{user.role_label}）",
            )
            self.send_json(
                201,
                {
                    "success": True,
                    "id": user.uid,
                    "user": user_to_dict(created or user),
                },
            )
            return

        if method == "POST" and resource_id is not None and len(parts) >= 4 and parts[3] == "reset-password":
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "用户不存在或已被删除。"})
                return
            data = self.read_json()
            new_password = validate_password(clean_text(data.get("password")))
            dao.update_password(resource_id, hash_password(new_password))
            for key, session in list(SESSIONS.items()):
                if key != current_token and session.get("user", {}).get("id") == resource_id:
                    SESSIONS.pop(key, None)
            self.audit(
                db,
                current_user,
                "reset_password",
                "users",
                resource_id,
                f"重置账号 {existing.username} 的密码",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        if method == "PUT" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "用户不存在或已被删除。"})
                return
            data = self.read_json()
            new_role = clean_text(data.get("role")) or existing.role
            new_status = clean_text(data.get("status")) or existing.status
            if existing.uid == current_user["id"] and new_status == "disabled":
                raise ValueError("不能停用当前正在登录的账号。")
            if (
                existing.role == "admin"
                and (new_role != "admin" or new_status != "active")
                and dao.count_admins(exclude_id=existing.uid, active_only=True) == 0
            ):
                raise ValueError("系统至少需要保留一个启用状态的管理员账号。")
            user = self.build_user(data, existing=existing, db=db)
            duplicate = dao.get_by_username(user.username)
            if duplicate is not None and duplicate.uid != existing.uid:
                raise ValueError("登录账号已存在。")
            dao.update(user)
            refreshed = dao.get_by_id(user.uid) or user

            if user.status == "disabled":
                for key, session in list(SESSIONS.items()):
                    if key != current_token and session.get("user", {}).get("id") == user.uid:
                        SESSIONS.pop(key, None)
            else:
                for session in SESSIONS.values():
                    if session.get("user", {}).get("id") == user.uid:
                        session["user"] = user_to_dict(refreshed)
            self.audit(
                db,
                current_user,
                "update",
                "users",
                user.uid,
                f"修改账号 {user.username}（{user.role_label}·{user.status_label}）",
            )
            self.send_json(
                200,
                {
                    "success": True,
                    "rows": 1,
                    "user": user_to_dict(refreshed),
                },
            )
            return

        if method == "DELETE" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "用户不存在或已被删除。"})
                return
            if existing.uid == current_user["id"]:
                raise ValueError("不能删除当前正在登录的账号。")
            if existing.role == "admin" and dao.count_admins(exclude_id=existing.uid) == 0:
                raise ValueError("系统至少需要保留一个管理员账号。")
            dao.delete_by_id(resource_id)
            for key, session in list(SESSIONS.items()):
                if session.get("user", {}).get("id") == resource_id:
                    SESSIONS.pop(key, None)
            self.audit(
                db,
                current_user,
                "delete",
                "users",
                resource_id,
                f"删除账号 {existing.username}",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        self.send_json(405, {"error": "不支持的请求方式。"})

    def handle_teacher_classes(self, db, method, teacher_id, data=None, current_user=None):
        """查询或全量覆盖教师授权班级。"""
        dao = TeacherDAO(db)
        if dao.get_by_id(teacher_id) is None:
            self.send_json(404, {"error": "教师不存在或已被删除。"})
            return

        if method == "GET":
            class_ids = dao.get_class_ids(teacher_id)
            self.send_json(200, {"class_ids": class_ids})
            return

        if method == "PUT":
            payload = data if data is not None else self.read_json()
            raw_ids = payload.get("class_ids", [])
            if not isinstance(raw_ids, list):
                raise ValueError("class_ids 必须是班级 ID 数组。")
            class_ids = []
            for value in raw_ids:
                class_id = parse_int(value, "班级编号")
                if ClassDAO(db).get_by_id(class_id) is None:
                    raise ValueError(f"班级不存在：{class_id}")
                class_ids.append(class_id)
            saved = dao.set_class_ids(teacher_id, class_ids)
            self.audit(
                db,
                current_user,
                "assign_classes",
                "teachers",
                teacher_id,
                f"更新教师班级授权：{len(saved)} 个班级",
            )
            self.send_json(200, {"success": True, "class_ids": saved})
            return

        self.send_json(405, {"error": "不支持的请求方法。"})

    def handle_announcements(self, db, method, parts, query, current_user):
        """教学公告：所有登录用户可读，管理员可发布、修改和删除。"""
        dao = AnnouncementDAO(db)
        role = current_user.get("role")
        resource_id = parse_int(parts[2], "公告编号") if len(parts) >= 3 else None

        if method == "GET":
            filters = {}
            for key in ("target_role", "pinned"):
                value = query.get(key, [""])[0].strip()
                if value:
                    filters[key] = value

            extra_conditions = None
            if role != "admin":
                visible = ("all", "student") if role == "student" else ("all", "teacher")
                placeholders = ", ".join(["%s"] * len(visible))
                extra_conditions = [(f"a.target_role IN ({placeholders})", list(visible))]

            result = dao.query(
                keyword=query.get("keyword", [""])[0].strip(),
                filters=filters,
                sort=query.get("sort", [""])[0].strip() or None,
                order=query.get("order", [""])[0].strip() or None,
                page=query.get("page", ["1"])[0],
                page_size=query.get("page_size", ["10"])[0],
                extra_conditions=extra_conditions,
            )
            self.send_json(
                200,
                {
                    "items": [announcement_to_dict(item) for item in result["items"]],
                    "total": result["total"],
                    "page": result["page"],
                    "page_size": result["page_size"],
                },
            )
            return

        if role != "admin":
            self.send_json(403, {"error": "只有管理员可以发布或管理教学公告。"})
            return

        if method == "POST" and resource_id is None:
            data = self.read_json()
            announcement = build_announcement(data, current_user)
            dao.add(announcement)
            self.audit(
                db,
                current_user,
                "create",
                "announcements",
                announcement.id,
                f"发布公告：{announcement.title}",
            )
            self.send_json(
                201,
                {
                    "success": True,
                    "id": announcement.id,
                    "announcement": announcement_to_dict(announcement),
                },
            )
            return

        if method == "PUT" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            data = self.read_json()
            announcement = build_announcement(data, current_user, existing=existing)
            row_count = dao.update(announcement)
            if row_count == 0:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            self.audit(
                db,
                current_user,
                "update",
                "announcements",
                resource_id,
                f"修改公告：{announcement.title}",
            )
            self.send_json(200, {"success": True, "rows": row_count})
            return

        if method == "DELETE" and resource_id is not None:
            existing = dao.get_by_id(resource_id)
            if existing is None:
                self.send_json(404, {"error": "公告不存在或已被删除。"})
                return
            dao.delete_by_id(resource_id)
            self.audit(
                db,
                current_user,
                "delete",
                "announcements",
                resource_id,
                f"删除公告：{existing.title}",
            )
            self.send_json(200, {"success": True, "rows": 1})
            return

        self.send_json(405, {"error": "不支持的请求方法。"})

    def send_csv(self, filename, headers, rows):
        """把表头与行数据写成带 BOM 的 UTF-8 CSV 附件响应。"""
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(headers)
        writer.writerows(rows)
        body = ("\ufeff" + buffer.getvalue()).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def handle_audit_logs(self, db, query):
        """操作审计日志查询：仅管理员可调用。"""
        filters = {}
        for key in ("action", "status", "role"):
            value = query.get(key, [""])[0].strip()
            if value:
                filters[key] = value

        result = AuditDAO(db).query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=filters,
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=query.get("page", ["1"])[0],
            page_size=query.get("page_size", ["10"])[0],
        )
        self.send_json(
            200,
            {
                "items": [audit_to_dict(item) for item in result["items"]],
                "total": result["total"],
                "page": result["page"],
                "page_size": result["page_size"],
            },
        )

    def handle_audit_export(self, db, query, current_user=None):
        """按当前筛选条件导出全部操作日志为 CSV。"""
        filters = {}
        for key in ("action", "status", "role"):
            value = query.get(key, [""])[0].strip()
            if value:
                filters[key] = value

        result = AuditDAO(db).query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=filters,
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=1,
            page_size=0,
        )
        headers, rows = build_audit_export_rows(result["items"])
        self.audit(
            db,
            current_user,
            "export",
            "audit_logs",
            None,
            f"导出操作日志共 {len(rows)} 条",
        )
        self.send_csv("audit_logs.csv", headers, rows)

    def handle_export(self, db, resource, query, extra_conditions=None, current_user=None):
        """把指定模块的数据按当前筛选条件导出为 CSV。"""
        dao = RESOURCE_DAO[resource](db)
        result = dao.query(
            keyword=query.get("keyword", [""])[0].strip(),
            filters=extract_filters(resource, query),
            sort=query.get("sort", [""])[0].strip() or None,
            order=query.get("order", [""])[0].strip() or None,
            page=1,
            page_size=0,
            extra_conditions=extra_conditions,
        )
        headers, rows = build_export_rows(resource, result["items"])
        self.audit(
            db,
            current_user,
            "export",
            resource,
            None,
            f"导出 {RESOURCE_LABELS.get(resource, resource)} 共 {len(rows)} 条",
        )
        self.send_csv(f"{resource}.csv", headers, rows)

    def handle_import(self, db, resource):
        """导入学生或课程 CSV，逐行校验并返回成功/失败明细。

        请求体带 dry_run=true 时只做预校验，不写入数据库。
        """
        if resource not in IMPORT_REQUIRED_COLUMNS:
            raise ValueError("仅支持导入学生和课程数据。")
        data = self.read_json()
        dry_run = bool(data.get("dry_run"))
        csv_text = data.get("csv_text")
        if not isinstance(csv_text, str) or not csv_text.strip():
            raise ValueError("请选择要导入的 CSV 文件。")

        csv_text = csv_text.lstrip("\ufeff")
        reader = csv.DictReader(io.StringIO(csv_text))
        if reader.fieldnames is None:
            raise ValueError("CSV 文件缺少表头。")

        normalized_fields = []
        for name in reader.fieldnames:
            clean_name = (name or "").strip()
            normalized_fields.append(IMPORT_HEADER_ALIASES.get(clean_name, clean_name))
        reader.fieldnames = normalized_fields

        required = IMPORT_REQUIRED_COLUMNS[resource]
        missing = [name for name in required if name not in normalized_fields]
        if missing:
            raise ValueError("CSV 表头缺少字段：" + "、".join(missing))

        major_map = {item.major_code: item.mid for item in MajorDAO(db).get_all()}
        class_map = {item.class_no: item.cid for item in ClassDAO(db).get_all()}
        dao = RESOURCE_DAO[resource](db)

        existing_codes = set()
        code_field = "student_no" if resource == "students" else "course_no"
        if dry_run:
            for item in dao.get_all():
                code = getattr(item, code_field, None)
                if code:
                    existing_codes.add(str(code))
        seen_codes = set()

        success_count = 0
        errors = []
        preview_rows = []
        for row_number, raw_row in enumerate(reader, start=2):
            row = {}
            for key, value in raw_row.items():
                if key is None:
                    continue
                row[key.strip()] = str(value or "").strip()
            if not any(row.values()):
                continue
            try:
                if resource == "students":
                    payload = build_student_import_payload(row, major_map, class_map)
                    summary = (
                        f"{payload.get('name', '')}（"
                        f"{payload.get('student_no') or '无学号'}）· "
                        f"{row.get('major_code', '')}"
                    )
                else:
                    payload = build_course_import_payload(row, major_map)
                    summary = f"{payload.get('course_name', '')}（{payload.get('course_no', '')}）"

                if dry_run:
                    code = payload.get(code_field)
                    if code and (code in existing_codes or code in seen_codes):
                        label = "学号" if resource == "students" else "课程编号"
                        raise ValueError(f"数据重复：{label} {code} 已存在。")
                    if code:
                        seen_codes.add(code)

                model = build_model(resource, payload)
                if not dry_run:
                    dao.add(model)
                success_count += 1
                if dry_run:
                    preview_rows.append(
                        {
                            "row": row_number,
                            "ok": True,
                            "summary": summary,
                            "error": "",
                        }
                    )
            except Exception as exc:
                message = friendly_db_error(exc)
                errors.append(
                    {
                        "row": row_number,
                        "error": message,
                    }
                )
                if dry_run:
                    preview_rows.append(
                        {
                            "row": row_number,
                            "ok": False,
                            "summary": "",
                            "error": message,
                        }
                    )

        result = {
            "success_count": success_count,
            "error_count": len(errors),
            "errors": errors,
        }
        if dry_run:
            result["dry_run"] = True
            result["preview"] = preview_rows
        return result

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self.send_static_file("index.html", "text/html; charset=utf-8")
            return
        if path == "/styles.css":
            self.send_static_file("styles.css", "text/css; charset=utf-8")
            return
        if path == "/app.js":
            self.send_static_file("app.js", "application/javascript; charset=utf-8")
            return
        if path == "/api/config":
            self.send_json(
                200,
                {
                    "host": DB_CONFIG["host"],
                    "port": DB_CONFIG["port"],
                    "user": DB_CONFIG["user"],
                    "database": DB_NAME,
                },
            )
            return

        if path.startswith("/api/"):
            self.handle_api("GET", path, parse_qs(parsed.query))
            return

        self.send_json(404, {"error": "接口或页面不存在。"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            self.handle_api("POST", path, {})
        else:
            self.send_json(404, {"error": "接口不存在。"})

    def do_PUT(self):
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            self.handle_api("PUT", path, {})
        else:
            self.send_json(404, {"error": "接口不存在。"})

    def do_DELETE(self):
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            self.handle_api("DELETE", path, {})
        else:
            self.send_json(404, {"error": "接口不存在。"})

    def handle_api(self, method, path, query):
        """统一处理 /api/<resource>/<id> 形式的接口。"""
        parts = [part for part in path.split("/") if part]

        try:
            # 登录不需要已有会话；数据库连接密码与应用账号密码分开校验。
            if method == "POST" and path == "/api/login":
                data = self.read_json()
                db_password = clean_text(data.get("db_password")) or DB_CONFIG.get("password")
                username = clean_text(data.get("username"))
                password = clean_text(data.get("password"))
                if not db_password:
                    raise ValueError("请输入 MySQL 密码。")
                if not username or not password:
                    raise ValueError("请输入用户名和密码。")

                ip = self.client_address[0] if self.client_address else ""
                LOGIN_LIMITER.prune()
                rate_key = login_rate_key(ip, username)
                retry_after = LOGIN_LIMITER.retry_after(rate_key)
                if retry_after > 0:
                    self.send_json(
                        429,
                        {
                            "error": f"登录失败次数过多，请 {retry_after} 秒后重试。",
                        },
                    )
                    return

                config = dict(DB_CONFIG)
                config["password"] = db_password
                db = DatabaseManager(config, DB_NAME)
                db.init_database()
                tables = db.list_tables()

                user_dao = UserDAO(db)
                user = user_dao.get_by_username(username)
                if user is None or not verify_password(password, user.password_hash):
                    locked = LOGIN_LIMITER.record_failure(rate_key)
                    hint = f"，已临时锁定 {locked} 秒" if locked else ""
                    self.audit(
                        db,
                        None,
                        "login_failed",
                        "users",
                        user.uid if user else None,
                        f"账号或密码错误{hint}",
                        status="failed",
                        username=username,
                        role=user.role if user else "",
                    )
                    raise ValueError(f"登录账号或密码错误{hint}。默认管理员账号为 admin，初始密码为 admin123。")
                if user.status != "active":
                    self.audit(
                        db,
                        None,
                        "login_failed",
                        "users",
                        user.uid,
                        "账号已停用，拒绝登录",
                        status="failed",
                        username=username,
                        role=user.role,
                    )
                    raise ValueError("该账号已停用，请联系管理员。")

                LOGIN_LIMITER.reset(rate_key)
                user_dao.record_login(user.uid)
                user.last_login_at = datetime.now().replace(microsecond=0)

                token = secrets.token_hex(24)
                SESSIONS[token] = {
                    "db": db,
                    "config": config,
                    "user": user_to_dict(user),
                    "expires_at": time.time() + SESSION_TTL,
                }
                self.audit(
                    db,
                    user_to_dict(user),
                    "login",
                    "users",
                    user.uid,
                    f"登录成功（IP：{ip}）",
                )
                self.send_json(
                    200,
                    {
                        "token": token,
                        "database": DB_NAME,
                        "tables": tables,
                        "user": user_to_dict(user),
                    },
                )
                return

            token, session = self.get_session()
            if session is None:
                self.send_json(401, {"error": "登录已失效或会话已过期，请重新登录。"})
                return

            db = session["db"]
            current_user = session["user"]
            role = current_user.get("role")

            if method == "POST" and path == "/api/logout":
                self.audit(
                    db,
                    current_user,
                    "logout",
                    "users",
                    current_user.get("id"),
                    "退出登录",
                )
                SESSIONS.pop(token, None)
                self.send_json(200, {"success": True})
                return

            if method == "GET" and path == "/api/me":
                self.send_json(200, {"user": current_user})
                return

            if method == "POST" and path == "/api/my/password":
                data = self.read_json()
                user_dao = UserDAO(db)
                db_user = user_dao.get_by_id(current_user["id"])
                if db_user is None:
                    self.send_json(404, {"error": "账号不存在或已被删除。"})
                    return
                old_password = clean_text(data.get("old_password")) or ""
                new_password = validate_password(clean_text(data.get("new_password")))
                if not verify_password(old_password, db_user.password_hash):
                    raise ValueError("原密码不正确。")
                if verify_password(new_password, db_user.password_hash):
                    raise ValueError("新密码不能与原密码相同。")
                user_dao.update_password(db_user.uid, hash_password(new_password))
                for key, session in list(SESSIONS.items()):
                    if key != token and session.get("user", {}).get("id") == db_user.uid:
                        SESSIONS.pop(key, None)
                self.audit(
                    db,
                    current_user,
                    "password",
                    "users",
                    db_user.uid,
                    "修改本人密码",
                )
                self.send_json(200, {"success": True})
                return

            if len(parts) >= 2 and parts[1] == "announcements":
                self.handle_announcements(db, method, parts, query, current_user)
                return

            if role == "student":
                student_id = current_user.get("student_id")
                if method == "GET" and path == "/api/my/profile":
                    if not student_id:
                        self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                        return
                    student = StudentDAO(db).get_by_id(student_id)
                    if student is None:
                        self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                        return
                    self.send_json(200, {"student": serialize(student)})
                    return

                if method == "GET" and path == "/api/my/enrollments":
                    if not student_id:
                        self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                        return
                    result = EnrollmentDAO(db).query(
                        filters={"student_id": student_id},
                        page="1",
                        page_size="0",
                    )
                    self.send_json(
                        200,
                        {
                            "items": [serialize(item) for item in result["items"]],
                            "total": result["total"],
                        },
                    )
                    return

                if method == "GET" and path == "/api/my/transcript":
                    if not student_id:
                        self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                        return
                    transcript = TranscriptDAO(db).get_transcript(student_id)
                    if transcript is None:
                        self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                        return
                    self.send_json(200, transcript)
                    return

                if method == "GET" and path == "/api/my/transcript/export":
                    if not student_id:
                        self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                        return
                    transcript = TranscriptDAO(db).get_transcript(student_id)
                    if transcript is None:
                        self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                        return
                    headers, rows = build_transcript_export(transcript)
                    self.audit(
                        db,
                        current_user,
                        "export",
                        "transcripts",
                        student_id,
                        f"导出本人成绩单：{transcript['student']['name']}",
                    )
                    self.send_csv("my_transcript.csv", headers, rows)
                    return

                if method == "GET" and path == "/api/my/enrollment-window":
                    settings = SettingsDAO(db).get_window_settings()
                    self.send_json(200, evaluate_window(settings))
                    return

                if method == "GET" and path == "/api/my/available-courses":
                    if not student_id:
                        self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                        return
                    student = StudentDAO(db).get_by_id(student_id)
                    if student is None:
                        self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                        return
                    window = evaluate_window(SettingsDAO(db).get_window_settings())
                    courses = CourseDAO(db).list_available_for_student(student_id)
                    enrollments = EnrollmentDAO(db).query(
                        filters={
                            "student_id": student_id,
                            "semester": window["semester"],
                        },
                        page="1",
                        page_size="0",
                    )
                    enrolled_map = {item.course_id: item for item in enrollments["items"] if item.status != "已退课"}
                    items = []
                    for course in courses:
                        data = serialize(course)
                        enrollment = enrolled_map.get(course.cid)
                        data["enrolled"] = enrollment is not None
                        data["enrollment_id"] = enrollment.eid if enrollment else None
                        data["enrollment_status"] = enrollment.status if enrollment else None
                        items.append(data)
                    self.send_json(
                        200,
                        {
                            "items": items,
                            "total": len(items),
                            "window": window,
                            "student_status": student.status,
                        },
                    )
                    return

                if method == "POST" and path == "/api/my/enrollments":
                    if not student_id:
                        self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                        return
                    data = self.read_json()
                    window = evaluate_window(SettingsDAO(db).get_window_settings())
                    if not window["open"]:
                        raise ValueError(window["message"])
                    course_id = parse_int(data.get("course_id"), "课程")
                    student = StudentDAO(db).get_by_id(student_id)
                    if student is None:
                        self.send_json(404, {"error": "绑定的学生档案不存在，请联系管理员。"})
                        return
                    course = CourseDAO(db).get_by_id(course_id)
                    if course is None:
                        raise ValueError("课程不存在，请刷新后重试。")
                    validate_enrollment_course(db, student_id, course_id)

                    dao = EnrollmentDAO(db)
                    existing = dao.get_by_student_course_semester(student_id, course_id, window["semester"])
                    if existing is not None and existing.status != "已退课":
                        raise ValueError("本学期已经选过该课程，不能重复选课。")
                    if existing is not None:
                        existing.status = "已选课"
                        existing.usual_score = None
                        existing.exam_score = None
                        existing.final_score = None
                        dao.update(existing)
                        enrollment_id = existing.eid
                    else:
                        enrollment = Enrollment(
                            student_id=student_id,
                            course_id=course_id,
                            semester=window["semester"],
                            status="已选课",
                        )
                        dao.add(enrollment)
                        enrollment_id = enrollment.eid

                    self.audit(
                        db,
                        current_user,
                        "create",
                        "enrollments",
                        enrollment_id,
                        f"学生自助选课：{course.course_name}（{window['semester']}）",
                    )
                    self.send_json(
                        201,
                        {
                            "success": True,
                            "id": enrollment_id,
                            "semester": window["semester"],
                        },
                    )
                    return

                if method == "DELETE" and len(parts) >= 4 and parts[2] == "enrollments":
                    if not student_id:
                        self.send_json(403, {"error": "当前学生账号未绑定学生档案，请联系管理员。"})
                        return
                    enrollment_id = parse_int(parts[3], "选课记录编号")
                    window = evaluate_window(SettingsDAO(db).get_window_settings())
                    if not window["open"]:
                        raise ValueError(window["message"])
                    dao = EnrollmentDAO(db)
                    existing = dao.get_by_id(enrollment_id)
                    if existing is None or existing.student_id != student_id:
                        self.send_json(404, {"error": "选课记录不存在。"})
                        return
                    if existing.status != "已选课":
                        raise ValueError("只有“已选课”状态的记录可以退课。")
                    if (
                        existing.usual_score is not None
                        or existing.exam_score is not None
                        or existing.final_score is not None
                    ):
                        raise ValueError("已录入成绩的课程不能退课，请联系任课教师或管理员。")
                    dao.delete_by_id(enrollment_id)
                    course_label = existing.course_name or f"编号 {existing.course_id}"
                    self.audit(
                        db,
                        current_user,
                        "delete",
                        "enrollments",
                        enrollment_id,
                        f"学生自助退课：{course_label}（{existing.semester}）",
                    )
                    self.send_json(200, {"success": True, "rows": 1})
                    return

                self.send_json(
                    403,
                    {
                        "error": "学生账号只能访问本人信息、选课和成绩接口。",
                    },
                )
                return

            if method == "POST" and path == "/api/mock/seed":
                if role != "admin":
                    self.send_json(403, {"error": "只有管理员可以生成模拟数据。"})
                    return
                result = seed_mock_data(db, count=100)
                self.audit(
                    db,
                    current_user,
                    "seed",
                    "students",
                    None,
                    "生成模拟数据：新增学生 "
                    f"{result.get('students_created', 0)} 名、"
                    f"选课 {result.get('enrollments_created', 0)} 条",
                )
                self.send_json(200, result)
                return

            if len(parts) >= 2 and parts[1] == "users":
                if role != "admin":
                    self.send_json(403, {"error": "只有管理员可以管理用户账号。"})
                    return
                self.handle_users(db, method, parts, query, current_user, token)
                return

            if len(parts) >= 2 and parts[1] == "audit-logs":
                if method != "GET":
                    self.send_json(405, {"error": "操作日志仅支持查询。"})
                    return
                if role != "admin":
                    self.send_json(403, {"error": "只有管理员可以查看操作日志。"})
                    return
                if len(parts) >= 3 and parts[2] == "export":
                    self.handle_audit_export(db, query, current_user)
                    return
                self.handle_audit_logs(db, query)
                return

            if len(parts) >= 2 and parts[1] == "enrollment-settings":
                if role != "admin":
                    self.send_json(403, {"error": "只有管理员可以配置选课时间窗。"})
                    return
                if method == "GET":
                    settings = SettingsDAO(db).get_window_settings()
                    self.send_json(
                        200,
                        {
                            "settings": settings,
                            "window": evaluate_window(settings),
                        },
                    )
                    return
                if method == "PUT":
                    data = self.read_json()
                    settings = SettingsDAO(db).set_window_settings(data)
                    self.audit(
                        db,
                        current_user,
                        "update",
                        "settings",
                        None,
                        "更新选课时间窗："
                        f"{'开放' if settings['enrollment_open'] == '1' else '关闭'}，"
                        f"学期 {settings['enrollment_semester'] or '默认'}",
                    )
                    self.send_json(
                        200,
                        {
                            "success": True,
                            "settings": settings,
                            "window": evaluate_window(settings),
                        },
                    )
                    return
                self.send_json(405, {"error": "不支持的请求方法。"})
                return

            teacher_class_ids = get_teacher_class_ids(db, current_user)
            teacher_scope_conditions = None
            if role == "teacher":
                if teacher_class_ids:
                    student_condition, student_params = build_in_condition("s.class_id", teacher_class_ids)
                    teacher_scope_conditions = [(student_condition, student_params)]
                else:
                    teacher_scope_conditions = []

            if len(parts) >= 4 and parts[1] == "teachers" and parts[3] == "classes":
                if role != "admin":
                    self.send_json(403, {"error": "只有管理员可以分配教师班级。"})
                    return
                teacher_id = parse_int(parts[2], "教师编号")
                self.handle_teacher_classes(db, method, teacher_id, current_user=current_user)
                return

            if method != "GET":
                if role not in ("admin", "teacher"):
                    self.send_json(
                        403,
                        {
                            "error": "当前账号为只读角色，不能执行新增、修改或删除操作。",
                        },
                    )
                    return
                if role == "teacher":
                    write_resource = parts[1] if len(parts) >= 2 else ""
                    is_scoped_item_write = write_resource in TEACHER_WRITABLE_RESOURCES and method in (
                        "POST",
                        "PUT",
                        "DELETE",
                    )
                    if not is_scoped_item_write:
                        self.send_json(
                            403,
                            {
                                "error": "教师只能维护授权班级的学生与选课成绩。",
                            },
                        )
                        return

            if method == "GET" and path.startswith("/api/export/"):
                resource = parts[2] if len(parts) > 2 else ""
                if resource not in RESOURCE_DAO:
                    raise ValueError("不支持导出该模块。")
                if role == "teacher" and resource not in TEACHER_WRITABLE_RESOURCES:
                    self.send_json(403, {"error": "教师不能导出该模块。"})
                    return
                export_conditions = None
                if role == "teacher":
                    if not teacher_class_ids:
                        export_conditions = [("1 = 0", [])]
                    elif resource in ("students", "enrollments"):
                        condition, params = build_in_condition("s.class_id", teacher_class_ids)
                        export_conditions = [(condition, params)]
                self.handle_export(
                    db,
                    resource,
                    query,
                    export_conditions,
                    current_user=current_user,
                )
                return

            if method == "POST" and path.startswith("/api/import/"):
                if role != "admin":
                    self.send_json(403, {"error": "只有管理员可以批量导入数据。"})
                    return
                resource = parts[2] if len(parts) > 2 else ""
                result = self.handle_import(db, resource)
                if not result.get("dry_run"):
                    self.audit(
                        db,
                        current_user,
                        "import",
                        resource,
                        None,
                        f"导入成功 {result['success_count']} 条，失败 {result['error_count']} 条",
                    )
                self.send_json(200, result)
                return

            if method == "GET" and path == "/api/stats":
                if role != "admin":
                    self.send_json(403, {"error": "教师账号暂不开放全校统计概览。"})
                    return
                self.send_json(200, StatsDAO(db).get_summary())
                return

            if method == "GET" and path == "/api/transcript":
                student_id_text = query.get("student_id", [""])[0].strip()
                if not student_id_text:
                    raise ValueError("请选择学生。")
                student_id = parse_int(student_id_text, "学生")
                if role == "teacher":
                    student = StudentDAO(db).get_by_id(student_id)
                    if student is None:
                        self.send_json(404, {"error": "学生不存在。"})
                        return
                    if student.class_id not in teacher_class_ids:
                        self.send_json(403, {"error": "不能查看未授权班级的成绩单。"})
                        return
                transcript = TranscriptDAO(db).get_transcript(student_id)
                if transcript is None:
                    self.send_json(404, {"error": "学生不存在。"})
                    return
                self.send_json(200, transcript)
                return

            if method == "GET" and path == "/api/transcript/export":
                student_id_text = query.get("student_id", [""])[0].strip()
                if not student_id_text:
                    raise ValueError("请选择学生。")
                student_id = parse_int(student_id_text, "学生")
                if role == "teacher":
                    student = StudentDAO(db).get_by_id(student_id)
                    if student is None:
                        self.send_json(404, {"error": "学生不存在。"})
                        return
                    if student.class_id not in teacher_class_ids:
                        self.send_json(403, {"error": "不能导出未授权班级的成绩单。"})
                        return
                transcript = TranscriptDAO(db).get_transcript(student_id)
                if transcript is None:
                    self.send_json(404, {"error": "学生不存在。"})
                    return
                headers, rows = build_transcript_export(transcript)
                self.audit(
                    db,
                    current_user,
                    "export",
                    "transcripts",
                    student_id,
                    f"导出成绩单：{transcript['student']['name']}",
                )
                self.send_csv("transcript.csv", headers, rows)
                return

            if len(parts) < 2:
                self.send_json(404, {"error": "接口路径不正确。"})
                return

            resource = parts[1]
            allowed_resources = set(RESOURCE_DAO) | {"options"}
            if resource not in allowed_resources:
                self.send_json(404, {"error": "不支持的数据模块。"})
                return

            if resource == "options" and method == "GET":
                class_dao = ClassDAO(db)
                student_dao = StudentDAO(db)
                class_items = class_dao.get_all()
                student_items = student_dao.get_all()
                if role == "teacher":
                    allowed_ids = set(teacher_class_ids or [])
                    class_items = [item for item in class_items if item.cid in allowed_ids]
                    student_items = [item for item in student_items if item.class_id in allowed_ids]
                self.send_json(
                    200,
                    {
                        "classes": [serialize(item) for item in class_items],
                        "students": [serialize(item) for item in student_items],
                        "courses": [serialize(item) for item in CourseDAO(db).get_all()],
                        "majors": [serialize(item) for item in MajorDAO(db).get_all()],
                        "teachers": ([serialize(item) for item in TeacherDAO(db).get_all()] if role == "admin" else []),
                    },
                )
                return

            if resource not in RESOURCE_DAO:
                self.send_json(405, {"error": "不支持的请求方法。"})
                return

            if role == "teacher" and resource == "teachers":
                self.send_json(403, {"error": "只有管理员可以管理教师档案。"})
                return

            dao_class = RESOURCE_DAO[resource]
            dao = dao_class(db)
            resource_id = None
            if len(parts) >= 3:
                try:
                    resource_id = int(parts[2])
                except ValueError:
                    self.send_json(400, {"error": "记录编号必须是整数。"})
                    return

            if method == "GET":
                keyword = query.get("keyword", [""])[0].strip()
                student_id_text = query.get("student_id", [""])[0].strip()

                if resource == "courses" and student_id_text:
                    student_id = parse_int(student_id_text, "学生")
                    student = StudentDAO(db).get_by_id(student_id)
                    if student is None:
                        raise ValueError("学生不存在。")
                    if role == "teacher" and student.class_id not in (teacher_class_ids or []):
                        self.send_json(403, {"error": "不能操作未授权班级学生的选课。"})
                        return
                    items = CourseDAO(db).list_available_for_student(student_id)
                    self.send_json(
                        200,
                        {
                            "items": [serialize(item) for item in items],
                            "total": len(items),
                            "page": 1,
                            "page_size": 0,
                        },
                    )
                    return

                list_conditions = None
                teacher_scoped_resources = TEACHER_WRITABLE_RESOURCES | {"classes"}
                if role == "teacher" and resource in teacher_scoped_resources:
                    if not teacher_class_ids:
                        self.send_json(
                            200,
                            {
                                "items": [],
                                "total": 0,
                                "page": 1,
                                "page_size": 0,
                            },
                        )
                        return
                    if resource == "classes":
                        condition, params = build_in_condition("c.id", teacher_class_ids)
                        list_conditions = [(condition, params)]
                    else:
                        list_conditions = teacher_scope_conditions

                result = dao.query(
                    keyword=keyword,
                    filters=extract_filters(resource, query),
                    sort=query.get("sort", [""])[0].strip() or None,
                    order=query.get("order", [""])[0].strip() or None,
                    page=query.get("page", ["1"])[0],
                    page_size=query.get("page_size", ["10"])[0],
                    extra_conditions=list_conditions,
                )
                self.send_json(
                    200,
                    {
                        "items": [serialize(item) for item in result["items"]],
                        "total": result["total"],
                        "page": result["page"],
                        "page_size": result["page_size"],
                    },
                )
                return

            if method == "POST" and resource_id is None:
                data = self.read_json()
                if role == "teacher":
                    allowed_ids = set(teacher_class_ids or [])
                    if resource == "students":
                        target_class_id = parse_optional_id(data.get("class_id"))
                        if target_class_id not in allowed_ids:
                            self.send_json(
                                403,
                                {
                                    "error": "只能在已授权班级中新增学生。",
                                },
                            )
                            return
                    elif resource == "enrollments":
                        target_student_id = parse_int(data.get("student_id"), "学生")
                        target_student = StudentDAO(db).get_by_id(target_student_id)
                        if target_student is None:
                            self.send_json(404, {"error": "学生不存在。"})
                            return
                        if target_student.class_id not in allowed_ids:
                            self.send_json(
                                403,
                                {
                                    "error": "只能为授权班级的学生安排选课和成绩。",
                                },
                            )
                            return

                validate_major_reference(db, resource, data)
                model = build_model(resource, data)

                if resource == "enrollments":
                    validate_enrollment_course(db, model.student_id, model.course_id)

                dao.add(model)
                model_id = get_model_id(model)
                self.audit(
                    db,
                    current_user,
                    "create",
                    resource,
                    model_id,
                    f"新增{RESOURCE_LABELS.get(resource, resource)}：{describe_model(model)}",
                )
                self.send_json(
                    201,
                    {
                        "success": True,
                        "id": model_id,
                    },
                )
                return

            if method == "PUT" and resource_id is not None:
                data = self.read_json()
                if resource == "enrollments":
                    existing = dao.get_by_id(resource_id)
                    if existing is None:
                        self.send_json(404, {"error": "记录不存在或已被删除。"})
                        return
                    if clean_text(data.get("student_id")) is None:
                        data["student_id"] = existing.student_id
                    if clean_text(data.get("course_id")) is None:
                        data["course_id"] = existing.course_id

                if role == "teacher":
                    allowed_ids = set(teacher_class_ids or [])
                    if resource == "students":
                        existing_student = StudentDAO(db).get_by_id(resource_id)
                        if existing_student is None:
                            self.send_json(404, {"error": "学生不存在或已被删除。"})
                            return
                        new_class_id = parse_optional_id(data.get("class_id"))
                        if existing_student.class_id not in allowed_ids or new_class_id not in allowed_ids:
                            self.send_json(
                                403,
                                {
                                    "error": "只能在已授权班级范围内调整学生信息。",
                                },
                            )
                            return
                    elif resource == "enrollments":
                        if existing is None:
                            self.send_json(404, {"error": "选课记录不存在或已被删除。"})
                            return
                        target_student = StudentDAO(db).get_by_id(existing.student_id)
                        if target_student is None or target_student.class_id not in allowed_ids:
                            self.send_json(
                                403,
                                {
                                    "error": "只能维护授权班级学生的选课和成绩。",
                                },
                            )
                            return

                validate_major_reference(db, resource, data)
                model = build_model(resource, data, resource_id)
                row_count = dao.update(model)
                if row_count == 0:
                    self.send_json(404, {"error": "记录不存在或已被删除。"})
                    return
                self.audit(
                    db,
                    current_user,
                    "update",
                    resource,
                    resource_id,
                    f"修改{RESOURCE_LABELS.get(resource, resource)}：{describe_model(model)}",
                )
                self.send_json(200, {"success": True, "rows": row_count})
                return

            if method == "DELETE" and resource_id is not None:
                if role == "teacher":
                    allowed_ids = set(teacher_class_ids or [])
                    if resource == "students":
                        existing_student = dao.get_by_id(resource_id)
                        if existing_student is None:
                            self.send_json(404, {"error": "学生不存在或已被删除。"})
                            return
                        if existing_student.class_id not in allowed_ids:
                            self.send_json(403, {"error": "不能删除未授权班级的学生。"})
                            return
                    elif resource == "enrollments":
                        existing_enrollment = dao.get_by_id(resource_id)
                        if existing_enrollment is None:
                            self.send_json(404, {"error": "选课记录不存在或已被删除。"})
                            return
                        target_student = StudentDAO(db).get_by_id(existing_enrollment.student_id)
                        if target_student is None or target_student.class_id not in allowed_ids:
                            self.send_json(
                                403,
                                {
                                    "error": "不能删除未授权班级学生的选课记录。",
                                },
                            )
                            return

                row_count = dao.delete_by_id(resource_id)
                if row_count == 0:
                    self.send_json(404, {"error": "记录不存在或已被删除。"})
                    return
                self.audit(
                    db,
                    current_user,
                    "delete",
                    resource,
                    resource_id,
                    f"删除{RESOURCE_LABELS.get(resource, resource)}（编号 {resource_id}）",
                )
                self.send_json(200, {"success": True, "rows": row_count})
                return

            self.send_json(405, {"error": "不支持的请求方法。"})

        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
        except OperationalError as exc:
            code = exc.args[0] if exc.args else None
            if code in (1045, 1044):
                self.send_json(
                    401,
                    {
                        "error": "MySQL 用户名或密码错误，或该账号没有数据库访问权限。",
                    },
                )
            elif code == 2003:
                self.send_json(
                    503,
                    {
                        "error": "无法连接 MySQL 服务，请确认 MySQL 已启动。",
                    },
                )
            elif code == 1644:
                message = exc.args[1] if len(exc.args) > 1 else "操作被业务规则拒绝。"
                self.send_json(400, {"error": message})
            elif code in (3819, 4025):
                self.send_json(
                    400,
                    {
                        "error": "数据不符合字段约束（如年龄、学分、成绩范围或状态取值），请检查后重试。",
                    },
                )
            else:
                self.send_json(500, {"error": f"数据库连接失败：{exc}"})
        except IntegrityError as exc:
            self.send_json(409, {"error": friendly_db_error(exc)})
        except DataError as exc:
            self.send_json(400, {"error": friendly_db_error(exc)})
        except Exception as exc:
            traceback.print_exc()
            self.send_json(500, {"error": f"服务器处理失败：{exc}"})


class WebServer(ThreadingHTTPServer):
    """禁止 Windows 上多个进程复用同一端口，避免请求落到旧版本进程。"""

    allow_reuse_address = False
    daemon_threads = True


def find_available_port(start_port=8000, max_try=10):
    """从 8000 开始寻找可用端口。"""
    for offset in range(max_try):
        port = start_port + offset
        try:
            server = WebServer(("127.0.0.1", port), WebRequestHandler)
            return server, port
        except OSError:
            continue
    raise RuntimeError("8000 到 8009 端口均被占用，请关闭占用程序后重试。")


def main():
    host = "127.0.0.1"
    preferred_port = int(os.getenv("PORT", "8000"))
    httpd, port = find_available_port(preferred_port)
    url = f"http://{host}:{port}"

    print("=" * 56)
    print("教务管理系统 Web Demo 已启动")
    print(f"访问地址：{url}")
    print("按 Ctrl+C 可停止服务。")
    print("=" * 56)

    if os.getenv("OPEN_BROWSER", "1") != "0":
        webbrowser.open(url)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
