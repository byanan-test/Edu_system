"""系统用户实体类。"""


class User:
    """后台登录账号，角色分为管理员、教师、学生。"""

    ROLES = ("admin", "teacher", "student")
    ROLE_LABELS = {
        "admin": "管理员",
        "teacher": "教师",
        "student": "学生",
    }
    STATUSES = ("active", "disabled")
    STATUS_LABELS = {
        "active": "启用",
        "disabled": "停用",
    }

    def __init__(
        self,
        uid=None,
        username=None,
        password_hash=None,
        display_name=None,
        role="teacher",
        student_id=None,
        student_name=None,
        student_no=None,
        teacher_id=None,
        teacher_name=None,
        teacher_no=None,
        status="active",
        last_login_at=None,
    ):
        self.uid = uid
        self.username = username
        self.password_hash = password_hash
        self.display_name = display_name or username
        self.role = role
        self.student_id = student_id
        self.student_name = student_name
        self.student_no = student_no
        self.teacher_id = teacher_id
        self.teacher_name = teacher_name
        self.teacher_no = teacher_no
        self.status = status or "active"
        self.last_login_at = last_login_at

    @property
    def role_label(self):
        return self.ROLE_LABELS.get(self.role, self.role)

    @property
    def status_label(self):
        return self.STATUS_LABELS.get(self.status, self.status)
