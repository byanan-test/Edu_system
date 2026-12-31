"""CSV 导入导出辅助：表头映射、行数据构建与导入参数转换。"""

IMPORT_HEADER_ALIASES = {
    "学号": "student_no",
    "姓名": "name",
    "性别": "gender",
    "年龄": "age",
    "联系方式": "phone",
    "学籍状态": "status",
    "班级编号": "class_no",
    "专业编码": "major_code",
    "描述": "description",
    "课程编号": "course_no",
    "课程名称": "course_name",
    "学分": "credit",
    "学时": "class_hours",
    "课程类型": "course_type",
}

IMPORT_REQUIRED_COLUMNS = {
    "students": ("name", "gender", "age", "phone", "major_code"),
    "courses": ("course_no", "course_name", "credit", "class_hours"),
}


def build_export_rows(resource, items):
    """把实体列表转换为 CSV 表头和行数据。"""
    if resource == "majors":
        headers = ["major_code", "major_name", "department", "description"]
        rows = [[item.major_code, item.major_name, item.department or "", item.description or ""] for item in items]
        return headers, rows

    if resource == "classes":
        headers = ["class_no", "class_name", "grade", "major_code", "head_teacher"]
        rows = [
            [
                item.class_no,
                item.class_name,
                item.grade,
                getattr(item, "major_code", None) or "",
                item.head_teacher or "",
            ]
            for item in items
        ]
        return headers, rows

    if resource == "students":
        headers = [
            "student_no",
            "name",
            "gender",
            "age",
            "phone",
            "status",
            "class_no",
            "major_code",
            "description",
        ]
        rows = [
            [
                item.student_no or "",
                item.name,
                item.gender,
                item.age,
                item.phone,
                item.status,
                item.class_no or "",
                item.major_code or "",
                item.description or "",
            ]
            for item in items
        ]
        return headers, rows

    if resource == "courses":
        headers = [
            "course_no",
            "course_name",
            "credit",
            "class_hours",
            "course_type",
            "major_code",
            "description",
        ]
        rows = [
            [
                item.course_no,
                item.course_name,
                item.credit,
                item.class_hours,
                item.course_type,
                item.major_code or "",
                item.description or "",
            ]
            for item in items
        ]
        return headers, rows

    if resource == "enrollments":
        headers = [
            "student_no",
            "student_name",
            "course_no",
            "course_name",
            "semester",
            "usual_score",
            "exam_score",
            "final_score",
            "status",
        ]
        rows = [
            [
                item.student_no or "",
                item.student_name or "",
                item.course_no or "",
                item.course_name or "",
                item.semester,
                "" if item.usual_score is None else item.usual_score,
                "" if item.exam_score is None else item.exam_score,
                "" if item.final_score is None else item.final_score,
                item.status,
            ]
            for item in items
        ]
        return headers, rows

    if resource == "teachers":
        headers = ["teacher_no", "name", "department", "title"]
        rows = [[item.teacher_no or "", item.name, item.department or "", item.title or ""] for item in items]
        return headers, rows

    raise ValueError("不支持导出该模块。")


def build_student_import_payload(row, major_map, class_map):
    """把 CSV 行转换为学生创建参数，并把专业/班级编号转换为外键。"""
    major_code = row.get("major_code", "")
    if not major_code:
        raise ValueError("major_code 不能为空。")
    major_id = major_map.get(major_code)
    if major_id is None:
        raise ValueError(f"专业编码不存在：{major_code}")

    class_no = row.get("class_no", "")
    class_id = None
    if class_no:
        class_id = class_map.get(class_no)
        if class_id is None:
            raise ValueError(f"班级编号不存在：{class_no}")

    return {
        "student_no": row.get("student_no", "") or None,
        "name": row.get("name", ""),
        "gender": row.get("gender", ""),
        "age": row.get("age", ""),
        "phone": row.get("phone", ""),
        "status": row.get("status", "") or "在读",
        "class_id": class_id,
        "major_id": major_id,
        "description": row.get("description", "") or "无",
    }


def format_datetime_text(value):
    """把日期时间对象或字符串统一格式化为 YYYY-MM-DD HH:MM:SS。"""
    if value is None:
        return ""
    return str(value).replace("T", " ")[:19]


def build_transcript_export(transcript):
    """把成绩单聚合结果转换为 CSV 表头与行数据。"""
    headers = [
        "学号",
        "姓名",
        "性别",
        "班级",
        "专业",
        "学籍状态",
        "学期",
        "课程编号",
        "课程名称",
        "学分",
        "课程类型",
        "平时成绩",
        "考试成绩",
        "总评成绩",
        "绩点",
        "选课状态",
    ]
    student = transcript.get("student") or {}
    records = transcript.get("records") or []

    def text(value):
        return "" if value is None else value

    rows = [
        [
            text(student.get("student_no")),
            text(student.get("name")),
            text(student.get("gender")),
            text(student.get("class_name")),
            text(student.get("major_name")),
            text(student.get("status")),
            text(record.get("semester")),
            text(record.get("course_no")),
            text(record.get("course_name")),
            text(record.get("credit")),
            text(record.get("course_type")),
            text(record.get("usual_score")),
            text(record.get("exam_score")),
            text(record.get("final_score")),
            text(record.get("gpa")),
            text(record.get("status")),
        ]
        for record in records
    ]

    summary = transcript.get("summary") or {}
    if summary:
        rows.append([])
        rows.append(
            [
                "学业汇总",
                "",
                "",
                "",
                "",
                "",
                "选课总数",
                summary.get("total_courses", ""),
                "通过门数",
                summary.get("passed_courses", ""),
                "已获学分",
                summary.get("earned_credits", ""),
                "已修学分",
                summary.get("attempted_credits", ""),
                "平均总评",
                summary.get("average_score", ""),
                "平均绩点",
                summary.get("gpa", ""),
                "",
                "",
            ]
        )
    return headers, rows


def build_audit_export_rows(items):
    """把审计日志实体列表转换为 CSV 表头与行数据。"""
    headers = [
        "编号",
        "操作时间",
        "操作人",
        "角色",
        "操作类型",
        "业务模块",
        "记录编号",
        "操作说明",
        "结果",
        "来源IP",
    ]
    rows = [
        [
            item.id,
            format_datetime_text(item.created_at),
            item.username,
            item.role_label,
            item.action_label,
            item.resource_label,
            item.resource_id,
            item.detail,
            item.status_label,
            item.ip,
        ]
        for item in items
    ]
    return headers, rows


def build_course_import_payload(row, major_map):
    """把 CSV 行转换为课程创建参数。"""
    major_code = row.get("major_code", "")
    major_id = None
    if major_code:
        major_id = major_map.get(major_code)
        if major_id is None:
            raise ValueError(f"专业编码不存在：{major_code}")

    return {
        "course_no": row.get("course_no", ""),
        "course_name": row.get("course_name", ""),
        "credit": row.get("credit", ""),
        "class_hours": row.get("class_hours", ""),
        "course_type": row.get("course_type", "") or "必修",
        "major_id": major_id,
        "description": row.get("description", "") or "无",
    }
