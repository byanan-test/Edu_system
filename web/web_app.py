"""教务管理系统 Web Demo 后端入口。

使用 Python 标准库提供 HTTP 服务，复用已有 DAO 和 MySQL 表结构。
本模块只负责：路由分发、静态页面响应、异常到 HTTP 状态码的映射以及服务启动；
各领域接口已拆分到 web/handlers/ 下的 Mixin，公共校验、会话、权限与序列化
辅助分别位于 web_helpers / sessions / permissions / validators。
"""

import os
import sys
import traceback
import webbrowser
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# 本文件位于 web/ 子包内：直接运行（python web/web_app.py）时，
# 把项目根目录加入模块搜索路径，才能导入 dao / models / database 等顶层模块。
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from pymysql.err import DataError, IntegrityError, OperationalError

from csv_transfer import (
    build_course_import_payload,
    build_export_rows,
    build_student_import_payload,
)
from db_config import DB_CONFIG, DB_NAME
from web.constants import RESOURCE_DAO, RESOURCE_LABELS, TEACHER_WRITABLE_RESOURCES
from web.handlers.announcements import AnnouncementsMixin
from web.handlers.auth import LOGIN_LIMITER, AuthMixin
from web.handlers.base import WEB_DIR, BaseHandler
from web.handlers.resources import ResourcesMixin
from web.handlers.student import StudentPortalMixin
from web.handlers.transfer import TransferMixin
from web.handlers.users import UsersMixin
from web.permissions import get_teacher_class_ids
from web.sessions import (
    SESSIONS,
    SESSION_TTL,
    cleanup_sessions,
    create_session,
    drop_session,
    drop_user_sessions,
    refresh_user_sessions,
    resolve_session,
)
from web.web_helpers import (
    announcement_to_dict,
    audit_to_dict,
    build_announcement,
    build_in_condition,
    build_model,
    clean_text,
    describe_model,
    extract_filters,
    friendly_db_error,
    get_model_id,
    parse_int,
    parse_optional_id,
    require_text,
    serialize,
    user_to_dict,
    validate_password,
)
from web.web_security import MAX_JSON_BODY_BYTES

# 兼容旧导入路径：以下符号历史上可直接从 web.web_app 引用
__all__ = [
    "LOGIN_LIMITER",
    "MAX_JSON_BODY_BYTES",
    "RESOURCE_DAO",
    "RESOURCE_LABELS",
    "SESSIONS",
    "SESSION_TTL",
    "TEACHER_WRITABLE_RESOURCES",
    "WEB_DIR",
    "WebRequestHandler",
    "WebServer",
    "announcement_to_dict",
    "audit_to_dict",
    "build_announcement",
    "build_course_import_payload",
    "build_export_rows",
    "build_in_condition",
    "build_model",
    "build_student_import_payload",
    "clean_text",
    "cleanup_sessions",
    "create_session",
    "describe_model",
    "drop_session",
    "drop_user_sessions",
    "extract_filters",
    "find_available_port",
    "friendly_db_error",
    "get_model_id",
    "get_teacher_class_ids",
    "main",
    "parse_int",
    "parse_optional_id",
    "refresh_user_sessions",
    "require_text",
    "resolve_session",
    "serialize",
    "user_to_dict",
    "validate_password",
]


class WebRequestHandler(
    AuthMixin,
    StudentPortalMixin,
    UsersMixin,
    AnnouncementsMixin,
    TransferMixin,
    ResourcesMixin,
    BaseHandler,
):
    """处理静态页面和 JSON API 请求；各领域接口由 Mixin 提供。"""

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
                self.api_login()
                return

            token, session = self.get_session()
            if session is None:
                self.send_json(401, {"error": "登录已失效或会话已过期，请重新登录。"})
                return

            db = session["db"]
            current_user = session["user"]
            role = current_user.get("role")

            if method == "POST" and path == "/api/logout":
                self.api_logout(db, current_user, token)
                return

            if method == "GET" and path == "/api/me":
                self.api_me(current_user)
                return

            if method == "POST" and path == "/api/my/password":
                self.api_change_password(db, current_user, token)
                return

            if len(parts) >= 2 and parts[1] == "announcements":
                self.handle_announcements(db, method, parts, query, current_user)
                return

            if role == "student":
                self.handle_student_api(db, method, path, parts, query, current_user)
                return

            if method == "POST" and path == "/api/mock/seed":
                self.handle_mock_seed(db, current_user)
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
                self.handle_enrollment_settings(db, method, current_user)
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
                self.handle_stats(db, current_user)
                return

            if method == "GET" and path == "/api/transcript":
                self.handle_transcript(db, query, current_user, role, teacher_class_ids)
                return

            if method == "GET" and path == "/api/transcript/export":
                self.handle_transcript_export(db, query, current_user, role, teacher_class_ids)
                return

            self.handle_resource_crud(
                db,
                method,
                query,
                parts,
                current_user,
                role,
                teacher_class_ids,
                teacher_scope_conditions,
            )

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
