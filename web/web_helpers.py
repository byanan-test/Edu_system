"""Web 层公共辅助：参数解析、实体构建、校验与序列化。

从 web_app.py 拆分而来，保持纯函数风格，便于单元测试与复用。
"""

import re

from pymysql.err import DataError, IntegrityError, OperationalError

from models.announcement import Announcement
from models.classes import SchoolClass
from models.course import Course
from models.enrollment import Enrollment
from models.major import Major
from models.students import Student
from models.teacher import Teacher


SEMESTER_PATTERN = re.compile(r"^\d{4}-\d{4}-[12]$")

LIST_FILTER_KEYS = {
    "majors": (),
    "classes": ("major_id", "grade"),
    "students": ("major_id", "class_id", "status"),
    "courses": ("major_id", "course_type"),
    "enrollments": ("semester", "status", "student_id", "course_id"),
}


def build_in_condition(column, ids):
    """为后端硬编码列生成 IN 条件，调用方不得把前端字段直接传入 column。"""
    ids = list(ids or [])
    if not ids:
        raise ValueError("IN 条件至少需要一个值")
    placeholders = ", ".join(["%s"] * len(ids))
    return f"{column} IN ({placeholders})", list(ids)


def user_to_dict(user):
    """把用户实体转换为前端可用的字典，不包含密码哈希。"""
    return {
        "id": user.uid,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "role_label": user.role_label,
        "student_id": getattr(user, "student_id", None),
        "student_name": getattr(user, "student_name", None),
        "student_no": getattr(user, "student_no", None),
        "teacher_id": getattr(user, "teacher_id", None),
        "teacher_name": getattr(user, "teacher_name", None),
        "teacher_no": getattr(user, "teacher_no", None),
        "status": getattr(user, "status", "active"),
        "status_label": getattr(user, "status_label", "启用"),
        "last_login_at": getattr(user, "last_login_at", None),
    }


def extract_filters(resource, query):
    """从查询参数中提取该模块支持的筛选条件。"""
    filters = {}
    for key in LIST_FILTER_KEYS.get(resource, ()):
        value = query.get(key, [""])[0].strip()
        if value:
            filters[key] = value
    if resource == "courses" and filters.get("major_id") == "public":
        filters.pop("major_id")
        filters["public_only"] = "1"
    return filters


def clean_text(value):
    """把空字符串统一转换为 None，并去除首尾空格。"""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_int(value, field_name, minimum=None, maximum=None):
    """解析整数。"""
    text = clean_text(value)
    if text is None:
        raise ValueError(f"请输入{field_name}。")
    try:
        number = int(text)
    except ValueError as exc:
        raise ValueError(f"{field_name}必须是整数。") from exc

    if minimum is not None and number < minimum:
        raise ValueError(f"{field_name}不能小于 {minimum}。")
    if maximum is not None and number > maximum:
        raise ValueError(f"{field_name}不能大于 {maximum}。")
    return number


def parse_float(value, field_name, minimum=None, maximum=None):
    """解析小数。"""
    text = clean_text(value)
    if text is None:
        raise ValueError(f"请输入{field_name}。")
    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f"{field_name}必须是数字。") from exc

    if minimum is not None and number < minimum:
        raise ValueError(f"{field_name}不能小于 {minimum}。")
    if maximum is not None and number > maximum:
        raise ValueError(f"{field_name}不能大于 {maximum}。")
    return number


def parse_optional_score(value, field_name):
    """解析可空成绩。"""
    text = clean_text(value)
    if text is None:
        return None
    return parse_float(text, field_name, 0, 100)


def parse_optional_id(value):
    """解析可空外键 ID。"""
    text = clean_text(value)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise ValueError("关联编号格式不正确。") from exc


def parse_semester(value):
    """校验并返回学期文本，格式如 2026-2027-1。"""
    semester = clean_text(value)
    if semester is None:
        raise ValueError("请输入学期。")
    if not SEMESTER_PATTERN.fullmatch(semester):
        raise ValueError("学期格式不正确，应为 2026-2027-1 或 2026-2027-2。")
    return semester


