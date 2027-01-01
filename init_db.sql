-- 教务管理系统数据库初始化脚本
-- 适用 MySQL 8.x；脚本可重复执行，不会删除已有数据库和数据表。

CREATE DATABASE IF NOT EXISTS student_cms
    DEFAULT CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE student_cms;

-- 0. 专业字典表
CREATE TABLE IF NOT EXISTS majors (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '专业编号',
    major_code VARCHAR(30) NOT NULL COMMENT '专业编码',
    major_name VARCHAR(50) NOT NULL COMMENT '专业名称',
    department VARCHAR(100) DEFAULT NULL COMMENT '所属院系',
    description VARCHAR(255) NOT NULL DEFAULT '无' COMMENT '专业说明',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_majors_code (major_code),
    UNIQUE KEY uk_majors_name (major_name)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '专业字典表';

-- 1. 班级表
-- major 保留专业名称用于兼容旧界面；major_id 是正式外键。
CREATE TABLE IF NOT EXISTS classes (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '班级编号',
    class_no VARCHAR(30) NOT NULL COMMENT '班级编号（业务编号）',
    class_name VARCHAR(50) NOT NULL COMMENT '班级名称',
    grade VARCHAR(20) NOT NULL COMMENT '年级，例如 2026级',
    major VARCHAR(50) NOT NULL COMMENT '专业名称（冗余展示字段）',
    major_id INT DEFAULT NULL COMMENT '专业编号',
    head_teacher VARCHAR(50) DEFAULT NULL COMMENT '班主任姓名',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_classes_class_no (class_no),
    KEY idx_classes_major_id (major_id),
    CONSTRAINT fk_classes_major
        FOREIGN KEY (major_id) REFERENCES majors (id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '班级信息表';

-- 2. 学生表
-- class_id 允许为空；major_id 可由班级自动带出，也允许单独指定。
CREATE TABLE IF NOT EXISTS students (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '学生编号',
    student_no VARCHAR(30) DEFAULT NULL COMMENT '学号',
    name VARCHAR(50) NOT NULL COMMENT '姓名',
    gender VARCHAR(10) NOT NULL COMMENT '性别',
    age INT NOT NULL COMMENT '年龄',
    phone VARCHAR(30) NOT NULL COMMENT '联系方式',
    description VARCHAR(255) NOT NULL DEFAULT '无' COMMENT '描述信息',
    class_id INT DEFAULT NULL COMMENT '所属班级编号',
    major_id INT DEFAULT NULL COMMENT '专业编号',
    status VARCHAR(20) NOT NULL DEFAULT '在读' COMMENT '学籍状态',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_students_student_no (student_no),
    KEY idx_students_name (name),
    KEY idx_students_phone (phone),
    KEY idx_students_class_id (class_id),
    KEY idx_students_major_id (major_id),
    CONSTRAINT fk_students_class
        FOREIGN KEY (class_id) REFERENCES classes (id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT fk_students_major
        FOREIGN KEY (major_id) REFERENCES majors (id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT chk_students_age
        CHECK (age BETWEEN 1 AND 120),
    CONSTRAINT chk_students_status
        CHECK (status IN ('在读', '休学', '毕业', '退学'))
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '学生信息表';

-- 3. 课程表
-- major_id 为空表示公共课程，可面向所有专业；非空表示该专业课程。
CREATE TABLE IF NOT EXISTS courses (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '课程编号',
    course_no VARCHAR(30) NOT NULL COMMENT '课程编号（业务编号）',
    course_name VARCHAR(50) NOT NULL COMMENT '课程名称',
    credit DECIMAL(3, 1) NOT NULL DEFAULT 0.0 COMMENT '学分',
    class_hours INT NOT NULL DEFAULT 0 COMMENT '学时',
    capacity INT NOT NULL DEFAULT 60 COMMENT '课程容量（人数上限）',
    course_type VARCHAR(20) NOT NULL DEFAULT '必修' COMMENT '课程类型',
    major_id INT DEFAULT NULL COMMENT '开课专业；NULL表示公共/不限专业',
    description VARCHAR(255) NOT NULL DEFAULT '无' COMMENT '课程描述',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_courses_course_no (course_no),
    KEY idx_courses_name (course_name),
    KEY idx_courses_major_id (major_id),
    CONSTRAINT fk_courses_major
        FOREIGN KEY (major_id) REFERENCES majors (id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT chk_courses_credit
        CHECK (credit BETWEEN 0 AND 10),
    CONSTRAINT chk_courses_hours
        CHECK (class_hours BETWEEN 0 AND 1000),
    CONSTRAINT chk_courses_capacity
        CHECK (capacity BETWEEN 1 AND 1000),
    CONSTRAINT chk_courses_type
        CHECK (course_type IN ('必修', '选修', '公共课', '实践课'))
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '课程信息表';

-- 4. 选课与成绩表
-- 同一学生在同一学期可以选择同一门课一次；重修时可使用新的学期记录。
CREATE TABLE IF NOT EXISTS enrollments (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '选课记录编号',
    student_id INT NOT NULL COMMENT '学生编号',
    course_id INT NOT NULL COMMENT '课程编号',
    semester VARCHAR(20) NOT NULL COMMENT '学期，例如 2026-2027-1',
    usual_score DECIMAL(5, 2) DEFAULT NULL COMMENT '平时成绩',
    exam_score DECIMAL(5, 2) DEFAULT NULL COMMENT '考试成绩',
    final_score DECIMAL(5, 2) DEFAULT NULL COMMENT '总评成绩',
    status VARCHAR(20) NOT NULL DEFAULT '已选课' COMMENT '选课状态',
    score_locked TINYINT NOT NULL DEFAULT 0 COMMENT '成绩锁定：1已锁定 0未锁定',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_enrollment_student_course_semester
        (student_id, course_id, semester),
    KEY idx_enrollments_course_id (course_id),
    KEY idx_enrollments_semester (semester),
    KEY idx_enrollments_course_semester_status (course_id, semester, status),
    CONSTRAINT fk_enrollments_student
        FOREIGN KEY (student_id) REFERENCES students (id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_enrollments_course
        FOREIGN KEY (course_id) REFERENCES courses (id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT chk_enrollments_usual_score
        CHECK (usual_score IS NULL OR usual_score BETWEEN 0 AND 100),
    CONSTRAINT chk_enrollments_exam_score
        CHECK (exam_score IS NULL OR exam_score BETWEEN 0 AND 100),
    CONSTRAINT chk_enrollments_final_score
        CHECK (final_score IS NULL OR final_score BETWEEN 0 AND 100),
    CONSTRAINT chk_enrollments_status
        CHECK (status IN ('已选课', '已退课', '已完成', '不及格')),
    CONSTRAINT chk_enrollments_score_locked
        CHECK (score_locked IN (0, 1))
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '选课与成绩表';

-- 5. 教师档案表
CREATE TABLE IF NOT EXISTS teachers (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '教师编号',
    teacher_no VARCHAR(30) DEFAULT NULL COMMENT '工号',
    name VARCHAR(50) NOT NULL COMMENT '教师姓名',
    department VARCHAR(100) DEFAULT NULL COMMENT '所属院系',
    title VARCHAR(50) DEFAULT NULL COMMENT '职称',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_teachers_no (teacher_no),
    KEY idx_teachers_name (name)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '教师档案表';

-- 6. 系统用户表
-- 用于 Web 端登录与角色权限控制；密码使用 PBKDF2 哈希存储。
CREATE TABLE IF NOT EXISTS users (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '用户编号',
    username VARCHAR(50) NOT NULL COMMENT '登录账号',
    password_hash VARCHAR(255) NOT NULL COMMENT '密码哈希',
    display_name VARCHAR(50) NOT NULL COMMENT '显示名称',
    role VARCHAR(20) NOT NULL DEFAULT 'teacher' COMMENT '角色：admin/teacher/student',
    status VARCHAR(20) NOT NULL DEFAULT 'active' COMMENT '账号状态：active/disabled',
    student_id INT DEFAULT NULL COMMENT '学生角色绑定的学生档案',
    teacher_id INT DEFAULT NULL COMMENT '教师角色绑定的教师档案',
    last_login_at DATETIME DEFAULT NULL COMMENT '最近登录时间',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_users_username (username),
    UNIQUE KEY uk_users_student_id (student_id),
    UNIQUE KEY uk_users_teacher_id (teacher_id),
    KEY idx_users_status (status),
    CONSTRAINT fk_users_student
        FOREIGN KEY (student_id) REFERENCES students(id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT fk_users_teacher
        FOREIGN KEY (teacher_id) REFERENCES teachers(id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT chk_users_role CHECK (role IN ('admin', 'teacher', 'student')),
    CONSTRAINT chk_users_status CHECK (status IN ('active', 'disabled'))
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '系统用户表';

-- 7. 教师-班级授权关系表
CREATE TABLE IF NOT EXISTS teacher_class_assignments (
    teacher_id INT NOT NULL COMMENT '教师编号',
    class_id INT NOT NULL COMMENT '授权班级编号',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (teacher_id, class_id),
    KEY idx_teacher_class_class_id (class_id),
    CONSTRAINT fk_tca_teacher
        FOREIGN KEY (teacher_id) REFERENCES teachers(id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_tca_class
        FOREIGN KEY (class_id) REFERENCES classes(id)
        ON DELETE CASCADE
        ON UPDATE CASCADE
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '教师可管理班级授权表';

-- 8. 教学公告表
-- target_role 控制公告可见范围：all 全体、teacher 教师、student 学生；
-- target_class_id 非空时表示定向到指定班级，仅该班级学生/授权教师可见。
CREATE TABLE IF NOT EXISTS announcements (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '公告编号',
    title VARCHAR(100) NOT NULL COMMENT '公告标题',
    content TEXT NOT NULL COMMENT '公告内容',
    target_role VARCHAR(20) NOT NULL DEFAULT 'all' COMMENT '面向对象：all/teacher/student',
    target_class_id INT DEFAULT NULL COMMENT '定向班级；NULL表示不限班级',
    pinned TINYINT NOT NULL DEFAULT 0 COMMENT '是否置顶：1是 0否',
    publisher_id INT DEFAULT NULL COMMENT '发布人账号编号',
    publisher_name VARCHAR(50) NOT NULL DEFAULT '系统' COMMENT '发布人显示名称',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    KEY idx_announcements_target (target_role),
    KEY idx_announcements_target_class (target_class_id),
    KEY idx_announcements_pinned (pinned),
    KEY idx_announcements_created_at (created_at),
    CONSTRAINT fk_announcements_class
        FOREIGN KEY (target_class_id) REFERENCES classes (id)
        ON DELETE SET NULL
        ON UPDATE CASCADE,
    CONSTRAINT chk_announcements_target
        CHECK (target_role IN ('all', 'teacher', 'student')),
    CONSTRAINT chk_announcements_pinned
        CHECK (pinned IN (0, 1))
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '教学公告表';

-- 9. 操作审计日志表
-- 记录登录、增删改、导入导出等关键操作；不设置外键，账号删除后日志仍保留。
CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '日志编号',
    user_id INT DEFAULT NULL COMMENT '操作人账号编号，未登录为空',
    username VARCHAR(50) NOT NULL DEFAULT '' COMMENT '操作人账号',
    role VARCHAR(20) NOT NULL DEFAULT '' COMMENT '操作人角色',
    action VARCHAR(30) NOT NULL COMMENT '动作类型',
    resource VARCHAR(30) NOT NULL DEFAULT '' COMMENT '业务模块',
    resource_id VARCHAR(40) NOT NULL DEFAULT '' COMMENT '业务记录编号',
    detail VARCHAR(255) NOT NULL DEFAULT '' COMMENT '操作说明',
    status VARCHAR(10) NOT NULL DEFAULT 'success' COMMENT '结果：success/failed',
    ip VARCHAR(45) NOT NULL DEFAULT '' COMMENT '来源 IP',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '操作时间',
    KEY idx_audit_logs_action (action),
    KEY idx_audit_logs_username (username),
    KEY idx_audit_logs_created_at (created_at),
    CONSTRAINT chk_audit_logs_status
        CHECK (status IN ('success', 'failed'))
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '操作审计日志表';

-- 10. 系统设置表
-- 以键值形式保存选课时间窗等运行配置。
CREATE TABLE IF NOT EXISTS system_settings (
    setting_key VARCHAR(50) PRIMARY KEY COMMENT '设置项键名',
    setting_value VARCHAR(255) NOT NULL DEFAULT '' COMMENT '设置项值',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间'
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '系统设置表';

-- 11. 教师任课关系表
-- 任课关系决定教师可任教的课程与学期；与教师-班级授权取交集决定可管理的学生范围。
CREATE TABLE IF NOT EXISTS course_teachers (
    id INT PRIMARY KEY AUTO_INCREMENT COMMENT '任课关系编号',
    course_id INT NOT NULL COMMENT '课程编号',
    teacher_id INT NOT NULL COMMENT '教师编号',
    semester VARCHAR(20) NOT NULL COMMENT '学期，例如 2026-2027-1',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    UNIQUE KEY uk_course_teachers_course_teacher_semester (course_id, teacher_id, semester),
    KEY idx_course_teachers_teacher_semester (teacher_id, semester),
    KEY idx_course_teachers_course_semester (course_id, semester),
    CONSTRAINT fk_course_teachers_course
        FOREIGN KEY (course_id) REFERENCES courses (id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_course_teachers_teacher
        FOREIGN KEY (teacher_id) REFERENCES teachers (id)
        ON DELETE CASCADE
        ON UPDATE CASCADE
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = '教师任课关系表';
