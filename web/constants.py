"""Web 层共享常量：资源到 DAO 的映射、资源中文标签与教师可写资源集合。"""

from dao.class_dao import ClassDAO
from dao.course_dao import CourseDAO
from dao.enrollment_dao import EnrollmentDAO
from dao.major_dao import MajorDAO
from dao.student_dao import StudentDAO
from dao.teacher_dao import TeacherDAO

# 教师角色只能维护授权班级内的学生与选课成绩
TEACHER_WRITABLE_RESOURCES = {"students", "enrollments"}

RESOURCE_DAO = {
    "majors": MajorDAO,
    "classes": ClassDAO,
    "students": StudentDAO,
    "teachers": TeacherDAO,
    "courses": CourseDAO,
    "enrollments": EnrollmentDAO,
}

RESOURCE_LABELS = {
    "majors": "专业",
    "classes": "班级",
    "students": "学生",
    "teachers": "教师",
    "courses": "课程",
    "enrollments": "选课成绩",
    "course_teachers": "任课关系",
    "announcements": "教学公告",
    "users": "用户账号",
    "settings": "选课设置",
    "audit_logs": "操作日志",
}
