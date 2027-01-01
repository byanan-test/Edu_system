"""操作审计日志实体类。"""


class AuditLog:
    """记录登录、增删改、导入导出等关键操作。"""

    ACTION_LABELS = {
        "login": "登录",
        "login_failed": "登录失败",
        "logout": "退出登录",
        "create": "新增",
        "update": "修改",
        "delete": "删除",
        "import": "导入",
        "export": "导出",
        "password": "修改密码",
        "reset_password": "重置密码",
        "assign_classes": "班级授权",
        "lock": "锁定成绩",
        "unlock": "解锁成绩",
        "seed": "生成模拟数据",
        "clean": "清除模拟数据",
    }
    STATUS_LABELS = {
        "success": "成功",
        "failed": "失败",
    }
    ROLE_LABELS = {
        "admin": "管理员",
        "teacher": "教师",
        "student": "学生",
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
        "transcripts": "成绩单",
        "audit_logs": "操作日志",
    }

    def __init__(
        self,
        log_id=None,
        user_id=None,
        username="",
        role="",
        action=None,
        resource="",
        resource_id="",
        detail="",
        status="success",
        ip="",
        created_at=None,
    ):
        self.id = log_id
        self.user_id = user_id
        self.username = username or ""
        self.role = role or ""
        self.action = action or ""
        self.resource = resource or ""
        self.resource_id = "" if resource_id is None else str(resource_id)
        self.detail = (detail or "")[:255]
        self.status = status or "success"
        self.ip = ip or ""
        self.created_at = created_at

    @property
    def action_label(self):
        return self.ACTION_LABELS.get(self.action, self.action)

    @property
    def status_label(self):
        return self.STATUS_LABELS.get(self.status, self.status)

    @property
    def role_label(self):
        if not self.role:
            return "—"
        return self.ROLE_LABELS.get(self.role, self.role)

    @property
    def resource_label(self):
        if not self.resource:
            return "—"
        return self.RESOURCE_LABELS.get(self.resource, self.resource)
