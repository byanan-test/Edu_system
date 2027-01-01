"""数据库连接、初始化和旧版表结构迁移模块。"""

import os
from pathlib import Path
import re
import threading

import pymysql
from pymysql.constants import CLIENT
from pymysql.cursors import DictCursor

from db_config import DB_CONFIG, DB_NAME
from db_pool import DEFAULT_POOL_SIZE, ConnectionPool
from models.enrollment_window import default_semester
from password_utils import hash_password


def resolve_pool_size():
    """空闲连接池大小：环境变量 MYSQL_POOL_SIZE（0 表示关闭连接复用）。"""
    raw = os.getenv("MYSQL_POOL_SIZE")
    if raw is None or not str(raw).strip():
        return DEFAULT_POOL_SIZE
    try:
        value = int(str(raw).strip())
    except ValueError:
        return DEFAULT_POOL_SIZE
    return max(0, min(value, 32))


SCHEMA_FILE = Path(__file__).resolve().parent / "init_db.sql"

DEFAULT_MAJORS = [
    ("CS", "计算机科学与技术", "计算机学院", "计算机系统、算法与软件开发方向。"),
    ("SE", "软件工程", "软件学院", "软件开发、测试、运维与项目管理方向。"),
    ("DS", "数据科学与大数据技术", "数据科学学院", "数据分析、大数据平台与数据挖掘方向。"),
    ("AI", "人工智能", "人工智能学院", "机器学习、深度学习与智能系统方向。"),
    ("COMM", "通信工程", "通信与信息工程学院", "通信网络、移动通信与网络优化方向。"),
    ("EE", "电子信息工程", "电子工程学院", "电子系统、嵌入式与信号处理方向。"),
]

COURSE_MAJOR_PREFIXES = {
    "CS": "CS",
    "SE": "SE",
    "DS": "DS",
    "AI": "AI",
    "COMM": "COMM",
    "EE": "EE",
}


def build_default_course_teacher_pairs(teacher_ids, course_ids):
    """为默认学期生成演示用任课关系：课程按顺序轮流分配给教师。"""
    teachers = [int(item) for item in teacher_ids or []]
    courses = [int(item) for item in course_ids or []]
    if not teachers or not courses:
        return []
    return [(course_id, teachers[index % len(teachers)]) for index, course_id in enumerate(courses)]


