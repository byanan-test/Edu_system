"""Web 层写入校验：用户账号构建、专业引用校验、选课约束校验。"""

from dao.course_dao import CourseDAO
from dao.enrollment_dao import EnrollmentDAO
from dao.major_dao import MajorDAO
from dao.student_dao import StudentDAO
from dao.teacher_dao import TeacherDAO
from dao.user_dao import UserDAO
from models.enrollment import Enrollment
from models.user import User
from password_utils import hash_password
from web.web_helpers import (
    clean_text,
    parse_optional_id,
    parse_optional_score,
    require_text,
    validate_password,
)


def build_user(data, existing=None, db=None):
    """根据请求数据构建用户实体；编辑时密码留空表示不修改。"""
    username = require_text(data, "username", "登录账号")
    display_name = clean_text(data.get("display_name")) or username
    role = clean_text(data.get("role")) or (existing.role if existing else "teacher")
    if role not in User.ROLES:
        raise ValueError("角色只能是管理员、教师或学生。")

    status = clean_text(data.get("status")) or (existing.status if existing else "active")
    if status not in User.STATUSES:
        raise ValueError("账号状态只能是启用或停用。")

    student_id = parse_optional_id(data.get("student_id"))
    if role == "student":
        if student_id is None:
            raise ValueError("学生账号必须关联一名学生档案。")
        if db is None:
            raise ValueError("缺少数据库连接，无法校验学生档案。")
        student = StudentDAO(db).get_by_id(student_id)
        if student is None:
            raise ValueError("关联的学生档案不存在，请重新选择。")

        duplicate = UserDAO(db).get_by_student_id(
            student_id,
            exclude_id=existing.uid if existing else None,
        )
        if duplicate is not None:
            raise ValueError("该学生已经绑定登录账号，不能重复绑定。")
    else:
        student_id = None

    teacher_id = parse_optional_id(data.get("teacher_id"))
    if role == "teacher":
        if teacher_id is not None:
            if db is None:
                raise ValueError("缺少数据库连接，无法校验教师档案。")
            teacher = TeacherDAO(db).get_by_id(teacher_id)
            if teacher is None:
                raise ValueError("关联的教师档案不存在，请重新选择。")
            duplicate = UserDAO(db).get_by_teacher_id(
                teacher_id,
                exclude_id=existing.uid if existing else None,
            )
            if duplicate is not None:
                raise ValueError("该教师已经绑定登录账号，不能重复绑定。")
    else:
        teacher_id = None

    password = clean_text(data.get("password"))
    if existing is None:
        validate_password(password)
        password_hash = hash_password(password)
    elif password:
        validate_password(password)
        password_hash = hash_password(password)
    else:
        password_hash = existing.password_hash

    return User(
        uid=existing.uid if existing else None,
        username=username,
        password_hash=password_hash,
        display_name=display_name,
        role=role,
        student_id=student_id,
        teacher_id=teacher_id,
        status=status,
    )


def validate_major_reference(db, resource, data):
    """校验班级/学生/课程提交的专业 ID，并补齐班级冗余专业名称。"""
    if resource not in ("classes", "students", "courses"):
        return

    major_id = parse_optional_id(data.get("major_id"))
    data["major_id"] = major_id

    if resource in ("classes", "students") and major_id is None:
        raise ValueError("请选择专业。")

    if major_id is not None:
        major = MajorDAO(db).get_by_id(major_id)
        if major is None:
            raise ValueError("所选专业不存在，请重新选择。")
        if resource == "classes":
            data["major"] = major.major_name


def validate_enrollment_course(db, student_id, course_id):
    """应用层选课约束：学生只能选本专业课或公共课。"""
    connection = db.connect_database()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.major_id AS student_major_id,
                       s.status AS student_status,
                       c.major_id AS course_major_id,
                       s.name AS student_name,
                       c.course_name AS course_name
                FROM students s
                INNER JOIN courses c ON c.id = %s
                WHERE s.id = %s
                """,
                (course_id, student_id),
            )
            row = cursor.fetchone()
    finally:
        connection.close()

    if row is None:
        raise ValueError("学生或课程不存在，请刷新后重试。")

    if row["student_status"] != "在读":
        raise ValueError(f"只有“在读”状态的学生才能选课，该学生当前状态为“{row['student_status']}”。")

    if row["student_major_id"] is None:
        raise ValueError("该学生尚未设置专业，请先在学生管理中选择专业。")

    course_major_id = row["course_major_id"]
    if course_major_id is not None and course_major_id != row["student_major_id"]:
        raise ValueError("只能选择该学生所属专业的课程，或专业为空的公共课程。")


def apply_teacher_scores(enrollment, data):
    """把教师提交的平时/考试成绩写入选课记录，并自动计算总评与状态。"""
    if enrollment.status == "已退课":
        raise ValueError("已退课学生不能录入成绩。")
    usual_score = parse_optional_score(data.get("usual_score"), "平时成绩")
    exam_score = parse_optional_score(data.get("exam_score"), "考试成绩")
    final_score = Enrollment.calculate_final(usual_score, exam_score)
    enrollment.usual_score = usual_score
    enrollment.exam_score = exam_score
    enrollment.final_score = final_score
    enrollment.status = Enrollment.resolve_status(enrollment.status, final_score)
    return enrollment


def validate_course_capacity(db, course_id, semester, exclude_id=None, pending=0):
    """校验课程容量：未退课人数达到容量上限时拒绝继续选课。

    pending 表示尚未写入数据库、但本次批量操作已确认占用的名额（用于导入预校验）。
    """
    course = CourseDAO(db).get_by_id(course_id)
    if course is None:
        raise ValueError("课程不存在，请刷新后重试。")
    capacity = course.capacity or 60
    enrolled = EnrollmentDAO(db).count_active_by_course(course_id, semester, exclude_id=exclude_id)
    enrolled += max(0, int(pending or 0))
    if enrolled >= capacity:
        raise ValueError(f"课程容量已满（已选 {enrolled}/{capacity} 人），无法继续选课。")
