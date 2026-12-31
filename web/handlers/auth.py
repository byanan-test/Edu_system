"""Web 层认证接口：登录、退出、当前用户与修改本人密码。"""

from datetime import datetime

from dao.user_dao import UserDAO
from database import DatabaseManager
from db_config import DB_CONFIG, DB_NAME
from password_utils import hash_password, verify_password
from web.sessions import create_session, drop_session, drop_user_sessions
from web.web_helpers import clean_text, user_to_dict, validate_password
from web.web_security import LoginRateLimiter, login_rate_key

LOGIN_LIMITER = LoginRateLimiter(
    max_attempts=5,
    window_seconds=300,
    lock_seconds=300,
)


class AuthMixin:
    """登录态相关接口；由 WebRequestHandler 组合使用。"""

    def api_login(self):
        """登录：校验 MySQL 连接密码与应用账号密码，成功后创建内存会话。"""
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

        token = create_session(db, config, user_to_dict(user))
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

    def api_logout(self, db, current_user, token):
        """退出登录并销毁当前会话。"""
        self.audit(
            db,
            current_user,
            "logout",
            "users",
            current_user.get("id"),
            "退出登录",
        )
        drop_session(token)
        self.send_json(200, {"success": True})

    def api_me(self, current_user):
        """返回当前登录用户信息。"""
        self.send_json(200, {"user": current_user})

    def api_change_password(self, db, current_user, token):
        """修改本人密码；成功后使该账号的其他会话失效。"""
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
        drop_user_sessions(db_user.uid, keep_token=token)
        self.audit(
            db,
            current_user,
            "password",
            "users",
            db_user.uid,
            "修改本人密码",
        )
        self.send_json(200, {"success": True})
