"""Web 层权限辅助：教师授权班级范围。"""

from dao.teacher_dao import TeacherDAO


def get_teacher_class_ids(db, current_user):
    """返回教师账号授权班级；非教师返回 None，未绑定/未授权返回空列表。"""
    if current_user.get("role") != "teacher":
        return None
    teacher_id = current_user.get("teacher_id")
    if not teacher_id:
        return []
    return TeacherDAO(db).get_class_ids(teacher_id)
