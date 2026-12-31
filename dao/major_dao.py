"""专业数据访问对象。"""

from dao.dao_utils import PagedQueryMixin
from models.major import Major


class MajorDAO(PagedQueryMixin):
    """majors 表的数据访问类。"""

    SELECT_SQL = """
        SELECT id, major_code, major_name, department, description
        FROM majors
    """
    KEYWORD_COLUMNS = (
        "major_code",
        "major_name",
        "department",
        "description",
    )
    SORT_COLUMNS = {
        "id": "id",
        "major_code": "major_code",
        "major_name": "major_name",
        "department": "department",
    }
    DEFAULT_SORT = "id"
    DEFAULT_ORDER = "ASC"

    def __init__(self, database_manager):
        self.db = database_manager

    def add(self, major):
        """新增专业，并把数据库生成的编号写回 major.mid。"""
        sql = """
            INSERT INTO majors (major_code, major_name, department, description)
            VALUES (%s, %s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        major.major_code,
                        major.major_name,
                        major.department,
                        major.description,
                    ),
                )
                major.mid = cursor.lastrowid
            connection.commit()
            return major.mid
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update(self, major):
        """根据编号修改专业信息。"""
        sql = """
            UPDATE majors
            SET major_code = %s,
                major_name = %s,
                department = %s,
                description = %s
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(
                    sql,
                    (
                        major.major_code,
                        major.major_name,
                        major.department,
                        major.description,
                        major.mid,
                    ),
                )
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def delete_by_id(self, major_id):
        """删除专业；仍被班级或学生引用时由外键阻止删除。"""
        sql = "DELETE FROM majors WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (major_id,))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def search(self, keyword):
        """按专业编码、名称、院系或说明模糊查询。"""
        sql = """
            SELECT id, major_code, major_name, department, description
            FROM majors
            WHERE major_code LIKE %s
               OR major_name LIKE %s
               OR department LIKE %s
               OR description LIKE %s
            ORDER BY id ASC
        """
        like_value = f"%{keyword}%"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (like_value,) * 4)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def get_by_id(self, major_id):
        """按主键查询专业。"""
        sql = """
            SELECT id, major_code, major_name, department, description
            FROM majors
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (major_id,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_all(self):
        """查询全部专业。"""
        sql = """
            SELECT id, major_code, major_name, department, description
            FROM majors
            ORDER BY id ASC
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    @staticmethod
    def _row_to_object(row):
        return Major(
            mid=row["id"],
            major_code=row["major_code"],
            major_name=row["major_name"],
            department=row.get("department"),
            description=row.get("description"),
        )