def parse_optional_int(value, field_name, minimum=None, maximum=None):
    """解析可空整数。"""
    text = clean_text(value)
    if text is None:
        return None
    try:
        number = int(text)
    except ValueError as exc:
        raise ValueError(f"{field_name}必须是整数。") from exc

    if minimum is not None and number < minimum:
        raise ValueError(f"{field_name}不能小于 {minimum}。")
    if maximum is not None and number > maximum:
        raise ValueError(f"{field_name}不能大于 {maximum}。")
    return number


def parse_flag(value, field_name="标记"):
    """解析 0/1 开关字段，兼容布尔值与常见字符串写法。"""
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        return 1 if value else 0
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return 1
    if text in ("0", "false", "no", "off"):
        return 0
    raise ValueError(f"{field_name}只能是 0 或 1。")


def serialize(obj):
    """把实体对象转换为 JSON 字典，并统一主键字段为 id。"""
    data = vars(obj).copy()
    data["id"] = (
        getattr(obj, "id", None)
        or getattr(obj, "cid", None)
        or getattr(obj, "sid", None)
        or getattr(obj, "tid", None)
        or getattr(obj, "eid", None)
        or getattr(obj, "mid", None)
    )
    return data


def friendly_db_error(exc):
    """把数据库约束异常转换为中文提示。"""
    if isinstance(exc, IntegrityError):
        code = exc.args[0] if exc.args else None
        if code == 1062:
            return "数据重复：业务编号、学号或同一学期的选课记录不能重复。"
        if code == 1452:
            return "关联数据不存在：请检查所选班级、学生或课程是否有效。"
        if code == 1451:
            return "该数据仍被其他记录引用，不能直接删除；请先处理关联数据。"
        if code == 1048:
            return "必填字段不能为空。"
    if isinstance(exc, DataError):
        code = exc.args[0] if exc.args else None
        if code == 1406:
            return "输入内容过长，请缩短后重试。"
        if code == 1366:
            return "数据格式不正确，请检查输入内容。"
        if code == 1264:
            return "数值超出允许范围，请检查后重试。"
    if isinstance(exc, OperationalError):
        code = exc.args[0] if exc.args else None
        if code == 1644 and len(exc.args) > 1:
            return str(exc.args[1])
        if code in (3819, 4025):
            return "数据不符合字段约束（如年龄、学分、成绩范围或状态取值），请检查后重试。"
    return str(exc)


def require_text(data, field_name, label):
    """读取必填文本字段，缺失时抛出中文提示。"""
    value = clean_text(data.get(field_name))
    if value is None:
        raise ValueError(f"请输入{label}。")
    return value


def validate_password(password):
    """校验应用账号密码长度。"""
    if not password:
        raise ValueError("请输入密码。")
    if len(password) < 6:
        raise ValueError("密码长度不能少于 6 位。")
    return password


