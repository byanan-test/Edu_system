"""教务管理系统 Web Demo 后端入口。

使用 Python 标准库提供 HTTP 服务，复用已有 DAO 和 MySQL 表结构。
API 接口的路径、方法与角色策略集中声明在 web/routing.py 的 ROUTES 路由表中；
本模块只负责：静态页面响应、按路由表分发请求、异常到 HTTP 状态码的映射以及服务启动。
各领域处理函数位于 web/handlers/ 下的 Mixin，公共校验、会话、权限与序列化
辅助分别位于 web_helpers / sessions / permissions / validators。
"""

import os
import signal
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# 本文件位于 web/ 子包内：直接运行（python web/web_app.py）时，
# 把项目根目录加入模块搜索路径，才能导入 dao / models / database 等顶层模块。
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from pymysql.err import MySQLError, OperationalError

from csv_transfer import (
    build_course_import_payload,
    build_export_rows,
    build_student_import_payload,
)
from db_config import DB_CONFIG, DB_NAME
from web.app_db import open_database
from web.constants import RESOURCE_DAO, RESOURCE_LABELS, TEACHER_WRITABLE_RESOURCES
from web.dispatch import dispatch_api
from web.handlers.announcements import AnnouncementsMixin
from web.handlers.auth import LOGIN_LIMITER, AuthMixin, default_admin_password_in_use
from web.handlers.base import WEB_DIR, BaseHandler
from web.handlers.resources import ResourcesMixin
from web.handlers.student import StudentPortalMixin
from web.handlers.system import SystemMixin
from web.handlers.teaching import TeachingMixin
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
    "dispatch_api",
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
    "/boot.js": ("boot.js", "application/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
}


class WebRequestHandler(
    AuthMixin,
    SystemMixin,
    StudentPortalMixin,
    TeachingMixin,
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
            request_version = parse_qs(parsed.query).get("v", [""])[0]
            self.send_static_file(*static, request_version=request_version)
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
        """按路由表分发 API 请求；核心逻辑见 web.dispatch.dispatch_api。"""
        dispatch_api(self, method, path, query)


class WebServer(ThreadingHTTPServer):
    """禁止 Windows 上多个进程复用同一端口，避免请求落到旧版本进程。"""

    allow_reuse_address = False
    daemon_threads = True


def find_available_port(start_port=8000, max_try=10, host="127.0.0.1"):
    """从 start_port 开始寻找可用端口。"""
    for offset in range(max_try):
        port = start_port + offset
        try:
            server = WebServer((host, port), WebRequestHandler)
            return server, port
        except OSError:
            continue
    last_port = start_port + max_try - 1
    raise RuntimeError(
        f"{start_port} 到 {last_port} 端口均被占用，请关闭占用程序或通过环境变量 PORT 指定其它端口后重试。"
    )


def resolve_port(default=8000):
    """读取 PORT 环境变量；缺省或取值非法时回退到默认端口。"""
    raw = os.getenv("PORT")
    if raw is None or not str(raw).strip():
        return default
    try:
        port = int(str(raw).strip())
    except ValueError:
        print(f"PORT 配置不是有效整数（{raw}），已改用默认端口 {default}。")
        return default
    if not 1 <= port <= 65535:
        print(f"PORT 配置超出范围（{raw}），已改用默认端口 {default}。")
        return default
    return port


def graceful_shutdown(httpd):
    """从独立线程触发服务器停止。

    socketserver.shutdown() 必须与 serve_forever() 不在同一线程执行，否则互相等待；
    信号处理函数运行在主线程，因此这里另起线程并返回它。
    """
    thread = threading.Thread(target=httpd.shutdown, name="graceful-shutdown", daemon=True)
    thread.start()
    return thread


def install_shutdown_handlers(httpd):
    """把 SIGTERM / SIGINT 转为优雅停机（docker stop 发送 SIGTERM），返回已安装的信号名。"""

    def _handle_signal(signum, frame):
        graceful_shutdown(httpd)

    installed = []
    for name in ("SIGTERM", "SIGINT"):
        signum = getattr(signal, name, None)
        if signum is None:
            continue
        try:
            signal.signal(signum, _handle_signal)
        except (ValueError, OSError):
            # 非主线程或平台不支持时保持默认行为
            continue
        installed.append(name)
    return installed


def _prepare_database():
    """启动时按服务端配置连接并初始化数据库；失败时给出可操作提示并退出。"""
    try:
        return open_database()
    except OperationalError as exc:
        code = exc.args[0] if exc.args else None
        if code in (1044, 1045):
            message = (
                "MySQL 登录失败：账号或密码错误，或该账号没有权限。"
                "请检查 MYSQL_USER / MYSQL_PASSWORD 环境变量或 db_secret.json。"
            )
        elif code == 2003:
            message = f"无法连接 MySQL（{DB_CONFIG['host']}:{DB_CONFIG['port']}），请确认 MySQL 服务已启动。"
        else:
            message = "数据库连接或操作失败，请检查 MySQL 服务状态与账号权限后重试。"
        print(message)
        sys.exit(1)
    except (MySQLError, RuntimeError) as exc:
        print(f"数据库初始化失败：{exc}")
        sys.exit(1)


def main():
    # 本机默认只监听回环地址；容器或服务器部署时通过 HOST=0.0.0.0 对外提供服务。
    host = os.getenv("HOST", "127.0.0.1")
    # 数据库连接在服务启动时由服务端统一建立；此后登录只校验应用账号
    database = _prepare_database()
    WebRequestHandler.database = database
    preferred_port = resolve_port()
    httpd, port = find_available_port(preferred_port, host=host)
    url = f"http://{host}:{port}"

    print("=" * 56)
    print("教务管理系统 Web Demo 已启动")
    print(f"数据库已就绪：{DB_CONFIG['user']}@{DB_CONFIG['host']}:{DB_CONFIG['port']} / {DB_NAME}")
    print(f"访问地址：{url}")
    if default_admin_password_in_use(database):
        print("安全提示：管理员 admin 仍在使用默认密码 admin123，请登录后尽快修改密码。")
    print("按 Ctrl+C 可停止服务。")
    print("=" * 56)

    if os.getenv("OPEN_BROWSER", "1") != "0":
        webbrowser.open(url)

    install_shutdown_handlers(httpd)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        database.close_pool()
        print("\n服务已停止。")


if __name__ == "__main__":
    main()
