"""系统信息接口：公开的运行配置。"""

from db_config import DB_CONFIG, DB_NAME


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
