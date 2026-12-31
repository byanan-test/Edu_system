"""操作审计日志数据访问对象。"""

from models.audit_log import AuditLog
from dao.dao_utils import PagedQueryMixin


class AuditDAO(PagedQueryMixin):
    """audit_logs 表的数据访问类。"""

    SELECT_SQL = """
        SELECT l.id, l.user_id, l.username, l.role, l.action, l.resource,
               l.resource_id, l.detail, l.status, l.ip, l.created_at
        FROM audit_logs l
    """
    KEYWORD_COLUMNS = ("l.username", "l.detail", "l.resource", "l.ip")
    FILTER_COLUMNS = {
        "action": ("l.action = %s", True),
        "status": ("l.status = %s", True),
        "role": ("l.role = %s", True),
    }
    SORT_COLUMNS = {
        "id": "l.id",
        "created_at": "l.created_at",
        "username": "l.username",
        "action": "l.action",
        "status": "l.status",
    }
    DEFAULT_SORT = "l.id"

    def __init__(self, database_manager):
        self.db = database_manager

    @staticmethod
    def _row_to_object(row):
        return AuditLog(
            log_id=row["id"],
            user_id=row.get("user_id"),
            username=row.get("username"),
            role=row.get("role"),
            action=row.get("action"),
            resource=row.get("resource"),
            resource_id=row.get("resource_id"),
            detail=row.get("detail"),
            status=row.get("status", "success"),
            ip=row.get("ip"),
            created_at=row.get("created_at"),
        )

    def add(self, entry):
        """写入一条审计日志，超长说明自动截断为 255 个字符。"""
        sql = """
            INSERT INTO audit_logs
                (user_id, username, role, action, resource, resource_id,
                 detail, status, ip)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        detail = (entry.detail or "")[:255]
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        entry.user_id,
                        entry.username or "",
                        entry.role or "",
                        entry.action,
                        entry.resource or "",
                        entry.resource_id or "",
                        detail,
                        entry.status or "success",
                        entry.ip or "",
                    ),
                )
                entry.id = cursor.lastrowid
            connection.commit()
            return entry.id
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_by_id(self, log_id):
        sql = self.SELECT_SQL + " WHERE l.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (log_id,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def delete_before(self, days):
        """删除早于指定天数之前的操作日志，返回删除条数。"""
        sql = "DELETE FROM audit_logs WHERE created_at < DATE_SUB(NOW(), INTERVAL %s DAY)"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (int(days),))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