class DatabaseManager:
    """负责连接 MySQL、创建数据库和数据表。"""

    def __init__(self, db_config=None, db_name=DB_NAME, pool_size=None):
        self.server_config = dict(db_config or DB_CONFIG)
        if not re.fullmatch(r"[A-Za-z0-9_]+", str(db_name)):
            raise ValueError("数据库名只能包含字母、数字和下划线。")
        self.db_name = db_name
        self.pool_size = resolve_pool_size() if pool_size is None else max(0, int(pool_size))
        self._pool = None
        self._pool_lock = threading.Lock()

    def connect_server(self):
        """连接 MySQL 服务，但不指定具体数据库，用于执行建库脚本。"""
        config = dict(self.server_config)
        config["cursorclass"] = DictCursor
        return pymysql.connect(**config)

    def connect_database(self):
        """返回当前教务库的连接（默认来自空闲连接池）；close() 时归还复用。"""
        pool = self._get_pool()
        if pool is None:
            return self._new_database_connection()
        return pool.acquire()

    def _new_database_connection(self):
        """新建一条真实连接，查询结果使用字典形式。"""
        config = dict(self.server_config)
        config["database"] = self.db_name
        config["cursorclass"] = DictCursor
        return pymysql.connect(**config)

    def _get_pool(self):
        """惰性创建连接池；pool_size 为 0 时返回 None（每次新建连接）。"""
        if self.pool_size <= 0:
            return None
        with self._pool_lock:
            if self._pool is None:
                self._pool = ConnectionPool(self._new_database_connection, max_idle=self.pool_size)
            return self._pool

    def close_pool(self):
        """关闭空闲连接池（服务停止时调用）。"""
        with self._pool_lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.close()

    def pool_stats(self):
        """返回当前连接池状态；未启用连接池时返回 None。"""
        pool = self._pool
        return pool.stats() if pool is not None else None

    def connect_migration_database(self):
        """仅供启动建表/迁移使用：允许执行包含多条 DDL 的初始化脚本。"""
        config = dict(self.server_config)
        config["database"] = self.db_name
        config["cursorclass"] = DictCursor
        config["client_flag"] = CLIENT.MULTI_STATEMENTS
        return pymysql.connect(**config)

    def init_database(self):
        """执行建库脚本，并对早期版本的表结构做兼容升级。"""
        schema_sql = self._schema_for_current_database()
        self._ensure_database_exists()

        connection = self.connect_migration_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT GET_LOCK('student_cms_schema_init', 30)")
                lock_result = cursor.fetchone()
                lock_value = next(iter(lock_result.values())) if isinstance(lock_result, dict) else lock_result[0]
                if lock_value != 1:
                    raise RuntimeError("数据库迁移锁等待超时，请稍后重试。")

                cursor.execute(schema_sql)
                while cursor.nextset():
                    pass

                self._seed_majors(cursor)
                self._seed_default_user(cursor)
                self._seed_announcements(cursor)
                self._migrate_users(cursor)
                self._migrate_classes(cursor)
                self._migrate_students(cursor)
                self._migrate_courses(cursor)
                self._migrate_announcements(cursor)
                self._migrate_enrollments(cursor)
                self._seed_course_teachers(cursor)
                self._ensure_enrollment_major_triggers(cursor)
            connection.commit()
        finally:
            connection.close()

    def _ensure_database_exists(self):
        """数据库不存在时创建；数据库已由容器或云数据库创建时不要求全局建库权限。"""
        connection = self.connect_server()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 1
                    FROM information_schema.SCHEMATA
                    WHERE SCHEMA_NAME = %s
                    """,
                    (self.db_name,),
                )
                if cursor.fetchone() is None:
                    cursor.execute(
                        f"""
                        CREATE DATABASE `{self.db_name}`
                        DEFAULT CHARACTER SET utf8mb4
                        COLLATE utf8mb4_unicode_ci
                        """
                    )
            connection.commit()
        finally:
            connection.close()

    def _schema_for_current_database(self):
        """读取建表脚本，并移除库级语句，使脚本可在指定目标库内执行。"""
        schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
        schema_sql = re.sub(
            r"(?is)\bCREATE\s+DATABASE\b.*?;",
            "",
            schema_sql,
        )
        schema_sql = re.sub(
            r"(?im)^\s*USE\s+(?:`[^`]+`|[A-Za-z0-9_]+)\s*;",
            "",
            schema_sql,
        )
        return schema_sql

    def list_tables(self):
        """返回当前数据库中的全部表名，用于初始化后的检查。"""
        connection = self.connect_database()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SHOW TABLES")
                rows = cursor.fetchall()
            return [next(iter(row.values())) for row in rows]
        finally:
            connection.close()

    def _column_exists(self, cursor, table_name, column_name):
        """判断指定字段是否已经存在。"""
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s
              AND TABLE_NAME = %s
              AND COLUMN_NAME = %s
            LIMIT 1
            """,
            (self.db_name, table_name, column_name),
        )
        return cursor.fetchone() is not None

    def _index_exists(self, cursor, table_name, index_name):
        """判断指定索引是否已经存在。"""
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.STATISTICS
            WHERE TABLE_SCHEMA = %s
              AND TABLE_NAME = %s
              AND INDEX_NAME = %s
            LIMIT 1
            """,
            (self.db_name, table_name, index_name),
        )
        return cursor.fetchone() is not None

    def _constraint_exists(self, cursor, table_name, constraint_name):
        """判断指定约束是否已经存在（含 MySQL CHECK 约束）。"""
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.TABLE_CONSTRAINTS
            WHERE CONSTRAINT_SCHEMA = %s
              AND TABLE_NAME = %s
              AND CONSTRAINT_NAME = %s
            LIMIT 1
            """,
            (self.db_name, table_name, constraint_name),
        )
        if cursor.fetchone() is not None:
            return True

        cursor.execute(
            """
            SELECT 1
            FROM information_schema.CHECK_CONSTRAINTS
            WHERE CONSTRAINT_SCHEMA = %s
              AND CONSTRAINT_NAME = %s
            LIMIT 1
            """,
            (self.db_name, constraint_name),
        )
        return cursor.fetchone() is not None

    def _add_column_if_missing(self, cursor, table_name, column_name, column_ddl):
        """缺少字段时执行 ALTER TABLE ADD COLUMN。"""
        if not self._column_exists(cursor, table_name, column_name):
            cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_ddl}")

    def _add_index_if_missing(self, cursor, table_name, index_name, index_ddl):
        """缺少索引时添加索引。"""
        if not self._index_exists(cursor, table_name, index_name):
            cursor.execute(f"ALTER TABLE {table_name} ADD {index_ddl}")

    def _add_constraint_if_missing(self, cursor, table_name, constraint_name, constraint_ddl):
        """缺少约束时添加约束。"""
        if not self._constraint_exists(cursor, table_name, constraint_name):
            cursor.execute(f"ALTER TABLE {table_name} ADD {constraint_ddl}")

    def _seed_majors(self, cursor):
        """写入默认专业字典；已存在的专业编码或名称不重复插入。"""
        cursor.executemany(
            """
            INSERT IGNORE INTO majors
                (major_code, major_name, department, description)
            VALUES (%s, %s, %s, %s)
            """,
            DEFAULT_MAJORS,
        )

    def _seed_default_user(self, cursor):
        """没有管理员时创建初始账号；生产环境应通过 ADMIN_PASSWORD 注入密码。"""
        initial_password = os.getenv("ADMIN_PASSWORD") or "admin123"
        cursor.execute(
            """
            INSERT IGNORE INTO users (username, password_hash, display_name, role)
            VALUES (%s, %s, %s, %s)
            """,
            ("admin", hash_password(initial_password), "系统管理员", "admin"),
        )

    def _seed_announcements(self, cursor):
        """公告表为空时写入一条系统欢迎公告，便于首次使用查看公告功能。"""
        cursor.execute("SELECT COUNT(*) AS total FROM announcements")
        row = cursor.fetchone()
        total = int(row["total"]) if isinstance(row, dict) else int(row[0])
        if total > 0:
            return
        cursor.execute(
            """
            INSERT INTO announcements
                (title, content, target_role, pinned, publisher_id, publisher_name)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                "欢迎使用教务管理系统",
                "系统已启用教学公告与操作审计功能：管理员可在“教学公告”发布通知并置顶，"
                "在“操作日志”查看登录与数据变更记录；教师和学生只能看到面向本人的公告。",
                "all",
                1,
                None,
                "系统",
            ),
        )

    def _migrate_users(self, cursor):
        """为旧版用户表补充学生档案绑定字段和外键。"""
        self._add_column_if_missing(
            cursor,
            "users",
            "status",
            "status VARCHAR(20) NOT NULL DEFAULT 'active' COMMENT '账号状态：active/disabled' AFTER role",
        )
        self._add_column_if_missing(
            cursor,
            "users",
            "student_id",
            "student_id INT DEFAULT NULL COMMENT '学生角色绑定的学生档案' AFTER status",
        )
        self._add_column_if_missing(
            cursor,
            "users",
            "teacher_id",
            "teacher_id INT DEFAULT NULL COMMENT '教师角色绑定的教师档案' AFTER student_id",
        )
        self._add_column_if_missing(
            cursor,
            "users",
            "last_login_at",
            "last_login_at DATETIME DEFAULT NULL COMMENT '最近登录时间' AFTER teacher_id",
        )
        self._add_index_if_missing(
            cursor,
            "users",
            "uk_users_teacher_id",
            "UNIQUE KEY uk_users_teacher_id (teacher_id)",
        )
        self._add_constraint_if_missing(
            cursor,
            "users",
            "fk_users_teacher",
            """
            CONSTRAINT fk_users_teacher
                FOREIGN KEY (teacher_id) REFERENCES teachers(id)
                ON DELETE SET NULL
                ON UPDATE CASCADE
            """,
        )
        self._add_index_if_missing(
            cursor,
            "users",
            "idx_users_status",
            "KEY idx_users_status (status)",
        )
        self._add_constraint_if_missing(
            cursor,
            "users",
            "chk_users_status",
            "CONSTRAINT chk_users_status CHECK (status IN ('active', 'disabled'))",
        )
        self._add_index_if_missing(
            cursor,
            "users",
            "uk_users_student_id",
            "UNIQUE KEY uk_users_student_id (student_id)",
        )
        self._add_constraint_if_missing(
            cursor,
            "users",
            "fk_users_student",
            """
            CONSTRAINT fk_users_student
                FOREIGN KEY (student_id) REFERENCES students(id)
                ON DELETE SET NULL
                ON UPDATE CASCADE
            """,
        )

    def _migrate_classes(self, cursor):
        """为旧班级表补充专业外键，并按原专业名称回填。"""
        self._add_column_if_missing(
            cursor,
            "classes",
            "major_id",
            "major_id INT DEFAULT NULL COMMENT '专业编号' AFTER major",
        )
        self._add_index_if_missing(
            cursor,
            "classes",
            "idx_classes_major_id",
            "KEY idx_classes_major_id (major_id)",
        )

        cursor.execute(
            """
            INSERT IGNORE INTO majors (major_code, major_name, description)
            SELECT CONCAT('OLD-', LEFT(SHA1(c.major), 12)),
                   c.major,
                   '由旧班级专业名称自动生成'
            FROM (
                SELECT DISTINCT major
                FROM classes
                WHERE major IS NOT NULL AND major <> ''
            ) c
            """
        )
        cursor.execute(
            """
            UPDATE classes c
            INNER JOIN majors m ON m.major_name = c.major
            SET c.major_id = m.id
            WHERE c.major_id IS NULL
            """
        )
        self._add_constraint_if_missing(
            cursor,
            "classes",
            "fk_classes_major",
            """
            CONSTRAINT fk_classes_major
                FOREIGN KEY (major_id) REFERENCES majors (id)
                ON DELETE RESTRICT
                ON UPDATE CASCADE
            """,
        )

    def _migrate_students(self, cursor):
        """把早期学生结构升级，并补充专业外键。"""
        self._add_column_if_missing(
            cursor,
            "students",
            "student_no",
            "student_no VARCHAR(30) DEFAULT NULL COMMENT '学号' AFTER id",
        )
        self._add_column_if_missing(
            cursor,
            "students",
            "class_id",
            "class_id INT DEFAULT NULL COMMENT '所属班级编号' AFTER description",
        )
        self._add_column_if_missing(
            cursor,
            "students",
            "major_id",
            "major_id INT DEFAULT NULL COMMENT '专业编号' AFTER class_id",
        )
        self._add_column_if_missing(
            cursor,
            "students",
            "status",
            "status VARCHAR(20) NOT NULL DEFAULT '在读' COMMENT '学籍状态' AFTER major_id",
        )
        self._add_column_if_missing(
            cursor,
            "students",
            "updated_at",
            "updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP "
            "ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间' AFTER created_at",
        )

        cursor.execute(
            """
            ALTER TABLE students
                MODIFY COLUMN student_no VARCHAR(30) DEFAULT NULL COMMENT '学号',
                MODIFY COLUMN name VARCHAR(50) NOT NULL COMMENT '姓名',
                MODIFY COLUMN gender VARCHAR(10) NOT NULL COMMENT '性别',
                MODIFY COLUMN age INT NOT NULL COMMENT '年龄',
                MODIFY COLUMN phone VARCHAR(30) NOT NULL COMMENT '联系方式',
                MODIFY COLUMN description VARCHAR(255) NOT NULL DEFAULT '无'
                    COMMENT '描述信息',
                MODIFY COLUMN class_id INT DEFAULT NULL COMMENT '所属班级编号',
                MODIFY COLUMN major_id INT DEFAULT NULL COMMENT '专业编号',
                MODIFY COLUMN status VARCHAR(20) NOT NULL DEFAULT '在读'
                    COMMENT '学籍状态'
            """
        )

        self._add_index_if_missing(
            cursor,
            "students",
            "uk_students_student_no",
            "UNIQUE KEY uk_students_student_no (student_no)",
        )
        self._add_index_if_missing(
            cursor,
            "students",
            "idx_students_name",
            "KEY idx_students_name (name)",
        )
        self._add_index_if_missing(
            cursor,
            "students",
            "idx_students_phone",
            "KEY idx_students_phone (phone)",
        )
        self._add_index_if_missing(
            cursor,
            "students",
            "idx_students_class_id",
            "KEY idx_students_class_id (class_id)",
        )
        self._add_index_if_missing(
            cursor,
            "students",
            "idx_students_major_id",
            "KEY idx_students_major_id (major_id)",
        )

        # 未单独设置专业时，优先从所属班级带出专业。
        cursor.execute(
            """
            UPDATE students s
            INNER JOIN classes c ON s.class_id = c.id
            SET s.major_id = c.major_id
            WHERE s.major_id IS NULL AND c.major_id IS NOT NULL
            """
        )

        self._add_constraint_if_missing(
            cursor,
            "students",
            "fk_students_class",
            """
            CONSTRAINT fk_students_class
                FOREIGN KEY (class_id) REFERENCES classes (id)
                ON DELETE SET NULL
                ON UPDATE CASCADE
            """,
        )
        self._add_constraint_if_missing(
            cursor,
            "students",
            "fk_students_major",
            """
            CONSTRAINT fk_students_major
                FOREIGN KEY (major_id) REFERENCES majors (id)
                ON DELETE RESTRICT
                ON UPDATE CASCADE
            """,
        )
        self._add_constraint_if_missing(
            cursor,
            "students",
            "chk_students_age",
            "CONSTRAINT chk_students_age CHECK (age BETWEEN 1 AND 120)",
        )
        self._add_constraint_if_missing(
            cursor,
            "students",
            "chk_students_status",
            """
            CONSTRAINT chk_students_status
                CHECK (status IN ('在读', '休学', '毕业', '退学'))
            """,
        )

    def _migrate_courses(self, cursor):
        """为课程表补充专业外键与课程容量，并按课程编号前缀回填。"""
        self._add_column_if_missing(
            cursor,
            "courses",
            "major_id",
            "major_id INT DEFAULT NULL COMMENT '开课专业；NULL表示公共课' AFTER course_type",
        )
        self._add_column_if_missing(
            cursor,
            "courses",
            "capacity",
            "capacity INT NOT NULL DEFAULT 60 COMMENT '课程容量（人数上限）' AFTER class_hours",
        )
        self._add_constraint_if_missing(
            cursor,
            "courses",
            "chk_courses_capacity",
            "CONSTRAINT chk_courses_capacity CHECK (capacity BETWEEN 1 AND 1000)",
        )
        self._add_index_if_missing(
            cursor,
            "courses",
            "idx_courses_major_id",
            "KEY idx_courses_major_id (major_id)",
        )

        for prefix, major_code in COURSE_MAJOR_PREFIXES.items():
            cursor.execute(
                """
                UPDATE courses c
                INNER JOIN majors m ON m.major_code = %s
                SET c.major_id = m.id
                WHERE c.major_id IS NULL AND c.course_no LIKE %s
                """,
                (major_code, f"{prefix}-%"),
            )

        self._add_constraint_if_missing(
            cursor,
            "courses",
            "fk_courses_major",
            """
            CONSTRAINT fk_courses_major
                FOREIGN KEY (major_id) REFERENCES majors (id)
                ON DELETE SET NULL
                ON UPDATE CASCADE
            """,
        )

    def _migrate_announcements(self, cursor):
        """为公告表补充定向班级字段与外键。"""
        self._add_column_if_missing(
            cursor,
            "announcements",
            "target_class_id",
            "target_class_id INT DEFAULT NULL COMMENT '定向班级；NULL表示不限班级' AFTER target_role",
        )
        self._add_index_if_missing(
            cursor,
            "announcements",
            "idx_announcements_target_class",
            "KEY idx_announcements_target_class (target_class_id)",
        )
        self._add_constraint_if_missing(
            cursor,
            "announcements",
            "fk_announcements_class",
            """
            CONSTRAINT fk_announcements_class
                FOREIGN KEY (target_class_id) REFERENCES classes (id)
                ON DELETE SET NULL
                ON UPDATE CASCADE
            """,
        )

    def _migrate_enrollments(self, cursor):
        """为旧版选课成绩表补充成绩锁定标记与选课容量查询用的复合索引。"""
        self._add_column_if_missing(
            cursor,
            "enrollments",
            "score_locked",
            "score_locked TINYINT NOT NULL DEFAULT 0 COMMENT '成绩锁定：1已锁定 0未锁定' AFTER status",
        )
        self._add_constraint_if_missing(
            cursor,
            "enrollments",
            "chk_enrollments_score_locked",
            "CONSTRAINT chk_enrollments_score_locked CHECK (score_locked IN (0, 1))",
        )
        # 容量校验、选课统计与教师任教课程查询都按（课程、学期、状态）过滤
        self._add_index_if_missing(
            cursor,
            "enrollments",
            "idx_enrollments_course_semester_status",
            "KEY idx_enrollments_course_semester_status (course_id, semester, status)",
        )

    def _seed_course_teachers(self, cursor):
        """任课关系为空时按默认学期初始化演示任课数据。

        仅在数据库中已有教师和课程时生效，已有任课关系时不覆盖。
        """
        cursor.execute("SELECT COUNT(*) AS total FROM course_teachers")
        row = cursor.fetchone()
        total = int(row["total"]) if isinstance(row, dict) else int(row[0])
        if total > 0:
            return

        cursor.execute("SELECT id FROM teachers ORDER BY id ASC")
        teacher_ids = [int(item["id"]) if isinstance(item, dict) else int(item[0]) for item in cursor.fetchall()]
        cursor.execute("SELECT id FROM courses ORDER BY id ASC")
        course_ids = [int(item["id"]) if isinstance(item, dict) else int(item[0]) for item in cursor.fetchall()]
        pairs = build_default_course_teacher_pairs(teacher_ids, course_ids)
        if not pairs:
            return

        semester = default_semester()
        cursor.executemany(
            """
            INSERT IGNORE INTO course_teachers (course_id, teacher_id, semester)
            VALUES (%s, %s, %s)
            """,
            [(course_id, teacher_id, semester) for course_id, teacher_id in pairs],
        )

    def _ensure_enrollment_major_triggers(self, cursor):
        """在数据库层兜底校验选课专业和学生状态。"""
        declarations = """
                DECLARE v_student_major INT;
                DECLARE v_course_major INT;
                DECLARE v_student_status VARCHAR(20);
        """

        validation_body = """
                SELECT major_id, status
                  INTO v_student_major, v_student_status
                FROM students
                WHERE id = NEW.student_id;

                SELECT major_id INTO v_course_major
                FROM courses
                WHERE id = NEW.course_id;

                IF v_student_status <> '在读' THEN
                    SIGNAL SQLSTATE '45000'
                        SET MESSAGE_TEXT = '只有在读学生才能选课';
                END IF;

                IF v_student_major IS NULL THEN
                    SIGNAL SQLSTATE '45000'
                        SET MESSAGE_TEXT = '学生尚未设置专业，不能选课';
                END IF;

                IF v_course_major IS NOT NULL
                   AND v_course_major <> v_student_major THEN
                    SIGNAL SQLSTATE '45000'
                        SET MESSAGE_TEXT = '该课程不是该学生专业课程或公共课程';
                END IF;
        """

        insert_sql = f"""
            CREATE TRIGGER trg_enrollment_major_insert
            BEFORE INSERT ON enrollments
            FOR EACH ROW
            BEGIN
        {declarations}
        {validation_body}
            END
        """

        update_sql = f"""
            CREATE TRIGGER trg_enrollment_major_update
            BEFORE UPDATE ON enrollments
            FOR EACH ROW
            BEGIN
        {declarations}

                -- 录入或修改成绩时学生和课程关联不变，不重复执行选课限制；
                -- 只有调整学生或课程时才重新校验。
                IF NEW.student_id <> OLD.student_id
                   OR NEW.course_id <> OLD.course_id THEN
        {validation_body}
                END IF;
            END
        """

        self._replace_trigger(
            cursor,
            "trg_enrollment_major_insert",
            insert_sql,
        )
        self._replace_trigger(
            cursor,
            "trg_enrollment_major_update",
            update_sql,
        )

    def _trigger_exists(self, cursor, trigger_name):
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.TRIGGERS
            WHERE TRIGGER_SCHEMA = DATABASE()
              AND TRIGGER_NAME = %s
            LIMIT 1
            """,
            (trigger_name,),
        )
        return cursor.fetchone() is not None

    def _replace_trigger(self, cursor, trigger_name, create_sql):
        """幂等创建触发器，并兼容并发初始化时的 1359 错误。"""
        if self._trigger_exists(cursor, trigger_name):
            cursor.execute(f"DROP TRIGGER `{trigger_name}`")

        try:
            cursor.execute(create_sql)
        except pymysql.err.MySQLError as error:
            if error.args[0] != 1359:
                raise
            cursor.execute(f"DROP TRIGGER IF EXISTS `{trigger_name}`")
            cursor.execute(create_sql)
