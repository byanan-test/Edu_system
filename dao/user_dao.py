"""系统用户表的数据访问类。"""

from dao.dao_utils import PagedQueryMixin
from models.user import User


class UserDAO(PagedQueryMixin):
    """users 表的数据访问类。"""

    SELECT_SQL = """
        SELECT u.id, u.username, u.password_hash, u.display_name, u.role,
               u.student_id, u.teacher_id, u.status, u.last_login_at,
               s.name AS student_name, s.student_no AS student_no,
               t.name AS teacher_name, t.teacher_no AS teacher_no
        FROM users u
        LEFT JOIN students s ON u.student_id = s.id
        LEFT JOIN teachers t ON u.teacher_id = t.id
    """
    KEYWORD_COLUMNS = (
        "u.username",
        "u.display_name",
        "u.role",
        "s.name",
        "s.student_no",
    )
    FILTER_COLUMNS = {
        "role": ("u.role = %s", True),
        "status": ("u.status = %s", True),
        "student_id": ("u.student_id = %s", True),
        "teacher_id": ("u.teacher_id = %s", True),
    }
    SORT_COLUMNS = {
        "id": "u.id",
        "username": "u.username",
        "display_name": "u.display_name",
        "role": "u.role",
        "status": "u.status",
        "student_id": "u.student_id",
        "teacher_id": "u.teacher_id",
        "last_login_at": "u.last_login_at",
    }
    DEFAULT_SORT = "id"
    DEFAULT_ORDER = "ASC"

    def __init__(self, database_manager):
        self.db = database_manager

    @staticmethod
    def _row_to_object(row):
        return User(
            uid=row["id"],
            username=row["username"],
            password_hash=row["password_hash"],
            display_name=row.get("display_name"),
            role=row.get("role", "teacher"),
            student_id=row.get("student_id"),
            student_name=row.get("student_name"),
            student_no=row.get("student_no"),
            teacher_id=row.get("teacher_id"),
            teacher_name=row.get("teacher_name"),
            teacher_no=row.get("teacher_no"),
            status=row.get("status", "active"),
            last_login_at=row.get("last_login_at"),
        )

    def get_by_id(self, user_id):
        sql = self.SELECT_SQL + " WHERE u.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (user_id,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_by_username(self, username):
        sql = self.SELECT_SQL + " WHERE u.username = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (username,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_by_student_id(self, student_id, exclude_id=None):
        """按绑定的学生档案查询登录账号。"""
        sql = self.SELECT_SQL + " WHERE u.student_id = %s"
        params = [student_id]
        if exclude_id is not None:
            sql += " AND u.id <> %s"
            params.append(exclude_id)
        sql += " LIMIT 1"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_by_teacher_id(self, teacher_id, exclude_id=None):
        """按绑定的教师档案查询登录账号。"""
        sql = self.SELECT_SQL + " WHERE u.teacher_id = %s"
        params = [teacher_id]
        if exclude_id is not None:
            sql += " AND u.id <> %s"
            params.append(exclude_id)
        sql += " LIMIT 1"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_all(self):
        sql = self.SELECT_SQL + " ORDER BY u.id ASC"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def search(self, keyword):
        like_value = f"%{keyword}%"
        sql = (
            self.SELECT_SQL
            + """
            WHERE u.username LIKE %s
               OR u.display_name LIKE %s
               OR u.role LIKE %s
               OR s.name LIKE %s
               OR s.student_no LIKE %s
            ORDER BY u.id ASC
        """
        )
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (like_value,) * 5)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def add(self, user):
        sql = """
            INSERT INTO users
                (username, password_hash, display_name, role, student_id,
                 teacher_id, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        user.username,
                        user.password_hash,
                        user.display_name,
                        user.role,
                        user.student_id,
                        user.teacher_id,
                        user.status,
                    ),
                )
                user.uid = cursor.lastrowid
            connection.commit()
            return user.uid
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update(self, user):
        sql = """
            UPDATE users
            SET username = %s,
                password_hash = %s,
                display_name = %s,
                role = %s,
                student_id = %s,
                teacher_id = %s,
                status = %s
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(
                    sql,
                    (
                        user.username,
                        user.password_hash,
                        user.display_name,
                        user.role,
                        user.student_id,
                        user.teacher_id,
                        user.status,
                        user.uid,
                    ),
                )
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def delete_by_id(self, user_id):
        sql = "DELETE FROM users WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (user_id,))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update_password(self, user_id, password_hash):
        """更新指定账号的密码哈希。"""
        sql = "UPDATE users SET password_hash = %s WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (password_hash, user_id))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def record_login(self, user_id):
        """记录最近一次成功登录时间。"""
        sql = "UPDATE users SET last_login_at = NOW() WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (user_id,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def count_admins(self, exclude_id=None, active_only=False):
        conditions = ["role = 'admin'"]
        params = []
        if active_only:
            conditions.append("status = 'active'")
        if exclude_id is not None:
            conditions.append("id <> %s")
            params.append(exclude_id)
        sql = "SELECT COUNT(*) AS total FROM users WHERE " + " AND ".join(conditions)
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                row = cursor.fetchone()
            return int(row["total"])
        finally:
            connection.close()
