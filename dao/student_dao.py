"""学生数据访问对象：专门负责 students 表的增删改查 SQL。"""

from dao.dao_utils import PagedQueryMixin
from models.students import Student


class StudentDAO(PagedQueryMixin):
    """学生表的数据访问类，DAO 中的每个方法对应一类数据库操作。"""

    SELECT_SQL = """
        SELECT s.id, s.student_no, s.name, s.gender, s.age, s.phone,
               s.description, s.class_id, s.major_id, s.status,
               c.class_name, c.class_no,
               m.major_name AS major_name, m.major_code,
               u.id AS account_id, u.username AS account_username,
               u.status AS account_status
        FROM students s
        LEFT JOIN classes c ON s.class_id = c.id
        LEFT JOIN majors m ON s.major_id = m.id
        LEFT JOIN users u ON u.student_id = s.id
    """
    KEYWORD_COLUMNS = (
        "s.student_no",
        "s.name",
        "s.phone",
        "c.class_name",
        "m.major_name",
    )
    FILTER_COLUMNS = {
        "major_id": ("s.major_id = %s", True),
        "class_id": ("s.class_id = %s", True),
        "status": ("s.status = %s", True),
    }
    SORT_COLUMNS = {
        "id": "s.id",
        "student_no": "s.student_no",
        "name": "s.name",
        "gender": "s.gender",
        "age": "s.age",
        "status": "s.status",
        "class": "c.class_name",
        "major": "m.major_name",
    }
    DEFAULT_SORT = "s.id"

    def __init__(self, database_manager):
        self.db = database_manager

    def add(self, student):
        """新增一名学生，并把数据库生成的编号写回 student.sid。"""
        sql = """
            INSERT INTO students
                (student_no, name, gender, age, phone, description,
                 class_id, major_id, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (
                        student.student_no,
                        student.name,
                        student.gender,
                        student.age,
                        student.phone,
                        student.description,
                        student.class_id,
                        student.major_id,
                        student.status,
                    ),
                )
                student.sid = cursor.lastrowid
            connection.commit()
            return student.sid
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update(self, student):
        """根据 sid 修改一名学生的信息。"""
        sql = """
            UPDATE students
            SET student_no = %s,
                name = %s,
                gender = %s,
                age = %s,
                phone = %s,
                description = %s,
                class_id = %s,
                major_id = %s,
                status = %s
            WHERE id = %s
        """
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(
                    sql,
                    (
                        student.student_no,
                        student.name,
                        student.gender,
                        student.age,
                        student.phone,
                        student.description,
                        student.class_id,
                        student.major_id,
                        student.status,
                        student.sid,
                    ),
                )
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def delete_by_id(self, sid):
        """根据学生编号删除学生；关联选课记录会由外键级联删除。"""
        sql = "DELETE FROM students WHERE id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                row_count = cursor.execute(sql, (sid,))
            connection.commit()
            return row_count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_by_id(self, sid):
        """按主键查询一名学生。"""
        sql = self.SELECT_SQL + " WHERE s.id = %s"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, (sid,))
                row = cursor.fetchone()
            return self._row_to_object(row) if row else None
        finally:
            connection.close()

    def get_all(self):
        """查询全部学生，最新添加的排在前面。"""
        sql = self.SELECT_SQL + " ORDER BY s.id DESC"
        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                rows = cursor.fetchall()
            return [self._row_to_object(row) for row in rows]
        finally:
            connection.close()

    def search(self, keyword):
        """按学号、姓名、联系方式、班级或专业模糊查询。"""
        sql = (
            self.SELECT_SQL
            + """
            WHERE s.student_no LIKE %s
               OR s.name LIKE %s
               OR s.phone LIKE %s
               OR c.class_name LIKE %s
               OR m.major_name LIKE %s
            ORDER BY s.id DESC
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
        """把数据库查询出的字典转换成 Student 对象。"""
        return Student(
            sid=row["id"],
            student_no=row.get("student_no"),
            name=row["name"],
            gender=row["gender"],
            age=row["age"],
            phone=row["phone"],
            description=row["description"],
            class_id=row.get("class_id"),
            major_id=row.get("major_id"),
            status=row.get("status", "在读"),
            class_name=row.get("class_name"),
            major_name=row.get("major_name"),
            class_no=row.get("class_no"),
            major_code=row.get("major_code"),
            account_id=row.get("account_id"),
            account_username=row.get("account_username"),
            account_status=row.get("account_status"),
        )
