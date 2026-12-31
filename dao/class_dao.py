"""班级数据访问对象：负责 classes 表的增删改查。"""

from models.classes import SchoolClass
from dao.dao_utils import PagedQueryMixin


class ClassDAO(PagedQueryMixin):
    """班级表的数据访问类。"""

    SELECT_SQL = """
        SELECT c.id, c.class_no, c.class_name, c.grade, c.major,
               c.major_id, c.head_teacher, m.major_name AS major_name,
               m.major_code
        FROM classes c
        LEFT JOIN majors m ON c.major_id = m.id
    """
    KEYWORD_COLUMNS = (
        "c.class_no",
        "c.class_name",
        "c.grade",
        "c.major",
        "m.major_name",
        "c.head_teacher",
    )
    FILTER_COLUMNS = {
        "major_id": ("c.major_id = %s", True),
        "grade": ("c.grade = %s", True),
    }
    SORT_COLUMNS = {
        "id": "c.id",
        "class_no": "c.class_no",
        "class_name": "c.class_name",
        "grade": "c.grade",
        "major": "m.major_name",
        "head_teacher": "c.head_teacher",
    }
    DEFAULT_SORT = "c.id"

    def __init__(self, database_manager):
        self.db = database_manager

    def add(self, school_class):
        """新增班级，并把数据库生成的编号写回对象。"""
        sql = """
            INSERT INTO classes
                (class_no, class_name, grade, major, major_id, head_teacher)
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        school_class.class_no,
                        school_class.class_name,
                        school_class.grade,
                        school_class.major,
                        school_class.major_id,
                        school_class.head_teacher,
                    ),
                )
                school_class.cid = cursor.lastrowid
            connection.commit()
            return school_class.cid
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update(self, school_class):
        """根据班级编号修改班级信息。"""
        sql = """
            UPDATE classes
            SET class_no = %s,
                class_name = %s,
                grade = %s,
                major = %s,
                major_id = %s,
                head_teacher = %s
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(
                    sql,
                    (
                        school_class.class_no,
                        school_class.class_name,
                        school_class.grade,
                        school_class.major,
                        school_class.major_id,
                        school_class.head_teacher,
                        school_class.cid,
                    ),
                )
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def delete_by_id(self, cid):
        """删除班级；班内学生的 class_id 会被数据库置为空。"""
        sql = "DELETE FROM classes WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (cid,))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_by_id(self, class_id):
        """按主键查询班级。"""
        sql = self.SELECT_SQL + " WHERE c.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (class_id,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_all(self):
        """查询全部班级，新添加的排在前面。"""
        sql = self.SELECT_SQL + " ORDER BY c.id DESC"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def search(self, keyword):
        """按班级编号、名称、专业或班主任模糊查询。"""
        sql = (
            self.SELECT_SQL
            + """
            WHERE c.class_no LIKE %s
               OR c.class_name LIKE %s
               OR c.grade LIKE %s
               OR c.major LIKE %s
               OR m.major_name LIKE %s
               OR c.head_teacher LIKE %s
            ORDER BY c.id DESC
        """
        )
        like_value = f"%{keyword}%"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (like_value,) * 6)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    @staticmethod
    def _row_to_object(row):
        major_name = row.get("major_name") or row["major"]
        school_class = SchoolClass(
            cid=row["id"],
            class_no=row["class_no"],
            class_name=row["class_name"],
            grade=row["grade"],
            major=major_name,
            head_teacher=row.get("head_teacher"),
            major_id=row.get("major_id"),
            major_name=major_name,
        )
        school_class.major_code = row.get("major_code")
        return school_class
