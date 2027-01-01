"""选课成绩数据访问对象：负责 enrollments 表的增删改查。"""

from dao.dao_utils import PagedQueryMixin
from models.enrollment import Enrollment


class EnrollmentDAO(PagedQueryMixin):
    """选课与成绩表的数据访问类。"""

    SELECT_SQL = """
        SELECT e.id, e.student_id, e.course_id, e.semester,
               e.usual_score, e.exam_score, e.final_score, e.status,
               e.score_locked,
               s.name AS student_name, s.student_no AS student_no,
               c.course_name AS course_name, c.course_no AS course_no
        FROM enrollments e
        INNER JOIN students s ON e.student_id = s.id
        INNER JOIN courses c ON e.course_id = c.id
    """
    KEYWORD_COLUMNS = (
        "s.name",
        "s.student_no",
        "c.course_name",
        "c.course_no",
        "e.semester",
    )
    FILTER_COLUMNS = {
        "semester": ("e.semester = %s", True),
        "status": ("e.status = %s", True),
        "student_id": ("e.student_id = %s", True),
        "course_id": ("e.course_id = %s", True),
    }
    SORT_COLUMNS = {
        "id": "e.id",
        "student": "s.name",
        "course": "c.course_name",
        "semester": "e.semester",
        "usual_score": "e.usual_score",
        "exam_score": "e.exam_score",
        "final_score": "e.final_score",
        "status": "e.status",
    }
    DEFAULT_SORT = "e.id"

    def __init__(self, database_manager):
        self.db = database_manager

    def add(self, enrollment):
        """新增选课记录并回填编号。"""
        sql = """
            INSERT INTO enrollments
                (student_id, course_id, semester, usual_score,
                 exam_score, final_score, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        enrollment.student_id,
                        enrollment.course_id,
                        enrollment.semester,
                        enrollment.usual_score,
                        enrollment.exam_score,
                        enrollment.final_score,
                        enrollment.status,
                    ),
                )
                enrollment.eid = cursor.lastrowid
            connection.commit()
            return enrollment.eid
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update(self, enrollment):
        """修改选课成绩和状态。"""
        sql = """
            UPDATE enrollments
            SET semester = %s,
                usual_score = %s,
                exam_score = %s,
                final_score = %s,
                status = %s
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(
                    sql,
                    (
                        enrollment.semester,
                        enrollment.usual_score,
                        enrollment.exam_score,
                        enrollment.final_score,
                        enrollment.status,
                        enrollment.eid,
                    ),
                )
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def delete_by_id(self, eid):
        """删除一条选课记录。"""
        sql = "DELETE FROM enrollments WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (eid,))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def set_score_locked(self, eid, locked):
        """设置成绩锁定状态：1 锁定，0 解锁。"""
        sql = "UPDATE enrollments SET score_locked = %s WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (1 if locked else 0, eid))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_by_id(self, eid):
        """按主键查询一条选课记录。"""
        sql = self.SELECT_SQL + " WHERE e.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (eid,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_by_student_course_semester(self, student_id, course_id, semester):
        """查询某学生在指定学期对某门课程的选课记录。"""
        sql = (
            self.SELECT_SQL
            + """
            WHERE e.student_id = %s AND e.course_id = %s AND e.semester = %s
            LIMIT 1
        """
        )
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (student_id, course_id, semester))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def count_active_by_course(self, course_id, semester, exclude_id=None):
        """统计某课程指定学期未退课的选课人数，可排除一条记录。"""
        sql = """
            SELECT COUNT(*) AS total
            FROM enrollments
            WHERE course_id = %s AND semester = %s AND status <> '已退课'
        """
        params = [course_id, semester]
        if exclude_id is not None:
            sql += " AND id <> %s"
            params.append(exclude_id)
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                row = cursor.fetchone()
            return int(row["total"]) if row else 0
        finally:
            connection.close()

    def count_active_by_course_map(self, semester):
        """按课程汇总指定学期的未退课选课人数。"""
        sql = """
            SELECT course_id, COUNT(*) AS total
            FROM enrollments
            WHERE semester = %s AND status <> '已退课'
            GROUP BY course_id
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (semester,))
                rows = cursor.fetchall()
            return {row["course_id"]: int(row["total"]) for row in rows}
        finally:
            connection.close()

    def get_all(self):
        """查询全部选课记录。"""
        sql = self.SELECT_SQL + " ORDER BY e.id DESC"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def search(self, keyword):
        """按学生、课程或学期模糊查询。"""
        sql = (
            self.SELECT_SQL
            + """
            WHERE s.name LIKE %s
               OR s.student_no LIKE %s
               OR c.course_name LIKE %s
               OR c.course_no LIKE %s
               OR e.semester LIKE %s
            ORDER BY e.id DESC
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
        return Enrollment(
            eid=row["id"],
            student_id=row["student_id"],
            course_id=row["course_id"],
            semester=row["semester"],
            usual_score=row["usual_score"],
            exam_score=row["exam_score"],
            final_score=row["final_score"],
            status=row["status"],
            student_name=row.get("student_name"),
            student_no=row.get("student_no"),
            course_name=row.get("course_name"),
            course_no=row.get("course_no"),
            score_locked=row.get("score_locked") or 0,
        )
