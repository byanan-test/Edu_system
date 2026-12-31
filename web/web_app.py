"""教务管理系统 Web Demo 后端入口。

使用 Python 标准库提供 HTTP 服务，复用已有 DAO 和 MySQL 表结构。
API 接口的路径、方法与角色策略集中声明在 web/routing.py 的 ROUTES 路由表中；
本模块只负责：静态页面响应、按路由表分发请求、异常到 HTTP 状态码的映射以及服务启动。
各领域处理函数位于 web/handlers/ 下的 Mixin，公共校验、会话、权限与序列化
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
from web.constants import RESOURCE_DAO, RESOURCE_LABELS, TEACHER_WRITABLE_RESOURCES
from web.handlers.announcements import AnnouncementsMixin
from web.handlers.auth import LOGIN_LIMITER, AuthMixin
from web.handlers.base import WEB_DIR, BaseHandler
from web.handlers.resources import ResourcesMixin
from web.handlers.student import StudentPortalMixin
from web.handlers.system import SystemMixin
from web.handlers.transfer import TransferMixin
from web.handlers.users import UsersMixin
from web.permissions import get_teacher_class_ids
from web.routing import RequestContext, find_public_route, match_route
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

# 静态页面与资源：路径 -> (web/ 下的文件名, Content-Type)
STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


class WebRequestHandler(
    AuthMixin,
    SystemMixin,
    StudentPortalMixin,
    UsersMixin,
    AnnouncementsMixin,
    TransferMixin,
    ResourcesMixin,
    BaseHandler,
):
    """处理静态页面和 JSON API 请求；API 分发由 web.routing.ROUTES 路由表驱动。"""

    def do_GET(self):
        parsed = urlparse(self.path)
        static = STATIC_ROUTES.get(parsed.path)
        if static is not None:
            self.send_static_file(*static)
            return
        if parsed.path.startswith("/api/"):
            self.handle_api("GET", parsed.path, parse_qs(parsed.query))
            return
        self.send_json(404, {"error": "接口或页面不存在。"})

    def do_POST(self):
        self.dispatch_bodyless("POST")

    def do_PUT(self):
        self.dispatch_bodyless("PUT")

    def do_DELETE(self):
        self.dispatch_bodyless("DELETE")

    def dispatch_bodyless(self, method):
        """POST/PUT/DELETE 没有查询参数，统一交给 handle_api。"""
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            self.handle_api(method, path, {})
        else:
            self.send_json(404, {"error": "接口不存在。"})

    def handle_api(self, method, path, query):
        """建立请求上下文、按路由表分发，并统一把异常映射为 HTTP 状态码。"""
        parts = tuple(part for part in path.split("/") if part)
        ctx = RequestContext(method, path, parts, query)
        try:
            self._dispatch(ctx)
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

    def _dispatch(self, ctx):
        """按路由表找到处理函数并调用；只有公开路由无需登录即可访问。"""
        route, params = find_public_route(ctx.method, ctx.path)
        if route is None:
            token, session = self.get_session()
            if session is None:
                self.send_json(401, {"error": "登录已失效或会话已过期，请重新登录。"})
                return
            ctx.attach_session(token, session)
            route, params = match_route(ctx.method, ctx.path, ctx.role)
            if route is None:
                self.send_json(404, {"error": "接口不存在。"})
                return
            if route.roles is not None and ctx.role not in route.roles:
                self.send_json(403, {"error": route.forbidden})
                return
        getattr(self, route.handler)(ctx, **params)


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
