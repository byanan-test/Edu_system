"""系统信息接口：公开的运行配置。"""

from db_config import DB_CONFIG, DB_NAME
from web.app_db import resolve_database


class SystemMixin:
    """公开的系统配置接口；由 WebRequestHandler 组合使用。"""

    def api_config(self, ctx):
        """返回前端展示用的数据库连接信息（不含密码）。"""
        self.send_json(
            200,
            {
                "host": DB_CONFIG["host"],
                "port": DB_CONFIG["port"],
                "user": DB_CONFIG["user"],
                "database": DB_NAME,
            },
        )

    def api_health(self, ctx):
        """容器健康检查：验证 Web 进程存活且能够执行数据库查询。"""
        db = resolve_database(self)
        if db is None:
            self.send_json(503, {"status": "unhealthy", "database": "not_initialized"})
            return

        connection = None
        try:
            connection = db.connect_database()
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception:
            self.send_json(503, {"status": "unhealthy", "database": "unavailable"})
            return
        finally:
            if connection is not None:
                connection.close()

        self.send_json(200, {"status": "ok", "database": DB_NAME})
