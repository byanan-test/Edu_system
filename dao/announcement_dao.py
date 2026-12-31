"""教学公告数据访问对象。"""

from models.announcement import Announcement
from dao.dao_utils import PagedQueryMixin


class AnnouncementDAO(PagedQueryMixin):
    """announcements 表的数据访问类。"""

    SELECT_SQL = """
        SELECT a.id, a.title, a.content, a.target_role, a.target_class_id,
               cl.class_name AS class_name, a.pinned,
               a.publisher_id, a.publisher_name, a.created_at, a.updated_at
        FROM announcements a
        LEFT JOIN classes cl ON a.target_class_id = cl.id
    """
    KEYWORD_COLUMNS = ("a.title", "a.content", "a.publisher_name")
    FILTER_COLUMNS = {
        "target_role": ("a.target_role = %s", True),
        "target_class_id": ("a.target_class_id = %s", True),
        "pinned": ("a.pinned = %s", True),
    }
    SORT_COLUMNS = {
        "id": "a.id",
        "title": "a.title",
        "target_role": "a.target_role",
        "pinned": "a.pinned",
        "created_at": "a.created_at",
    }
    DEFAULT_SORT = "a.pinned DESC, a.id"

    def __init__(self, database_manager):
        self.db = database_manager

    @staticmethod
    def _row_to_object(row):
        return Announcement(
            aid=row["id"],
            title=row["title"],
            content=row["content"],
            target_role=row.get("target_role", "all"),
            target_class_id=row.get("target_class_id"),
            class_name=row.get("class_name"),
            pinned=row.get("pinned", 0),
            publisher_id=row.get("publisher_id"),
            publisher_name=row.get("publisher_name") or "系统",
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
        )

    def add(self, announcement):
        sql = """
            INSERT INTO announcements
                (title, content, target_role, target_class_id, pinned,
                 publisher_id, publisher_name)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        announcement.title,
                        announcement.content,
                        announcement.target_role,
                        announcement.target_class_id,
                        announcement.pinned,
                        announcement.publisher_id,
                        announcement.publisher_name,
                    ),
                )
                announcement.id = cursor.lastrowid
            connection.commit()
            return announcement.id
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update(self, announcement):
        sql = """
            UPDATE announcements
            SET title = %s, content = %s, target_role = %s,
                target_class_id = %s, pinned = %s
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(
                    sql,
                    (
                        announcement.title,
                        announcement.content,
                        announcement.target_role,
                        announcement.target_class_id,
                        announcement.pinned,
                        announcement.id,
                    ),
                )
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def delete_by_id(self, announcement_id):
        sql = "DELETE FROM announcements WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (announcement_id,))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_by_id(self, announcement_id):
        sql = self.SELECT_SQL + " WHERE a.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (announcement_id,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_latest(self, limit=5, target_roles=None):
        """按置顶与发布时间倒序返回最新公告，可按可见范围过滤。"""
        sql = self.SELECT_SQL
        params = []
        if target_roles:
            placeholders = ", ".join(["%s"] * len(target_roles))
            sql += f" WHERE a.target_role IN ({placeholders})"
            params.extend(target_roles)
        sql += " ORDER BY a.pinned DESC, a.created_at DESC, a.id DESC LIMIT %s"
        params.append(max(1, int(limit)))

        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()
