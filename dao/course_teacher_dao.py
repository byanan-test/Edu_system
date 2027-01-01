"""教师任课关系数据访问对象：负责 course_teachers 表的增删查。"""

from dao.dao_utils import PagedQueryMixin
from models.course_teacher import CourseTeacher


class CourseTeacherDAO(PagedQueryMixin):
    """教师任课关系表的数据访问类。"""

    SELECT_SQL = """
        SELECT ct.id, ct.course_id, ct.teacher_id, ct.semester,
               c.course_no AS course_no, c.course_name AS course_name,
               c.credit AS credit, c.class_hours AS class_hours,
               c.capacity AS capacity, c.course_type AS course_type,
               t.teacher_no AS teacher_no, t.name AS teacher_name,
               t.department AS department, t.title AS title,
               (SELECT COUNT(*)
                  FROM enrollments e
                 WHERE e.course_id = ct.course_id
                   AND e.semester = ct.semester
                   AND e.status <> '已退课') AS enrolled_count
        FROM course_teachers ct
        INNER JOIN courses c ON c.id = ct.course_id
        INNER JOIN teachers t ON t.id = ct.teacher_id
    """
    KEYWORD_COLUMNS = (
        "c.course_no",
        "c.course_name",
        "t.teacher_no",
        "t.name",
        "ct.semester",
    )
    FILTER_COLUMNS = {
        "course_id": ("ct.course_id = %s", True),
        "teacher_id": ("ct.teacher_id = %s", True),
        "semester": ("ct.semester = %s", True),
    }
    SORT_COLUMNS = {
        "id": "ct.id",
        "course": "c.course_name",
        "teacher": "t.name",
        "semester": "ct.semester",
    }
    DEFAULT_SORT = "ct.id"

    def __init__(self, database_manager):
        self.db = database_manager

    @staticmethod
    def _row_to_object(row):
        return CourseTeacher(
            ctid=row["id"],
            course_id=row["course_id"],
            teacher_id=row["teacher_id"],
            semester=row["semester"],
            course_no=row.get("course_no"),
            course_name=row.get("course_name"),
            credit=row.get("credit"),
            class_hours=row.get("class_hours"),
            capacity=row.get("capacity"),
            course_type=row.get("course_type"),
            teacher_no=row.get("teacher_no"),
            teacher_name=row.get("teacher_name"),
            department=row.get("department"),
            title=row.get("title"),
            enrolled_count=row.get("enrolled_count") or 0,
        )

    def add(self, course_teacher):
        """新增一条任课关系并回填编号。"""
        sql = """
            INSERT INTO course_teachers (course_id, teacher_id, semester)
            VALUES (%s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        course_teacher.course_id,
                        course_teacher.teacher_id,
                        course_teacher.semester,
                    ),
                )
                course_teacher.id = cursor.lastrowid
            connection.commit()
            return course_teacher.id
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def delete_by_id(self, assignment_id):
        """删除一条任课关系。"""
        sql = "DELETE FROM course_teachers WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (assignment_id,))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_by_id(self, assignment_id):
        """按主键查询一条任课关系。"""
        sql = self.SELECT_SQL + " WHERE ct.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (assignment_id,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def is_teaching(self, teacher_id, course_id, semester):
        """判断教师是否担任指定课程指定学期的任课教师。"""
        sql = """
            SELECT 1
            FROM course_teachers
            WHERE teacher_id = %s AND course_id = %s AND semester = %s
            LIMIT 1
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (teacher_id, course_id, semester))
                return cursor.fetchone() is not None
        finally:
            connection.close()

    def list_by_teacher(self, teacher_id, semester=None):
        """查询教师任教课程列表，可按学期过滤。"""
        sql = self.SELECT_SQL + " WHERE ct.teacher_id = %s"
        params = [teacher_id]
        if semester:
            sql += " AND ct.semester = %s"
            params.append(semester)
        sql += " ORDER BY ct.semester DESC, c.course_no ASC, ct.id ASC"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()
