"""教师档案与班级授权数据访问对象。"""

from dao.dao_utils import PagedQueryMixin
from models.teacher import Teacher


class TeacherDAO(PagedQueryMixin):
    """教师表及教师-班级授权关系的数据访问类。"""

    SELECT_SQL = """
        SELECT t.id, t.teacher_no, t.name, t.department, t.title,
               u.id AS account_id, u.username AS account_username,
               u.status AS account_status
        FROM teachers t
        LEFT JOIN users u ON u.teacher_id = t.id
    """
    KEYWORD_COLUMNS = ("t.teacher_no", "t.name", "t.department", "t.title")
    FILTER_COLUMNS = {}
    SORT_COLUMNS = {
        "id": "t.id",
        "teacher_no": "t.teacher_no",
        "name": "t.name",
        "department": "t.department",
        "title": "t.title",
    }
    DEFAULT_SORT = "t.id"

    def __init__(self, database_manager):
        self.db = database_manager

    @staticmethod
    def _row_to_object(row):
        return Teacher(
            tid=row["id"],
            teacher_no=row.get("teacher_no"),
            name=row["name"],
            department=row.get("department"),
            title=row.get("title"),
            account_id=row.get("account_id"),
            account_username=row.get("account_username"),
            account_status=row.get("account_status"),
        )

    def add(self, teacher):
        sql = """
            INSERT INTO teachers (teacher_no, name, department, title)
            VALUES (%s, %s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        teacher.teacher_no,
                        teacher.name,
                        teacher.department,
                        teacher.title,
                    ),
                )
                teacher.tid = cursor.lastrowid
            connection.commit()
            return teacher.tid
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update(self, teacher):
        sql = """
            UPDATE teachers
            SET teacher_no = %s, name = %s, department = %s, title = %s
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(
                    sql,
                    (
                        teacher.teacher_no,
                        teacher.name,
                        teacher.department,
                        teacher.title,
                        teacher.tid,
                    ),
                )
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def delete_by_id(self, teacher_id):
        sql = "DELETE FROM teachers WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (teacher_id,))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_by_id(self, teacher_id):
        sql = self.SELECT_SQL + " WHERE t.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (teacher_id,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_all(self):
        sql = self.SELECT_SQL + " ORDER BY t.id ASC"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def get_class_ids(self, teacher_id):
        """返回教师被授权管理的班级 ID。"""
        sql = """
            SELECT class_id
            FROM teacher_class_assignments
            WHERE teacher_id = %s
            ORDER BY class_id
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (teacher_id,))
                return [int(row["class_id"]) for row in cursor.fetchall()]
        finally:
            connection.close()

    def set_class_ids(self, teacher_id, class_ids):
        """全量覆盖教师的班级授权。"""
        class_ids = sorted({int(class_id) for class_id in class_ids})
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM teacher_class_assignments WHERE teacher_id = %s",
                    (teacher_id,),
                )
                if class_ids:
                    cursor.executemany(
                        """
                        INSERT INTO teacher_class_assignments
                            (teacher_id, class_id)
                        VALUES (%s, %s)
                        """,
                        [(teacher_id, class_id) for class_id in class_ids],
                    )
            connection.commit()
            return class_ids
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
