"""Web 请求处理基础设施：响应输出、JSON 解析、会话读取与审计写入。"""

import csv
import io
import json
import os
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler

from csv_transfer import sanitize_csv_cell
from dao.audit_dao import AuditDAO
from models.audit_log import AuditLog
from web.sessions import resolve_session
from web.static_assets import load_static
from web.web_security import MAX_JSON_BODY_BYTES, SECURITY_HEADERS

# 静态资源（index.html / app.js / styles.css）位于 web/ 目录
WEB_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 响应前最多丢弃的未读请求体字节数，防止恶意超大请求拖住线程
_MAX_DRAIN_BYTES = 1024 * 1024


class BaseHandler(BaseHTTPRequestHandler):
    """静态页面与 JSON API 共用的基础处理器。"""

    server_version = "StudentCMSWeb/2.0"

    # 进程共享的 DatabaseManager，由服务启动时注入（见 web/app_db.py 与 web/web_app.py）
    database = None

    def __init__(self, *args, **kwargs):
        self._body_read = False
        super().__init__(*args, **kwargs)

    def log_message(self, fmt, *args):
        """简化控制台访问日志。"""
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def parse_request(self):
        """记录请求开始时间，供访问日志输出耗时。"""
        self._request_started_at = time.perf_counter()
        return super().parse_request()

    def log_request(self, code="-", size="-"):
        """访问日志在标准格式后附加本次请求耗时（毫秒）。"""
        if isinstance(code, HTTPStatus):
            code = code.value
        elapsed = ""
        started_at = getattr(self, "_request_started_at", None)
        if started_at is not None:
            elapsed = f" {int((time.perf_counter() - started_at) * 1000)}ms"
        self.log_message('"%s" %s %s%s', self.requestline, str(code), str(size), elapsed)

    def _discard_unread_body(self):
        """响应前丢弃尚未读取的请求体。

        POST 请求若在读取请求体前就返回 401/403/400 等响应，残留的请求体会让
        Windows 在关闭连接时发出 RST，客户端可能读不到已写出的响应。
        """
        if self._body_read:
            return
        self._body_read = True
        raw_length = self.headers.get("Content-Length")
        if not raw_length:
            return
        try:
            length = int(raw_length)
        except (TypeError, ValueError):
            return
        if length <= 0 or length > _MAX_DRAIN_BYTES:
            return
        try:
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass

    def end_headers(self):
        """统一附加安全响应头。"""
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def send_json(self, status_code, payload):
        self._discard_unread_body()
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

    def send_static_file(self, file_name, content_type, request_version=None):
        """输出静态文件；HTML 注入当前资源版本号，CSS/JS 按版本号决定缓存策略。"""
        body, cache_control = load_static(file_name, request_version, WEB_DIR)
        if body is None:
            self.send_json(404, {"error": "静态文件不存在。"})
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.end_headers()
        self.wfile.write(body)

    def send_csv(self, filename, headers, rows):
        """把表头与行数据写成带 BOM 的 UTF-8 CSV 附件响应；单元格做公式注入转义。"""
        self._discard_unread_body()
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([sanitize_csv_cell(value) for value in headers])
        for row in rows:
            writer.writerow([sanitize_csv_cell(value) for value in row])
        body = ("\ufeff" + buffer.getvalue()).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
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
            self._body_read = True
            return {}
        raw = self.rfile.read(length)
        self._body_read = True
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

        session = resolve_session(token)
        if session is None:
            return None, None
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
