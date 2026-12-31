"""系统设置（键值表）数据访问对象。"""

from gui.enrollment_window import (
    DEFAULT_SETTINGS,
    validate_window_settings,
)


class SettingsDAO:
    """system_settings 表的读写访问类。"""

    def __init__(self, database_manager):
        self.db = database_manager

    def get_all(self):
        """读取全部设置项为字典。"""
        sql = "SELECT setting_key, setting_value FROM system_settings"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                rows = cursor.fetchall()
            return {
                row["setting_key"]: row["setting_value"]
                for row in rows
            }
        finally:
            connection.close()

    def get_window_settings(self):
        """读取选课时间窗设置，缺失项使用默认值（默认关闭）。"""
        merged = dict(DEFAULT_SETTINGS)
        merged.update(self.get_all())
        return merged

    def set_many(self, values):
        """批量写入设置项，已存在的键执行更新。"""
        items = list(values.items())
        if not items:
            return 0
        sql = """
            INSERT INTO system_settings (setting_key, setting_value)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE setting_value = VALUES(setting_value)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.executemany(sql, items)
            connection.commit()
            return len(items)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def set_window_settings(self, data):
        """校验并保存选课时间窗设置，返回规范化后的设置。"""
        settings = validate_window_settings(data)
        self.set_many(settings)
        return settings
