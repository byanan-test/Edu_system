"""课程数据访问对象：负责 courses 表的增删改查。"""

from models.course import Course
from dao.dao_utils import PagedQueryMixin


class CourseDAO(PagedQueryMixin):
    """课程表的数据访问类。"""

    SELECT_SQL = """
        SELECT c.id, c.course_no, c.course_name, c.credit, c.class_hours,
               c.capacity, c.course_type, c.major_id, c.description,
               m.major_name AS major_name, m.major_code
        FROM courses c
        LEFT JOIN majors m ON c.major_id = m.id
    """
    KEYWORD_COLUMNS = (
        "c.course_no",
        "c.course_name",
        "c.course_type",
        "m.major_name",
        "c.description",
    )
    FILTER_COLUMNS = {
        "major_id": ("c.major_id = %s", True),
        "course_type": ("c.course_type = %s", True),
        "public_only": ("c.major_id IS NULL", False),
    }
    SORT_COLUMNS = {
        "id": "c.id",
        "course_no": "c.course_no",
        "course_name": "c.course_name",
        "credit": "c.credit",
        "class_hours": "c.class_hours",
        "capacity": "c.capacity",
        "course_type": "c.course_type",
        "major": "m.major_name",
    }
    DEFAULT_SORT = "c.id"

    def __init__(self, database_manager):
        self.db = database_manager

    def add(self, course):
        """新增课程，并回填课程编号。"""
        sql = """
            INSERT INTO courses
                (course_no, course_name, credit, class_hours, capacity,
                 course_type, major_id, description)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        course.course_no,
                        course.course_name,
                        course.credit,
                        course.class_hours,
                        course.capacity,
                        course.course_type,
                        course.major_id,
                        course.description,
                    ),
                )
                course.cid = cursor.lastrowid
            connection.commit()
            return course.cid
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update(self, course):
        """根据编号修改课程信息。"""
        sql = """
            UPDATE courses
            SET course_no = %s,
                course_name = %s,
                credit = %s,
                class_hours = %s,
                capacity = %s,
                course_type = %s,
                major_id = %s,
                description = %s
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(
                    sql,
                    (
                        course.course_no,
                        course.course_name,
                        course.credit,
                        course.class_hours,
                        course.capacity,
                        course.course_type,
                        course.major_id,
                        course.description,
                        course.cid,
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
        """删除课程；关联选课记录会由外键级联删除。"""
        sql = "DELETE FROM courses WHERE id = %s"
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

    def get_all(self):
        """查询全部课程。"""
        sql = self.SELECT_SQL + " ORDER BY c.id DESC"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def get_by_id(self, cid):
        """按主键查询课程。"""
        sql = self.SELECT_SQL + " WHERE c.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (cid,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def list_available_for_student(self, student_id):
        """查询学生可选课程：公共课或该学生所属专业课程。"""
        sql = (
            self.SELECT_SQL
            + """
            WHERE c.major_id IS NULL
               OR c.major_id = (
                   SELECT major_id
                   FROM students
                   WHERE id = %s
               )
            ORDER BY c.id DESC
        """
        )
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (student_id,))
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def search(self, keyword):
        """按课程编号、名称、类型、专业或描述模糊查询。"""
        sql = (
            self.SELECT_SQL
            + """
            WHERE c.course_no LIKE %s
               OR c.course_name LIKE %s
               OR c.course_type LIKE %s
               OR m.major_name LIKE %s
               OR c.description LIKE %s
            ORDER BY c.id DESC
        """
        )
        like_value = f"%{keyword}%"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (like_value,) * 5)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    @staticmethod
    def _row_to_object(row):
        return Course(
            cid=row["id"],
            course_no=row["course_no"],
            course_name=row["course_name"],
            credit=row["credit"],
            class_hours=row["class_hours"],
            capacity=row["capacity"] if row.get("capacity") is not None else 60,
            course_type=row["course_type"],
            description=row["description"],
            major_id=row.get("major_id"),
            major_name=row.get("major_name"),
            major_code=row.get("major_code"),
        )