def build_model(resource, data, resource_id=None):
    """根据前端 JSON 创建对应的实体对象。"""
    if resource == "majors":
        return Major(
            mid=resource_id,
            major_code=require_text(data, "major_code", "专业编码"),
            major_name=require_text(data, "major_name", "专业名称"),
            department=clean_text(data.get("department")),
            description=clean_text(data.get("description")) or "无",
        )

    if resource == "classes":
        return SchoolClass(
            cid=resource_id,
            class_no=require_text(data, "class_no", "班级编号"),
            class_name=require_text(data, "class_name", "班级名称"),
            grade=require_text(data, "grade", "年级"),
            major=clean_text(data.get("major")) or "",
            head_teacher=clean_text(data.get("head_teacher")),
            major_id=parse_optional_id(data.get("major_id")),
        )

    if resource == "students":
        return Student(
            sid=resource_id,
            student_no=clean_text(data.get("student_no")),
            name=require_text(data, "name", "姓名"),
            gender=require_text(data, "gender", "性别"),
            age=parse_int(data.get("age"), "年龄", 1, 120),
            phone=require_text(data, "phone", "联系方式"),
            description=clean_text(data.get("description")) or "无",
            class_id=parse_optional_id(data.get("class_id")),
            major_id=parse_optional_id(data.get("major_id")),
            status=clean_text(data.get("status")) or "在读",
        )

    if resource == "teachers":
        return Teacher(
            tid=resource_id,
            teacher_no=clean_text(data.get("teacher_no")),
            name=require_text(data, "name", "教师姓名"),
            department=clean_text(data.get("department")),
            title=clean_text(data.get("title")),
        )

    if resource == "courses":
        capacity_text = clean_text(data.get("capacity"))
        capacity = 60 if capacity_text is None else parse_int(capacity_text, "课程容量", 1, 1000)
        return Course(
            cid=resource_id,
            course_no=require_text(data, "course_no", "课程编号"),
            course_name=require_text(data, "course_name", "课程名称"),
            credit=parse_float(data.get("credit"), "学分", 0, 10),
            class_hours=parse_int(data.get("class_hours"), "学时", 0, 1000),
            capacity=capacity,
            course_type=clean_text(data.get("course_type")) or "必修",
            description=clean_text(data.get("description")) or "无",
            major_id=parse_optional_id(data.get("major_id")),
        )

    if resource == "enrollments":
        usual_score = parse_optional_score(data.get("usual_score"), "平时成绩")
        exam_score = parse_optional_score(data.get("exam_score"), "考试成绩")
        final_score = Enrollment.calculate_final(usual_score, exam_score)
        status = clean_text(data.get("status")) or "已选课"
        semester = parse_semester(data.get("semester"))
        return Enrollment(
            eid=resource_id,
            student_id=parse_int(data.get("student_id"), "学生"),
            course_id=parse_int(data.get("course_id"), "课程"),
            semester=semester,
            usual_score=usual_score,
            exam_score=exam_score,
            final_score=final_score,
            status=Enrollment.resolve_status(status, final_score),
        )

    raise ValueError("不支持的资源类型。")


def build_announcement(data, publisher=None, existing=None):
    """根据请求数据构建教学公告；编辑时保留原发布人信息。"""
    title = require_text(data, "title", "公告标题")
    if len(title) > 100:
        raise ValueError("公告标题不能超过 100 个字符。")

    content = require_text(data, "content", "公告内容")
    if len(content) > 5000:
        raise ValueError("公告内容不能超过 5000 个字符。")

    default_target = existing.target_role if existing else "all"
    target_role = clean_text(data.get("target_role")) or default_target
    if target_role not in Announcement.TARGET_ROLES:
        raise ValueError("公告面向对象只能是全体、教师或学生。")

    default_pinned = existing.pinned if existing else 0
    pinned_raw = data.get("pinned", default_pinned)
    pinned = parse_flag(pinned_raw, "置顶标记")

    if "target_class_id" in data:
        target_class_id = parse_optional_id(data.get("target_class_id"))
    else:
        target_class_id = existing.target_class_id if existing else None

    if existing is not None:
        publisher_id = existing.publisher_id
        publisher_name = existing.publisher_name
    else:
        publisher = publisher or {}
        publisher_id = publisher.get("id")
        publisher_name = publisher.get("display_name") or publisher.get("username") or "系统"

    return Announcement(
        aid=existing.id if existing else None,
        title=title,
        content=content,
        target_role=target_role,
        target_class_id=target_class_id,
        pinned=pinned,
        publisher_id=publisher_id,
        publisher_name=publisher_name,
    )


def get_model_id(model):
    """读取各业务实体的主键值。"""
    for attr in ("id", "cid", "sid", "tid", "eid", "mid"):
        value = getattr(model, attr, None)
        if value is not None:
            return value
    return None


def describe_model(model):
    """生成用于审计日志的实体简要描述。"""
    for attr in (
        "name",
        "course_name",
        "class_name",
        "major_name",
        "username",
        "teacher_no",
        "course_no",
    ):
        value = getattr(model, attr, None)
        if value:
            return str(value)
    model_id = get_model_id(model)
    return f"编号 {model_id}" if model_id is not None else "记录"


def announcement_to_dict(item):
    """教学公告实体转前端字典，补充中文标签。"""
    data = serialize(item)
    data["target_label"] = item.target_label
    data["pinned_label"] = item.pinned_label
    return data


def audit_to_dict(item):
    """审计日志实体转前端字典，补充中文标签。"""
    data = serialize(item)
    data["action_label"] = item.action_label
    data["status_label"] = item.status_label
    data["role_label"] = item.role_label
    data["resource_label"] = item.resource_label
    return data
