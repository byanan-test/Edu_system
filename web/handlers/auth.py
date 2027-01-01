"""Web 层认证接口：登录、退出、当前用户与修改本人密码。"""

from datetime import datetime

from dao.user_dao import UserDAO
from db_config import DB_NAME
from password_utils import hash_password, verify_password
from web.app_db import resolve_database
from web.sessions import create_session, drop_session, drop_user_sessions
from web.web_helpers import clean_text, user_to_dict, validate_password
from web.web_security import LoginRateLimiter, login_ip_rate_key, login_rate_key

LOGIN_LIMITER = LoginRateLimiter(
    max_attempts=5,
    window_seconds=300,
    lock_seconds=300,
)
# 同一来源 IP 在窗口期内针对不同账号的失败次数总上限，防止换账号撞库绕过单账号锁定
LOGIN_IP_LIMITER = LoginRateLimiter(
    max_attempts=20,
    window_seconds=300,
    lock_seconds=300,
)

DEFAULT_ADMIN_PASSWORD = "admin123"


def default_admin_password_in_use(db):
    """判断管理员账号是否仍在使用文档中的默认初始密码。"""
    try:
        user = UserDAO(db).get_by_username("admin")
    except Exception:
        return False
    if user is None:
        return False
    return verify_password(DEFAULT_ADMIN_PASSWORD, user.password_hash)


class AuthMixin:
    """登录态相关接口；由 WebRequestHandler 组合使用。"""

    def api_login(self, ctx):
        """登录：只校验应用账号与密码；MySQL 连接由服务端启动时按配置建立。"""
        data = self.read_json()
        username = clean_text(data.get("username"))
        password = clean_text(data.get("password"))
        if not username or not password:
            raise ValueError("请输入用户名和密码。")

        # 数据库连接来自服务端共享实例，登录请求里不接受也不传递 MySQL 凭据
        db = resolve_database(self)
        if db is None:
            self.send_json(
                503,
                {"error": "数据库尚未就绪，请检查服务端的 MySQL 配置后重启服务。"},
            )
            return

        ip = self.client_address[0] if self.client_address else ""
        LOGIN_LIMITER.prune()
        LOGIN_IP_LIMITER.prune()
        rate_key = login_rate_key(ip, username)
        ip_key = login_ip_rate_key(ip)
        retry_after = max(LOGIN_LIMITER.retry_after(rate_key), LOGIN_IP_LIMITER.retry_after(ip_key))
        if retry_after > 0:
            # 被限流拒绝的请求同样留痕，便于在审计日志中发现暴力破解
            self.audit(
                db,
                None,
                "login_blocked",
                "users",
                None,
                f"登录失败次数过多，已拒绝请求（IP：{ip}）",
                status="failed",
                username=username,
                role="",
            )
            self.send_json(
                429,
                {
                    "error": f"登录失败次数过多，请 {retry_after} 秒后重试。",
                },
            )
            return

        user_dao = UserDAO(db)
        user = user_dao.get_by_username(username)
        if user is None or not verify_password(password, user.password_hash):
            locked = LOGIN_LIMITER.record_failure(rate_key)
            ip_locked = LOGIN_IP_LIMITER.record_failure(ip_key)
            locked = locked or ip_locked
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
            raise ValueError(f"登录账号或密码错误{hint}。")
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
        LOGIN_IP_LIMITER.reset(ip_key)
        user_dao.record_login(user.uid)
        user.last_login_at = datetime.now().replace(microsecond=0)

        token = create_session(user_to_dict(user))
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
                "tables": db.list_tables(),
                "user": user_to_dict(user),
            },
        )

    def api_logout(self, ctx):
        """退出登录并销毁当前会话。"""
        self.audit(
            ctx.db,
            ctx.user,
            "logout",
            "users",
            ctx.user.get("id"),
            "退出登录",
        )
        drop_session(ctx.token)
        self.send_json(200, {"success": True})

    def api_me(self, ctx):
        """返回当前登录用户信息。"""
        self.send_json(200, {"user": ctx.user})

    def api_change_password(self, ctx):
        """修改本人密码；成功后使该账号的其他会话失效。"""
        data = self.read_json()
        current_user = ctx.user
        user_dao = UserDAO(ctx.db)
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
        drop_user_sessions(db_user.uid, keep_token=ctx.token)
        self.audit(
            ctx.db,
            current_user,
            "password",
            "users",
            db_user.uid,
            "修改本人密码",
        )
        self.send_json(200, {"success": True})
